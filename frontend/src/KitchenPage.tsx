import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Check,
  ChefHat,
  Clock3,
  Link2,
  LoaderCircle,
  Pencil,
  Plus,
  RefreshCw,
  Settings2,
  Trash2,
  Wifi,
  WifiOff,
  X,
} from "lucide-react";
import { API_URL, api } from "./api";
import { nextReconnectDelay, shouldReconnectKitchenSocket } from "./websocketReconnect";

type Branch = {
  id: string;
  name: string;
  code: string;
  kitchen_delay_threshold_minutes: number;
};
type KitchenContext = { branches: Branch[]; can_manage: boolean };
type Station = { id: string; branch_id: string; name_lo: string; name_en: string; is_active: boolean };
type StatusHistory = {
  id: string;
  from_status: string | null;
  to_status: string;
  reason: string | null;
  created_at: string;
};
type Modifier = {
  group_name_lo_snapshot: string;
  group_name_en_snapshot: string;
  name_lo_snapshot: string;
  name_en_snapshot: string;
  unit_price: string;
  quantity: number;
};
type TicketItem = {
  id: string;
  order_item_id: string;
  action: "add" | "void";
  status: string;
  action_reason: string | null;
  name_lo_snapshot: string;
  name_en_snapshot: string;
  quantity: number;
  notes: string | null;
  created_at: string;
  modifiers: Modifier[];
  status_history: StatusHistory[];
};
type Ticket = {
  id: string;
  order_id: string;
  order_number: string;
  order_type: string;
  branch_id: string;
  branch_name: string;
  table_number: string | null;
  station_id: string | null;
  station_name_lo: string | null;
  station_name_en: string | null;
  submission_number: number;
  status: string;
  submitted_at: string;
  elapsed_seconds: number;
  items: TicketItem[];
  status_history: StatusHistory[];
};
type Category = { id: string; name_lo: string; name_en: string };
type MenuItem = { id: string; name_lo: string; name_en: string };
type Staff = { id: string; full_name: string; email: string };
type Routing = { categories: Category[]; menu_items: MenuItem[] };

const STATUS_LABEL: Record<string, string> = {
  pending: "ລໍຖ້າ",
  acknowledged: "ຮັບອໍເດີ",
  preparing: "ກຳລັງປຸງ",
  ready: "ພ້ອມແລ້ວ",
  served: "ເສີບແລ້ວ",
  cancelled: "ຍົກເລີກ",
};
const NEXT_STATUS: Record<string, string> = {
  pending: "acknowledged",
  acknowledged: "preparing",
  preparing: "ready",
  ready: "served",
};
const STATUS_ACTION: Record<string, string> = {
  acknowledged: "ຮັບອໍເດີ",
  preparing: "ເລີ່ມປຸງ",
  ready: "ພ້ອມເສີບ",
  served: "ຢືນຢັນສົ່ງ",
};

function messageOf(error: unknown) {
  return error instanceof Error ? error.message : "ມີຂໍ້ຜິດພາດ";
}

function elapsedLabel(seconds: number) {
  const minutes = Math.floor(seconds / 60);
  const rest = seconds % 60;
  return `${String(minutes).padStart(2, "0")}:${String(rest).padStart(2, "0")}`;
}

function nextKitchenStatus(status: string) {
  return NEXT_STATUS[status];
}

function ticketCanAdvance(ticket: Ticket, nextStatus: string) {
  return ticket.items
    .filter((item) => item.action === "add")
    .every((item) => item.status === nextStatus || NEXT_STATUS[item.status] === nextStatus);
}

export default function KitchenPage() {
  const [context, setContext] = useState<KitchenContext>({ branches: [], can_manage: false });
  const [branchId, setBranchId] = useState("");
  const [stations, setStations] = useState<Station[]>([]);
  const [stationFilter, setStationFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [tickets, setTickets] = useState<Ticket[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [menuItems, setMenuItems] = useState<MenuItem[]>([]);
  const [staff, setStaff] = useState<Staff[]>([]);
  const [routing, setRouting] = useState<Record<string, Routing>>({});
  const [stationUsers, setStationUsers] = useState<Record<string, Staff[]>>({});
  const [connected, setConnected] = useState(false);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [managementNotice, setManagementNotice] = useState("");
  const [success, setSuccess] = useState("");
  const [now, setNow] = useState(Date.now());
  const [ticketSnapshotAt, setTicketSnapshotAt] = useState(Date.now());
  const [delayMinutes, setDelayMinutes] = useState("20");
  const [stationLo, setStationLo] = useState("");
  const [stationEn, setStationEn] = useState("");
  const [editingStationId, setEditingStationId] = useState("");
  const [selectedCategories, setSelectedCategories] = useState<Record<string, string>>({});
  const [selectedMenuItems, setSelectedMenuItems] = useState<Record<string, string>>({});
  const [selectedStaffMap, setSelectedStaffMap] = useState<Record<string, string>>({});
  const reconnectRef = useRef(1000);
  const loadTicketsRef = useRef<(options?: { silent?: boolean }) => Promise<void>>(async () => undefined);
  const branch = context.branches.find((item) => item.id === branchId);

  const loadTickets = useCallback(async (options?: { silent?: boolean }) => {
    if (!branchId) {
      setTickets([]);
      return;
    }
    const params = new URLSearchParams({ branch_id: branchId });
    if (stationFilter) params.set("station_id", stationFilter);
    if (statusFilter) params.set("status", statusFilter);
    try {
      const result = await api<Ticket[]>(`/api/kitchen/tickets?${params.toString()}`);
      setTickets(result);
      setTicketSnapshotAt(Date.now());
      if (!options?.silent) {
        setError("");
      }
    } catch (loadError) {
      if (!options?.silent) {
        setError(messageOf(loadError));
      }
    }
  }, [branchId, stationFilter, statusFilter]);

  useEffect(() => {
    loadTicketsRef.current = loadTickets;
  }, [loadTickets]);

  const loadManagementData = useCallback(async (id: string, stationList: Station[]) => {
    if (!context.can_manage || !id) return;
    setManagementNotice("");
    try {
      const [options, nextStaff] = await Promise.all([
        api<Routing>(`/api/kitchen/branches/${encodeURIComponent(id)}/routing-options`),
        api<Staff[]>(`/api/kitchen/branches/${encodeURIComponent(id)}/staff`),
      ]);
      setCategories(options.categories);
      setMenuItems(options.menu_items);
      setStaff(nextStaff);
      const routingEntries = await Promise.all(
        stationList.map(
          async (station) =>
            [
              station.id,
              await api<Routing>(
                `/api/kitchen/stations/${station.id}/routing?branch_id=${encodeURIComponent(id)}`,
              ),
            ] as const,
        ),
      );
      const userEntries = await Promise.all(
        stationList.map(
          async (station) =>
            [
              station.id,
              await api<Staff[]>(
                `/api/kitchen/stations/${station.id}/users?branch_id=${encodeURIComponent(id)}`,
              ),
            ] as const,
        ),
      );
      setRouting(Object.fromEntries(routingEntries));
      setStationUsers(Object.fromEntries(userEntries));
    } catch (mgmtError) {
      setManagementNotice(`ໂຫຼດຂໍ້ມູນຕັ້ງຄ່າສະຖານີບໍ່ຄົບ: ${messageOf(mgmtError)}`);
    }
  }, [context.can_manage]);

  const refreshBranch = useCallback(async (id: string) => {
    if (!id) return;
    setLoading(true);
    setError("");
    try {
      const nextStations = await api<Station[]>(
        `/api/kitchen/stations?branch_id=${encodeURIComponent(id)}&include_inactive=${context.can_manage}`,
      );
      setStations(nextStations);
      setStationFilter((current) =>
        current && nextStations.some((station) => station.id === current) ? current : "",
      );
      await loadManagementData(id, nextStations);
      await loadTicketsRef.current();
    } catch (branchError) {
      setError(messageOf(branchError));
    } finally {
      setLoading(false);
    }
  }, [context.can_manage, loadManagementData]);

  useEffect(() => {
    let active = true;
    async function initialize() {
      setLoading(true);
      try {
        const nextContext = await api<KitchenContext>("/api/kitchen/context");
        if (!active) return;
        setContext(nextContext);
        const selectedBranch = nextContext.branches[0];
        if (selectedBranch) {
          setBranchId(selectedBranch.id);
          setDelayMinutes(String(selectedBranch.kitchen_delay_threshold_minutes));
        } else {
          setLoading(false);
        }
      } catch (loadError) {
        if (active) {
          setError(messageOf(loadError));
          setLoading(false);
        }
      }
    }
    void initialize();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!branchId) return;
    const currentBranch = context.branches.find((entry) => entry.id === branchId);
    if (currentBranch) setDelayMinutes(String(currentBranch.kitchen_delay_threshold_minutes));
    void refreshBranch(branchId);
  }, [branchId, context.branches, refreshBranch]);

  useEffect(() => {
    if (!branchId) return;
    reconnectRef.current = 1000;
    let disposed = false;
    let socket: WebSocket | undefined;
    let retryTimer: ReturnType<typeof setTimeout> | undefined;
    let stableTimer: ReturnType<typeof setTimeout> | undefined;
    const token = localStorage.getItem("pos_token");
    const url = `${API_URL.replace(/^http/, "ws")}/api/kitchen/ws?branch_id=${encodeURIComponent(branchId)}${stationFilter ? `&station_id=${encodeURIComponent(stationFilter)}` : ""}`;

    function scheduleReconnect() {
      if (disposed || retryTimer !== undefined) return;
      const delay = nextReconnectDelay(reconnectRef.current);
      reconnectRef.current = Math.min(reconnectRef.current * 2, 15000);
      retryTimer = setTimeout(() => {
        retryTimer = undefined;
        connect();
      }, delay);
    }

    function connect() {
      if (disposed || !token) return;
      try {
        const connection = new WebSocket(url, ["bearer", token]);
        socket = connection;
        connection.onopen = () => {
          if (disposed) {
            connection.close();
            return;
          }
          setConnected(true);
          if (stableTimer !== undefined) clearTimeout(stableTimer);
          stableTimer = setTimeout(() => {
            if (!disposed && socket === connection) reconnectRef.current = 1000;
          }, 10_000);
          void loadTicketsRef.current({ silent: true });
        };
        connection.onmessage = (event) => {
          try {
            const payload = JSON.parse(event.data) as { type?: string };
            if (payload.type !== "connected") {
              void loadTicketsRef.current({ silent: true });
            }
          } catch {
            setError("ໄດ້ຮັບຂໍ້ມູນຄົວທີ່ບໍ່ຖືກຕ້ອງ");
          }
        };
        connection.onerror = () => setConnected(false);
        connection.onclose = (event) => {
          if (socket === connection) socket = undefined;
          if (stableTimer !== undefined) {
            clearTimeout(stableTimer);
            stableTimer = undefined;
          }
          setConnected(false);
          if (disposed) return;
          if (!shouldReconnectKitchenSocket(event.code)) {
            if (event.code === 4401) setError("ເຊດຊັນໝົດອາຍຸ ກະລຸນາເຂົ້າລະບົບໃໝ່");
            else if (event.code === 4403) setError("ບໍ່ມີສິດເຂົ້າເຖິງຄົວ");
            else if (event.code === 4404) setError("ບໍ່ພົບສາຂາທີ່ເລືອກ");
            return;
          }
          scheduleReconnect();
        };
      } catch (connectionError) {
        setConnected(false);
        setError(messageOf(connectionError));
        scheduleReconnect();
      }
    }

    connect();
    return () => {
      disposed = true;
      if (retryTimer !== undefined) clearTimeout(retryTimer);
      if (stableTimer !== undefined) clearTimeout(stableTimer);
      socket?.close();
      setConnected(false);
    };
  }, [branchId, stationFilter]);

  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);

  const visibleTickets = useMemo(() => {
    return [...tickets].sort((a, b) => {
      const elapsedDelta = Math.floor((now - ticketSnapshotAt) / 1000);
      const aElapsed = a.elapsed_seconds + elapsedDelta;
      const bElapsed = b.elapsed_seconds + elapsedDelta;
      return bElapsed - aElapsed;
    });
  }, [tickets, now, ticketSnapshotAt]);

  async function mutate<T>(action: () => Promise<T>, successText?: string) {
    setSaving(true);
    setError("");
    setSuccess("");
    try {
      await action();
      await loadTickets();
      if (successText) setSuccess(successText);
    } catch (actionError) {
      setError(messageOf(actionError));
    } finally {
      setSaving(false);
    }
  }

  async function setTicketStatus(ticket: Ticket, nextStatus: string, reason?: string) {
    await mutate(
      () =>
        api<Ticket>(`/api/kitchen/tickets/${ticket.id}/status`, {
          method: "PUT",
          body: JSON.stringify({ status: nextStatus, reason }),
        }),
      "ອັບເດດສະຖານະອໍເດີແລ້ວ",
    );
  }

  async function setItemStatus(ticket: Ticket, item: TicketItem, nextStatus: string, reason?: string) {
    await mutate(
      () =>
        api<Ticket>(`/api/kitchen/tickets/${ticket.id}/items/${item.id}/status`, {
          method: "PUT",
          body: JSON.stringify({ status: nextStatus, reason }),
        }),
      "ອັບເດດສະຖານະລາຍການແລ້ວ",
    );
  }

  async function submitStation(event: FormEvent) {
    event.preventDefault();
    if (!branchId) return;
    const payload = { name_lo: stationLo, name_en: stationEn };
    await mutate(async () => {
      if (editingStationId) {
        await api<Station>(
          `/api/kitchen/stations/${editingStationId}?branch_id=${encodeURIComponent(branchId)}`,
          {
            method: "PATCH",
            body: JSON.stringify(payload),
          },
        );
      } else {
        await api<Station>("/api/kitchen/stations", {
          method: "POST",
          body: JSON.stringify({ branch_id: branchId, ...payload }),
        });
      }
      setStationLo("");
      setStationEn("");
      setEditingStationId("");
      await refreshBranch(branchId);
    }, editingStationId ? "ແກ້ໄຂສະຖານີແລ້ວ" : "ສ້າງສະຖານີແລ້ວ");
  }

  async function toggleStation(station: Station) {
    await mutate(async () => {
      await api<Station>(
        `/api/kitchen/stations/${station.id}?branch_id=${encodeURIComponent(branchId)}`,
        {
          method: "PATCH",
          body: JSON.stringify({ is_active: !station.is_active }),
        },
      );
      await refreshBranch(branchId);
    }, station.is_active ? "ປິດໃຊ້ສະຖານີແລ້ວ" : "ເປີດໃຊ້ສະຖານີແລ້ວ");
  }

  async function updateBranchDelay(event: FormEvent) {
    event.preventDefault();
    await mutate(async () => {
      const updated = await api<Branch>(`/api/kitchen/branches/${branchId}/settings`, {
        method: "PATCH",
        body: JSON.stringify({ delay_threshold_minutes: Number(delayMinutes) }),
      });
      setContext((current) => ({
        ...current,
        branches: current.branches.map((item) => (item.id === updated.id ? updated : item)),
      }));
    }, "ບັນທຶກເວລາເຕືອນແລ້ວ");
  }

  async function assignRouting(station: Station, kind: "categories" | "menu-items", id: string) {
    if (!id) return;
    const route = kind === "categories" ? "categories" : "menu-items";
    await mutate(async () => {
      await api<void>(
        `/api/kitchen/stations/${station.id}/${route}/${id}?branch_id=${encodeURIComponent(branchId)}`,
        { method: "PUT" },
      );
      if (kind === "categories") {
        setSelectedCategories((prev) => ({ ...prev, [station.id]: "" }));
      } else {
        setSelectedMenuItems((prev) => ({ ...prev, [station.id]: "" }));
      }
      await refreshBranch(branchId);
    }, "ກຳນົດການສົ່ງເຂົ້າສະຖານີແລ້ວ");
  }

  async function removeRouting(station: Station, kind: "categories" | "menu-items", id: string) {
    const route = kind === "categories" ? "categories" : "menu-items";
    await mutate(async () => {
      await api<void>(
        `/api/kitchen/stations/${station.id}/${route}/${id}?branch_id=${encodeURIComponent(branchId)}`,
        { method: "DELETE" },
      );
      await refreshBranch(branchId);
    }, "ລຶບການກຳນົດການສົ່ງແລ້ວ");
  }

  async function assignStaff(station: Station) {
    const userId = selectedStaffMap[station.id];
    if (!userId) return;
    await mutate(async () => {
      await api<void>(
        `/api/kitchen/stations/${station.id}/users/${userId}?branch_id=${encodeURIComponent(branchId)}`,
        { method: "PUT" },
      );
      setSelectedStaffMap((prev) => ({ ...prev, [station.id]: "" }));
      await refreshBranch(branchId);
    }, "ກຳນົດພະນັກງານແລ້ວ");
  }

  async function removeStaff(station: Station, user: Staff) {
    await mutate(async () => {
      await api<void>(
        `/api/kitchen/stations/${station.id}/users/${user.id}?branch_id=${encodeURIComponent(branchId)}`,
        { method: "DELETE" },
      );
      await refreshBranch(branchId);
    }, "ຖອນສິດພະນັກງານແລ້ວ");
  }

  return (
    <main className="content kitchen-page">
      <section className="kitchen-heading">
        <div>
          <span className="eyebrow">ລະບົບສະແດງອໍເດີໃນຄົວ</span>
          <h2>ຈໍຄົວ</h2>
          <p>ລາຍການອໍເດີຈະອັບເດດອັດຕະໂນມັດ ແລະຊິງຄ໌ສະຖານະຄືນເມື່ອເຊື່ອມຕໍ່ໃໝ່</p>
        </div>
        <div className="kitchen-connection">
          {connected ? <Wifi size={18} /> : <WifiOff size={18} />}
          <span>{connected ? "ເຊື່ອມຕໍ່ແລ້ວ" : "ກຳລັງເຊື່ອມຕໍ່..."}</span>
          <button
            className="icon-button"
            aria-label="ອັບເດດ"
            onClick={() => void loadTickets()}
          >
            <RefreshCw size={17} />
          </button>
        </div>
      </section>

      {error && (
        <div className="menu-alert error-alert">
          <AlertTriangle size={18} />
          {error}
        </div>
      )}
      {managementNotice && (
        <div className="menu-alert error-alert">
          <AlertTriangle size={18} />
          {managementNotice}
        </div>
      )}
      {success && (
        <div className="menu-alert success-alert">
          <Check size={18} />
          {success}
          <button onClick={() => setSuccess("")}>
            <X size={16} />
          </button>
        </div>
      )}

      <section className="kitchen-toolbar">
        <label className="form-field">
          <span>ສາຂາ</span>
          <select value={branchId} onChange={(event) => setBranchId(event.target.value)}>
            {context.branches.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </select>
        </label>
        <label className="form-field">
          <span>ສະຖານີ</span>
          <select value={stationFilter} onChange={(event) => setStationFilter(event.target.value)}>
            <option value="">ທຸກສະຖານີ</option>
            {stations
              .filter((station) => station.is_active)
              .map((station) => (
                <option key={station.id} value={station.id}>
                  {station.name_lo} · {station.name_en}
                </option>
              ))}
          </select>
        </label>
        <label className="form-field">
          <span>ສະຖານະ</span>
          <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}>
            <option value="">ທັງໝົດທີ່ຍັງດຳເນີນ</option>
            {Object.entries(STATUS_LABEL).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <div className="kitchen-queue-count">
          <strong>{visibleTickets.length}</strong>
          <span>ບັດຄົວ</span>
        </div>
      </section>

      {loading ? (
        <div className="kitchen-empty">
          <LoaderCircle className="spin" size={30} />
          <span>ກຳລັງໂຫຼດລາຍການຄົວ...</span>
        </div>
      ) : visibleTickets.length === 0 ? (
        <div className="kitchen-empty">
          <ChefHat size={34} />
          <strong>ບໍ່ມີອໍເດີຄ້າງ</strong>
          <span>ອໍເດີໃໝ່ຈະປາກົດຢູ່ນີ້ທັນທີເມື່ອ POS ສົ່ງເຂົ້າຄົວ</span>
        </div>
      ) : (
        <section className="kitchen-ticket-grid">
          {visibleTickets.map((ticket) => {
            const elapsed =
              ticket.elapsed_seconds + Math.max(0, Math.floor((now - ticketSnapshotAt) / 1000));
            const delayed = Boolean(
              branch && elapsed >= branch.kitchen_delay_threshold_minutes * 60,
            );
            const nextStatus = nextKitchenStatus(ticket.status);
            return (
              <article
                className={`kitchen-ticket status-${ticket.status}${delayed ? " delayed" : ""}`}
                key={ticket.id}
              >
                <header className="kitchen-ticket-header">
                  <div>
                    <span className="kitchen-order-type">
                      {ticket.order_type === "dine_in"
                        ? "ກິນຢູ່ຮ້ານ"
                        : ticket.order_type === "takeaway"
                          ? "ກັບບ້ານ"
                          : "ຈັດສົ່ງ"}
                    </span>
                    <h3>{ticket.order_number}</h3>
                    {ticket.table_number && (
                      <span className="kitchen-table">ໂຕະ {ticket.table_number}</span>
                    )}
                  </div>
                  <div className={`kitchen-wait${delayed ? " overdue" : ""}`}>
                    {delayed ? <AlertTriangle size={17} /> : <Clock3 size={17} />}
                    <strong>{elapsedLabel(elapsed)}</strong>
                  </div>
                </header>
                <div className="kitchen-ticket-meta">
                  <span>{ticket.station_name_lo || "ບໍ່ໄດ້ກຳນົດສະຖານີ"}</span>
                  <span>{STATUS_LABEL[ticket.status] || ticket.status}</span>
                </div>
                <div className="kitchen-ticket-items">
                  {ticket.items.map((item) => {
                    const itemNext =
                      item.action === "add" ? nextKitchenStatus(item.status) : undefined;
                    return (
                      <div
                        className={`kitchen-ticket-item${item.action === "void" ? " voided" : ""}`}
                        key={item.id}
                      >
                        <div className="kitchen-item-main">
                          <span className="kitchen-item-quantity">{item.quantity}×</span>
                          <div>
                            <strong>{item.name_lo_snapshot}</strong>
                            <small>{item.name_en_snapshot}</small>
                            {item.action === "void" && (
                              <em>ຍົກເລີກ: {item.action_reason || "ລາຍການຖືກປ່ຽນ"}</em>
                            )}
                            {item.modifiers.map((modifier, index) => (
                              <small
                                className="kitchen-modifier"
                                key={`${modifier.name_en_snapshot}-${index}`}
                              >
                                + {modifier.name_lo_snapshot}
                                {modifier.quantity > 1 ? ` ×${modifier.quantity}` : ""}
                              </small>
                            ))}
                            {item.notes && (
                              <p className="kitchen-instructions">“{item.notes}”</p>
                            )}
                          </div>
                        </div>
                        <div className="kitchen-item-actions">
                          <span className={`kitchen-status-pill status-${item.status}`}>
                            {STATUS_LABEL[item.status]}
                          </span>
                          {itemNext && (
                            <button
                              className="kitchen-action-button small"
                              disabled={saving}
                              onClick={() => void setItemStatus(ticket, item, itemNext)}
                            >
                              {STATUS_ACTION[itemNext]}
                            </button>
                          )}
                          {item.action === "add" &&
                            !["served", "cancelled"].includes(item.status) && (
                              <button
                                className="kitchen-cancel-item"
                                disabled={saving}
                                onClick={() => {
                                  const reason = window.prompt("ເຫດຜົນການຍົກເລີກລາຍການ");
                                  if (reason?.trim()) {
                                    void setItemStatus(ticket, item, "cancelled", reason.trim());
                                  }
                                }}
                              >
                                ຍົກເລີກ
                              </button>
                            )}
                        </div>
                      </div>
                    );
                  })}
                </div>
                <footer className="kitchen-ticket-footer">
                  <small>
                    {ticket.branch_name} · ສົ່ງເມື່ອ{" "}
                    {new Intl.DateTimeFormat("lo-LA", {
                      hour: "2-digit",
                      minute: "2-digit",
                      timeZone: "Asia/Vientiane",
                    }).format(new Date(ticket.submitted_at))}
                  </small>
                  <div>
                    {nextStatus && ticketCanAdvance(ticket, nextStatus) && (
                      <button
                        className="kitchen-action-button"
                        disabled={saving}
                        onClick={() => void setTicketStatus(ticket, nextStatus)}
                      >
                        {STATUS_ACTION[nextStatus]}
                      </button>
                    )}
                    {!["served", "cancelled"].includes(ticket.status) && (
                      <button
                        className="kitchen-cancel-button"
                        disabled={saving}
                        onClick={() => {
                          const reason = window.prompt("ເຫດຜົນການຍົກເລີກບັດຄົວ");
                          if (reason?.trim()) {
                            void setTicketStatus(ticket, "cancelled", reason.trim());
                          }
                        }}
                      >
                        ຍົກເລີກ
                      </button>
                    )}
                  </div>
                </footer>
              </article>
            );
          })}
        </section>
      )}

      {context.can_manage && branch && (
        <details className="kitchen-settings">
          <summary>
            <Settings2 size={18} /> ຈັດການສະຖານີຄົວ ແລະການແຈ້ງເຕືອນ
          </summary>
          <form className="kitchen-delay-form" onSubmit={(event) => void updateBranchDelay(event)}>
            <label className="form-field">
              <span>ເຕືອນອໍເດີລ່າຊ້າ (ນາທີ)</span>
              <input
                type="number"
                min="1"
                max="240"
                value={delayMinutes}
                onChange={(event) => setDelayMinutes(event.target.value)}
                required
              />
            </label>
            <button className="secondary-button" disabled={saving}>
              ບັນທຶກເວລາ
            </button>
          </form>
          <form className="kitchen-station-form" onSubmit={(event) => void submitStation(event)}>
            <label className="form-field">
              <span>ຊື່ສະຖານີ ພາສາລາວ</span>
              <input
                value={stationLo}
                onChange={(event) => setStationLo(event.target.value)}
                required
              />
            </label>
            <label className="form-field">
              <span>Station name (English)</span>
              <input
                value={stationEn}
                onChange={(event) => setStationEn(event.target.value)}
                required
              />
            </label>
            <button className="primary-button" disabled={saving}>
              <Plus size={17} />
              {editingStationId ? "ບັນທຶກການແກ້ໄຂ" : "ເພີ່ມສະຖານີ"}
            </button>
            {editingStationId && (
              <button
                type="button"
                className="secondary-button"
                onClick={() => {
                  setEditingStationId("");
                  setStationLo("");
                  setStationEn("");
                }}
              >
                ຍົກເລີກ
              </button>
            )}
          </form>
          <div className="kitchen-station-list">
            {stations.map((station) => {
              const stationRouting = routing[station.id] || { categories: [], menu_items: [] };
              const assignedUsers = stationUsers[station.id] || [];
              const selectedCategory = selectedCategories[station.id] || "";
              const selectedMenuItem = selectedMenuItems[station.id] || "";
              const selectedStaff = selectedStaffMap[station.id] || "";
              return (
                <article className="kitchen-station-manage-card" key={station.id}>
                  <header>
                    <div>
                      <strong>{station.name_lo}</strong>
                      <small>
                        {station.name_en} · {station.is_active ? "ໃຊ້ງານ" : "ປິດໃຊ້"}
                      </small>
                    </div>
                    <button
                      className="icon-button"
                      aria-label="ແກ້ໄຂ"
                      onClick={() => {
                        setEditingStationId(station.id);
                        setStationLo(station.name_lo);
                        setStationEn(station.name_en);
                      }}
                    >
                      <Pencil size={16} />
                    </button>
                    <button
                      className="icon-button"
                      aria-label="ເປີດ/ປິດ"
                      onClick={() => void toggleStation(station)}
                    >
                      <X size={16} />
                    </button>
                  </header>
                  <div className="kitchen-routing-controls">
                    <div>
                      <label className="form-field">
                        <span>ສົ່ງໝວດເມນູເຂົ້າສະຖານີ</span>
                        <select
                          value={selectedCategory}
                          onChange={(event) =>
                            setSelectedCategories((prev) => ({
                              ...prev,
                              [station.id]: event.target.value,
                            }))
                          }
                        >
                          <option value="">ເລືອກໝວດເມນູ</option>
                          {categories.map((category) => (
                            <option key={category.id} value={category.id}>
                              {category.name_lo} · {category.name_en}
                            </option>
                          ))}
                        </select>
                      </label>
                      <button
                        className="secondary-button"
                        disabled={!selectedCategory || saving}
                        onClick={() => void assignRouting(station, "categories", selectedCategory)}
                      >
                        <Link2 size={15} />
                        ກຳນົດ
                      </button>
                    </div>
                    <div>
                      <label className="form-field">
                        <span>ສົ່ງເມນູລາຍການເຂົ້າສະຖານີ</span>
                        <select
                          value={selectedMenuItem}
                          onChange={(event) =>
                            setSelectedMenuItems((prev) => ({
                              ...prev,
                              [station.id]: event.target.value,
                            }))
                          }
                        >
                          <option value="">ເລືອກລາຍການ</option>
                          {menuItems.map((item) => (
                            <option key={item.id} value={item.id}>
                              {item.name_lo} · {item.name_en}
                            </option>
                          ))}
                        </select>
                      </label>
                      <button
                        className="secondary-button"
                        disabled={!selectedMenuItem || saving}
                        onClick={() => void assignRouting(station, "menu-items", selectedMenuItem)}
                      >
                        <Link2 size={15} />
                        ກຳນົດ
                      </button>
                    </div>
                  </div>
                  <div className="kitchen-routing-list">
                    {stationRouting.categories.map((category) => (
                      <span key={category.id}>
                        {category.name_lo}{" "}
                        <button
                          aria-label="ລຶບໝວດ"
                          onClick={() => void removeRouting(station, "categories", category.id)}
                        >
                          <Trash2 size={13} />
                        </button>
                      </span>
                    ))}
                    {stationRouting.menu_items.map((item) => (
                      <span key={item.id}>
                        {item.name_lo}{" "}
                        <button
                          aria-label="ລຶບເມນູ"
                          onClick={() => void removeRouting(station, "menu-items", item.id)}
                        >
                          <Trash2 size={13} />
                        </button>
                      </span>
                    ))}
                    {stationRouting.categories.length + stationRouting.menu_items.length === 0 && (
                      <small>ລາຍການທີ່ບໍ່ກຳນົດໄວ້ຈະສົ່ງເຂົ້າຄິວ “ບໍ່ໄດ້ກຳນົດສະຖານີ”</small>
                    )}
                  </div>
                  <div className="kitchen-user-controls">
                    <label className="form-field">
                      <span>ມອບສິດສະຖານີໃຫ້</span>
                      <select
                        value={selectedStaff}
                        onChange={(event) =>
                          setSelectedStaffMap((prev) => ({
                            ...prev,
                            [station.id]: event.target.value,
                          }))
                        }
                      >
                        <option value="">ເລືອກພະນັກງານ</option>
                        {staff
                          .filter((user) => !assignedUsers.some((assigned) => assigned.id === user.id))
                          .map((user) => (
                            <option key={user.id} value={user.id}>
                              {user.full_name}
                            </option>
                          ))}
                      </select>
                    </label>
                    <button
                      className="secondary-button"
                      disabled={!selectedStaff || saving}
                      onClick={() => void assignStaff(station)}
                    >
                      <Plus size={15} />
                      ເພີ່ມ
                    </button>
                  </div>
                  <div className="kitchen-routing-list">
                    {assignedUsers.map((user) => (
                      <span key={user.id}>
                        {user.full_name}
                        <button
                          aria-label="ຖອນສິດ"
                          onClick={() => void removeStaff(station, user)}
                        >
                          <X size={13} />
                        </button>
                      </span>
                    ))}
                    {assignedUsers.length === 0 && <small>ພະນັກງານຍັງບໍ່ໄດ້ຮັບມອບສິດ</small>}
                  </div>
                </article>
              );
            })}
          </div>
        </details>
      )}
    </main>
  );
}
