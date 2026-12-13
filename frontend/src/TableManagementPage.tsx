import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Edit3,
  Layers,
  Plus,
  Printer,
  QrCode,
  RefreshCw,
  Search,
  Users,
  X,
} from "lucide-react";
import { api } from "./api";

type BranchItem = {
  id: string;
  name: string;
  code: string;
};

type DiningArea = {
  id: string;
  branch_id: string;
  floor_name_lo: string;
  floor_name_en: string;
  name_lo: string;
  name_en: string;
  sort_order: number;
  is_active: boolean;
};

type DiningTable = {
  id: string;
  branch_id: string;
  area_id: string;
  table_number: string;
  capacity: number;
  status: "available" | "occupied" | "reserved" | "cleaning";
  is_active: boolean;
  active_session?: {
    id: string;
    table_id: string;
    customer_name: string | null;
    party_size: number;
  } | null;
};

type TableQrInfo = {
  table_id: string;
  table_number: string;
  token: string;
  is_enabled?: boolean;
};

const STATUS_META: Record<
  DiningTable["status"],
  { label: string; badgeClass: string }
> = {
  available: { label: "ວ່າງ", badgeClass: "status-available" },
  occupied: { label: "ມີລູກຄ້າ", badgeClass: "status-occupied" },
  reserved: { label: "ຈອງແລ້ວ", badgeClass: "status-reserved" },
  cleaning: { label: "ທຳຄວາມສະອາດ", badgeClass: "status-cleaning" },
};

export default function TableManagementPage() {
  const [branches, setBranches] = useState<BranchItem[]>([]);
  const [selectedBranchId, setSelectedBranchId] = useState("");
  const [areas, setAreas] = useState<DiningArea[]>([]);
  const [tables, setTables] = useState<DiningTable[]>([]);
  const [selectedAreaFilter, setSelectedAreaFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [searchQuery, setSearchQuery] = useState("");

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  // Area Modal State
  const [areaModalOpen, setAreaModalOpen] = useState(false);
  const [areaForm, setAreaForm] = useState({
    floor_name_lo: "ຊັ້ນ 1",
    floor_name_en: "Floor 1",
    name_lo: "",
    name_en: "",
    sort_order: "0",
  });

  // Table Create / Edit Modal State
  const [tableModalOpen, setTableModalOpen] = useState(false);
  const [editingTable, setEditingTable] = useState<DiningTable | null>(null);
  const [tableForm, setTableForm] = useState({
    area_id: "",
    table_number: "",
    capacity: "4",
    is_active: true,
  });

  // QR Code Modal State
  const [qrModalTable, setQrModalTable] = useState<TableQrInfo | null>(null);
  const [qrLoading, setQrLoading] = useState(false);
  const [mergeModalOpen, setMergeModalOpen] = useState(false);
  const [mergeSourceSessionId, setMergeSourceSessionId] = useState("");
  const [mergeTargetSessionId, setMergeTargetSessionId] = useState("");

  // Load branches
  useEffect(() => {
    let active = true;
    async function loadBranches() {
      try {
        const list = await api<BranchItem[]>("/api/tables/branches");
        if (!active) return;
        setBranches(list);
        if (list.length > 0) {
          setSelectedBranchId(list[0].id);
        } else {
          setLoading(false);
        }
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : "ໂຫຼດຂໍ້ມູນສາຂາບໍ່ສຳເລັດ");
          setLoading(false);
        }
      }
    }
    void loadBranches();
    return () => {
      active = false;
    };
  }, []);

  const fetchBranchLayout = useCallback(async (branchId: string) => {
    if (!branchId) return;
    setLoading(true);
    setError("");
    try {
      const [areaList, tableList] = await Promise.all([
        api<DiningArea[]>(`/api/table-areas?branch_id=${branchId}`),
        api<DiningTable[]>(`/api/tables?branch_id=${branchId}&include_inactive=true`),
      ]);
      setAreas(areaList);
      setTables(tableList);
    } catch (err) {
      setError(err instanceof Error ? err.message : "ໂຫຼດຂໍ້ມູນໂຕະ ແລະ ໂຊນບໍ່ສຳເລັດ");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (selectedBranchId) {
      void fetchBranchLayout(selectedBranchId);
    }
  }, [selectedBranchId, fetchBranchLayout]);

  const areaMap = useMemo(() => {
    const map = new Map<string, DiningArea>();
    for (const a of areas) map.set(a.id, a);
    return map;
  }, [areas]);

  const filteredTables = useMemo(() => {
    return tables.filter((t) => {
      if (selectedAreaFilter !== "all" && t.area_id !== selectedAreaFilter) return false;
      if (statusFilter !== "all" && t.status !== statusFilter) return false;
      if (searchQuery.trim()) {
        const q = searchQuery.trim().toLowerCase();
        if (!t.table_number.toLowerCase().includes(q)) return false;
      }
      return true;
    });
  }, [tables, selectedAreaFilter, statusFilter, searchQuery]);

  const counts = useMemo(() => {
    return {
      total: tables.length,
      available: tables.filter((t) => t.status === "available").length,
      occupied: tables.filter((t) => t.status === "occupied").length,
      reserved: tables.filter((t) => t.status === "reserved").length,
      cleaning: tables.filter((t) => t.status === "cleaning").length,
    };
  }, [tables]);

// Create Area
  async function handleCreateArea(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    setSuccess("");
    if (!selectedBranchId) {
      setError("ຍັງບໍ່ມີສາຂາທີ່ເລືອກ — ກະລຸນາສ້າງສາຂາກ່ອນ");
      return;
    }
    if (!areaForm.name_lo.trim()) {
      setError("ກະລຸນາປ້ອນຊື່ໂຊນ (ພາສາລາວ)");
      return;
    }

    setSaving(true);
    try {
      const created = await api<DiningArea>("/api/table-areas", {
        method: "POST",
        body: JSON.stringify({
          branch_id: selectedBranchId,
          floor_name_lo: areaForm.floor_name_lo.trim() || "ຊັ້ນ 1",
          floor_name_en: areaForm.floor_name_en.trim() || "Floor 1",
          name_lo: areaForm.name_lo.trim(),
          name_en: areaForm.name_en.trim() || areaForm.name_lo.trim(),
          sort_order: Number(areaForm.sort_order) || 0,
        }),
      });
      setAreas((prev) => [...prev, created]);
      setAreaModalOpen(false);
      setAreaForm({
        floor_name_lo: "ຊັ້ນ 1",
        floor_name_en: "Floor 1",
        name_lo: "",
        name_en: "",
        sort_order: "0",
      });
      setSuccess(`ເພີ່ມໂຊນ "${created.name_lo}" ສຳເລັດແລ້ວ`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "ສ້າງໂຊນບໍ່ສຳເລັດ");
    } finally {
      setSaving(false);
    }
  }

  // Open Table Modal
  function openCreateTableModal() {
    if (areas.length === 0) {
      setError("ກະລຸນາສ້າງໂຊນ / ຊັ້ນ ຢ່າງໜ້ອຍ 1 ໂຊນກ່ອນເພີ່ມໂຕະ");
      return;
    }
    setEditingTable(null);
    setTableForm({
      area_id: selectedAreaFilter !== "all" ? selectedAreaFilter : areas[0].id,
      table_number: "",
      capacity: "4",
      is_active: true,
    });
    setTableModalOpen(true);
    setError("");
    setSuccess("");
  }

  function openEditTableModal(table: DiningTable) {
    setEditingTable(table);
    setTableForm({
      area_id: table.area_id,
      table_number: table.table_number,
      capacity: String(table.capacity),
      is_active: table.is_active,
    });
    setTableModalOpen(true);
    setError("");
    setSuccess("");
  }

  async function handleSaveTable(event: React.FormEvent) {
    event.preventDefault();
    if (!selectedBranchId) return;
    setError("");
    setSuccess("");
    if (!tableForm.table_number.trim() || !tableForm.area_id) {
      setError("ກະລຸນາປ້ອນເບີໂຕະ ແລະ ເລືອກໂຊນ");
      return;
    }

    setSaving(true);
    try {
      if (editingTable) {
        const updated = await api<DiningTable>(`/api/tables/${editingTable.id}`, {
          method: "PATCH",
          body: JSON.stringify({
            area_id: tableForm.area_id,
            table_number: tableForm.table_number.trim(),
            capacity: Math.max(1, Number(tableForm.capacity) || 4),
            is_active: tableForm.is_active,
          }),
        });
        setTables((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
        setSuccess(`ອັບເດດໂຕະ "${updated.table_number}" ສຳເລັດແລ້ວ`);
      } else {
        const created = await api<DiningTable>("/api/tables", {
          method: "POST",
          body: JSON.stringify({
            branch_id: selectedBranchId,
            area_id: tableForm.area_id,
            table_number: tableForm.table_number.trim(),
            capacity: Math.max(1, Number(tableForm.capacity) || 4),
          }),
        });
        setTables((prev) => [...prev, created]);
        setSuccess(`ເພີ່ມໂຕະ "${created.table_number}" ສຳເລັດແລ້ວ`);
      }
      setTableModalOpen(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "ບັນທຶກຂໍ້ມູນໂຕະບໍ່ສຳເລັດ");
    } finally {
      setSaving(false);
    }
  }

  async function handleChangeTableStatus(
    table: DiningTable,
    newStatus: DiningTable["status"],
  ) {
    if (table.status === newStatus) return;
    setError("");
    setSuccess("");
    try {
      const updated = await api<DiningTable>(`/api/tables/${table.id}/status`, {
        method: "POST",
        body: JSON.stringify({ status: newStatus }),
      });
      setTables((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
      setSuccess(`ປ່ຽນສະຖານະໂຕະ ${table.table_number} ເປັນ "${STATUS_META[newStatus].label}" ແລ້ວ`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "ປ່ຽນສະຖານະໂຕະບໍ່ສຳເລັດ");
    }
  }

  function openMergeModal(sourceTable: DiningTable) {
    if (!sourceTable.active_session) {
      setError("ໂຕະນີ້ຍັງບໍ່ມີ session ທີ່ກຳລັງເຮັດວຽກ");
      return;
    }
    setMergeSourceSessionId(sourceTable.active_session.id);
    setMergeTargetSessionId("");
    setMergeModalOpen(true);
  }

  async function handleMergeSessions(event: React.FormEvent) {
    event.preventDefault();
    if (!mergeSourceSessionId || !mergeTargetSessionId) return;
    setSaving(true);
    setError("");
    try {
      await api(`/api/table-sessions/${mergeSourceSessionId}/merge`, {
        method: "POST",
        body: JSON.stringify({ target_session_id: mergeTargetSessionId }),
      });
      setSuccess("ລວມ session ໂຕະສຳເລັດແລ້ວ");
      setMergeModalOpen(false);
      await fetchBranchLayout(selectedBranchId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "ລວມ session ບໍ່ສຳເລັດ");
    } finally {
      setSaving(false);
    }
  }

  // QR Code Handlers
  async function openTableQr(tableId: string) {
    setQrLoading(true);
    setError("");
    try {
      const data = await api<TableQrInfo>(`/api/guest/tables/${tableId}/qr`);
      setQrModalTable(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "ໂຫຼດ QR Code ບໍ່ສຳເລັດ");
    } finally {
      setQrLoading(false);
    }
  }

  async function regenerateTableQr(tableId: string) {
    setQrLoading(true);
    setError("");
    try {
      const data = await api<TableQrInfo>(
        `/api/guest/tables/${tableId}/qr/regenerate`,
        { method: "POST" },
      );
      setQrModalTable(data);
      setSuccess(`ສ້າງ QR Code ໃໝ່ສຳລັບໂຕະ ${data.table_number} ສຳເລັດແລ້ວ`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "ສ້າງ QR Code ໃໝ່ບໍ່ສຳເລັດ");
    } finally {
      setQrLoading(false);
    }
  }

  return (
    <main className="users-page">
      <div className="pos-heading">
        <div>
          <span className="eyebrow">ຜັງໂຕະ, ໂຊນບໍລິການ ແລະ QR ສັ່ງອາຫານ</span>
          <h2>ຈັດການໂຕະ (Table Management)</h2>
        </div>

        <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap", alignItems: "center" }}>
          <select
            className="branch-select"
            value={selectedBranchId}
            onChange={(e) => {
              setSelectedBranchId(e.target.value);
              setSelectedAreaFilter("all");
            }}
          >
            {branches.map((b) => (
              <option key={b.id} value={b.id}>
                {b.name} ({b.code})
              </option>
            ))}
          </select>

          <button
            type="button"
            className="secondary-button"
            onClick={() => {
              setError("");
              setSuccess("");
              setAreaModalOpen(true);
            }}
          >
            <Layers size={16} /> ເພີ່ມໂຊນ
          </button>

          <button
            type="button"
            className="primary-button"
            onClick={openCreateTableModal}
          >
            <Plus size={16} /> ເພີ່ມໂຕະໃໝ່
          </button>
        </div>
      </div>

      {/* Status Summary Pills */}
      <section className="branch-toolbar">
        <div className="branch-stats-pills">
          <button
            type="button"
            className={`user-check-pill ${statusFilter === "all" ? "checked" : ""}`}
            onClick={() => setStatusFilter("all")}
          >
            ທັງໝົດ ({counts.total})
          </button>
          <button
            type="button"
            className={`user-check-pill ${statusFilter === "available" ? "checked" : ""}`}
            onClick={() => setStatusFilter("available")}
          >
            ວ່າງ ({counts.available})
          </button>
          <button
            type="button"
            className={`user-check-pill ${statusFilter === "occupied" ? "checked" : ""}`}
            onClick={() => setStatusFilter("occupied")}
          >
            ມີລູກຄ້າ ({counts.occupied})
          </button>
          <button
            type="button"
            className={`user-check-pill ${statusFilter === "reserved" ? "checked" : ""}`}
            onClick={() => setStatusFilter("reserved")}
          >
            ຈອງແລ້ວ ({counts.reserved})
          </button>
          <button
            type="button"
            className={`user-check-pill ${statusFilter === "cleaning" ? "checked" : ""}`}
            onClick={() => setStatusFilter("cleaning")}
          >
            ທຳຄວາມສະອາດ ({counts.cleaning})
          </button>
        </div>

        <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
          <select
            className="branch-select"
            value={selectedAreaFilter}
            onChange={(e) => setSelectedAreaFilter(e.target.value)}
          >
            <option value="all">ທຸກໂຊນ / ທຸກຊັ້ນ ({areas.length})</option>
            {areas.map((a) => (
              <option key={a.id} value={a.id}>
                {a.floor_name_lo} - {a.name_lo}
              </option>
            ))}
          </select>

          <div className="pos-search" style={{ minWidth: "200px" }}>
            <Search size={16} />
            <input
              type="text"
              placeholder="ຄົ້ນຫາເບີໂຕະ..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
            />
          </div>
        </div>
      </section>

      {error && (
        <div className="menu-alert error-alert" role="alert">
          <span>
            <AlertCircle size={16} /> {error}
          </span>
        </div>
      )}

      {success && (
        <div className="menu-alert success-alert" role="status">
          <span>
            <CheckCircle2 size={16} /> {success}
          </span>
        </div>
      )}

      {loading ? (
        <div className="pos-loading">ກຳລັງໂຫຼດຂໍ້ມູນໂຕະ...</div>
      ) : filteredTables.length === 0 ? (
        <div className="report-card" style={{ textAlign: "center", padding: "2.5rem 1rem" }}>
          <p style={{ color: "#6b7280", marginBottom: "0.75rem" }}>
            ຍັງບໍ່ມີຂໍ້ມູນໂຕະໃນເງື່ອນໄຂທີ່ເລືອກ
          </p>
          <button type="button" className="primary-button" onClick={openCreateTableModal}>
            <Plus size={16} /> ສ້າງໂຕະທຳອິດ
          </button>
        </div>
      ) : (
        <section className="users-grid">
          {filteredTables.map((table) => {
            const area = areaMap.get(table.area_id);
            const stMeta = STATUS_META[table.status] || STATUS_META.available;
            return (
              <article key={table.id} className="report-card">
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "flex-start",
                    gap: "0.5rem",
                  }}
                >
                  <div>
                    <h3 style={{ margin: 0, fontSize: "1.15rem" }}>
                      ໂຕະ {table.table_number}
                    </h3>
                    <small style={{ color: "#6b7280" }}>
                      {area ? `${area.floor_name_lo} • ${area.name_lo}` : "ບໍ່ລະບຸໂຊນ"}
                    </small>
                  </div>

                  <span className={`branch-pill ${stMeta.badgeClass}`}>
                    {stMeta.label}
                  </span>
                </div>

                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: "0.4rem",
                    margin: "0.65rem 0",
                    fontSize: "0.88rem",
                    color: "#374151",
                  }}
                >
                  <Users size={15} />
                  <span>ຮອງຮັບ {table.capacity} ບ່ອນນັ່ງ</span>
                  {!table.is_active && (
                    <span className="branch-pill" style={{ background: "#fee2e2", color: "#b91c1c" }}>
                      ປິດໃຊ້ງານ
                    </span>
                  )}
                </div>

                {/* Quick Status Switcher */}
                <div style={{ marginBottom: "0.75rem" }}>
                  <select
                    className="branch-select"
                    style={{ width: "100%" }}
                    value={table.status}
                    disabled={table.status === "occupied"}
                    onChange={(e) =>
                      handleChangeTableStatus(
                        table,
                        e.target.value as DiningTable["status"],
                      )
                    }
                  >
                    <option value="available">ສະຖານະ: ວ່າງ (Available)</option>
                    {table.status === "occupied" && (
                      <option value="occupied">ສະຖານະ: ມີລູກຄ້າ (Occupied)</option>
                    )}
                    <option value="reserved">ສະຖານະ: ຈອງແລ້ວ (Reserved)</option>
                    <option value="cleaning">ສະຖານະ: ທຳຄວາມສະອາດ (Cleaning)</option>
                  </select>
                </div>

                {/* Card Actions */}
                <div
                  style={{
                    display: "flex",
                    gap: "0.5rem",
                    justifyContent: "flex-end",
                    flexWrap: "wrap",
                  }}
                >
                  {table.status === "occupied" && table.active_session && (
                    <button
                      type="button"
                      className="secondary-button"
                      onClick={() => openMergeModal(table)}
                    >
                      <Layers size={14} /> ລວມ Session
                    </button>
                  )}
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={() => openTableQr(table.id)}
                    disabled={qrLoading}
                  >
                    <QrCode size={14} /> QR ສັ່ງອາຫານ
                  </button>

                  <button
                    type="button"
                    className="secondary-button"
                    onClick={() => openEditTableModal(table)}
                  >
                    <Edit3 size={14} /> ແກ້ໄຂ
                  </button>
                </div>
              </article>
            );
          })}
        </section>
      )}

      {/* Create Area Modal */}
      {areaModalOpen && (
        <div className="pos-modal-backdrop" role="dialog" aria-modal="true">
          <div className="pos-modal-card user-modal-card">
            <div className="pos-modal-header">
              <div>
                <h3>ເພີ່ມໂຊນ / ຊັ້ນບໍລິການໃໝ່</h3>
                <p>ແບ່ງໂຊນໂຕະ ເຊັ່ນ: ໂຊນຫ້ອງແອ, ໂຊນສວນ, ຊັ້ນ 1, ຊັ້ນ 2</p>
              </div>
              <button
                type="button"
                className="icon-button"
                onClick={() => setAreaModalOpen(false)}
              >
                <X size={18} />
              </button>
            </div>

            <form className="branch-form" onSubmit={handleCreateArea}>
              <div className="branch-form-grid">
                <label className="branch-field">
                  <span>ຊື່ຊັ້ນ (ພາສາລາວ) *</span>
                  <input
                    type="text"
                    required
                    value={areaForm.floor_name_lo}
                    onChange={(e) =>
                      setAreaForm({ ...areaForm, floor_name_lo: e.target.value })
                    }
                  />
                </label>

                <label className="branch-field">
                  <span>ຊື່ຊັ້ນ (ພາສາອັງກິດ)</span>
                  <input
                    type="text"
                    value={areaForm.floor_name_en}
                    onChange={(e) =>
                      setAreaForm({ ...areaForm, floor_name_en: e.target.value })
                    }
                  />
                </label>

                <label className="branch-field">
                  <span>ຊື່ໂຊນ (ພາສາລາວ) *</span>
                  <input
                    type="text"
                    required
                    placeholder="ເຊັ່ນ: ໂຊນຫ້ອງແອ"
                    value={areaForm.name_lo}
                    onChange={(e) =>
                      setAreaForm({ ...areaForm, name_lo: e.target.value })
                    }
                  />
                </label>

                <label className="branch-field">
                  <span>ຊື່ໂຊນ (ພາສາອັງກິດ)</span>
                  <input
                    type="text"
                    placeholder="Indoor AC"
                    value={areaForm.name_en}
                    onChange={(e) =>
                      setAreaForm({ ...areaForm, name_en: e.target.value })
                    }
                  />
                </label>
              </div>

              <div className="pos-modal-footer">
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => setAreaModalOpen(false)}
                >
                  ຍົກເລີກ
                </button>
                <button type="submit" className="primary-button" disabled={saving}>
                  {saving ? "ກຳລັງບັນທຶກ..." : "ບັນທຶກໂຊນ"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Create / Edit Table Modal */}
      {tableModalOpen && (
        <div className="pos-modal-backdrop" role="dialog" aria-modal="true">
          <div className="pos-modal-card user-modal-card">
            <div className="pos-modal-header">
              <div>
                <h3>{editingTable ? `ແກ້ໄຂໂຕະ ${editingTable.table_number}` : "ເພີ່ມໂຕະໃໝ່"}</h3>
                <p>ກຳນົດເບີໂຕະ, ໂຊນບໍລິການ ແລະ ຈຳນວນບ່ອນນັ່ງ</p>
              </div>
              <button
                type="button"
                className="icon-button"
                onClick={() => setTableModalOpen(false)}
              >
                <X size={18} />
              </button>
            </div>

            <form className="branch-form" onSubmit={handleSaveTable}>
              <div className="branch-form-grid">
                <label className="branch-field">
                  <span>ໂຊນ / ຊັ້ນ *</span>
                  <select
                    required
                    value={tableForm.area_id}
                    onChange={(e) =>
                      setTableForm({ ...tableForm, area_id: e.target.value })
                    }
                  >
                    {areas.map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.floor_name_lo} - {a.name_lo}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="branch-field">
                  <span>ເບີໂຕະ / ຊື່ໂຕະ *</span>
                  <input
                    type="text"
                    required
                    placeholder="ເຊັ່ນ: A1, T-01, VIP-1"
                    value={tableForm.table_number}
                    onChange={(e) =>
                      setTableForm({ ...tableForm, table_number: e.target.value })
                    }
                  />
                </label>

                <label className="branch-field">
                  <span>ຈຳນວນບ່ອນນັ່ງ (ຄົນ) *</span>
                  <input
                    type="number"
                    min={1}
                    max={50}
                    required
                    value={tableForm.capacity}
                    onChange={(e) =>
                      setTableForm({ ...tableForm, capacity: e.target.value })
                    }
                  />
                </label>

                {editingTable && (
                  <label
                    className="branch-field"
                    style={{ flexDirection: "row", alignItems: "center", gap: "0.5rem" }}
                  >
                    <input
                      type="checkbox"
                      checked={tableForm.is_active}
                      onChange={(e) =>
                        setTableForm({ ...tableForm, is_active: e.target.checked })
                      }
                    />
                    <span>ເປີດໃຊ້ງານໂຕະນີ້</span>
                  </label>
                )}
              </div>

              <div className="pos-modal-footer">
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => setTableModalOpen(false)}
                >
                  ຍົກເລີກ
                </button>
                <button type="submit" className="primary-button" disabled={saving}>
                  {saving ? "ກຳລັງບັນທຶກ..." : "ບັນທຶກຂໍ້ມູນໂຕະ"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {mergeModalOpen && (
        <div className="pos-modal-backdrop" role="dialog" aria-modal="true" onClick={() => setMergeModalOpen(false)}>
          <form className="pos-modal-card" onSubmit={handleMergeSessions} onClick={(event) => event.stopPropagation()}>
            <div className="pos-modal-header">
              <h3>ລວມ Session ໂຕະ</h3>
              <button type="button" className="icon-button" onClick={() => setMergeModalOpen(false)}>
                <X size={18} />
              </button>
            </div>
            <label className="branch-field">
              ເລືອກ Session ປາຍທາງ
              <select
                className="branch-select"
                value={mergeTargetSessionId}
                onChange={(event) => setMergeTargetSessionId(event.target.value)}
                required
              >
                <option value="">-- ເລືອກໂຕະ --</option>
                {tables
                  .filter((table) => table.status === "occupied" && table.active_session)
                  .filter((table) => table.active_session?.id !== mergeSourceSessionId)
                  .map((table) => (
                    <option key={table.id} value={table.active_session?.id}>
                      ໂຕະ {table.table_number}
                    </option>
                  ))}
              </select>
            </label>
            <div className="pos-modal-footer">
              <button type="button" className="secondary-button" onClick={() => setMergeModalOpen(false)}>
                ຍົກເລີກ
              </button>
              <button type="submit" className="primary-button" disabled={saving || !mergeTargetSessionId}>
                {saving ? "ກຳລັງລວມ..." : "ລວມ Session"}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* QR Code Modal for Guest Self-Ordering */}
      {qrModalTable && (
        <div
          className="pos-modal-backdrop"
          role="dialog"
          aria-modal="true"
          onClick={() => setQrModalTable(null)}
        >
          <div
            className="pos-modal-card"
            style={{ maxWidth: "400px", textAlign: "center" }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="pos-modal-header">
              <h3>QR Code ໂຕະ {qrModalTable.table_number}</h3>
              <button
                type="button"
                className="icon-button"
                onClick={() => setQrModalTable(null)}
              >
                <X size={18} />
              </button>
            </div>

            {(() => {
              const orderUrl = `${window.location.origin}/order/${qrModalTable.token}`;
              const qrImgUrl = `https://api.qrserver.com/v1/create-qr-code/?size=240x240&data=${encodeURIComponent(orderUrl)}`;
              return (
                <div style={{ padding: "1rem 0" }}>
                  <img
                    src={qrImgUrl}
                    alt={`QR ໂຕະ ${qrModalTable.table_number}`}
                    style={{
                      width: 220,
                      height: 220,
                      margin: "0 auto",
                      border: "1px solid #e5e7eb",
                      borderRadius: "12px",
                      padding: "8px",
                    }}
                  />
                  <p style={{ fontWeight: 700, margin: "0.75rem 0 0.25rem" }}>
                    ສະແກນເພື່ອສັ່ງອາຫານ • ໂຕະ {qrModalTable.table_number}
                  </p>
                  <a
                    href={orderUrl}
                    target="_blank"
                    rel="noreferrer"
                    style={{
                      fontSize: "0.78rem",
                      color: "#2563eb",
                      wordBreak: "break-all",
                    }}
                  >
                    {orderUrl}
                  </a>

                  <div
                    style={{
                      display: "flex",
                      gap: "0.5rem",
                      justifyContent: "center",
                      marginTop: "1rem",
                      flexWrap: "wrap",
                    }}
                  >
                    <button
                      type="button"
                      className="secondary-button"
                      onClick={() => regenerateTableQr(qrModalTable.table_id)}
                      disabled={qrLoading}
                    >
                      <RefreshCw size={14} /> ປ່ຽນ QR ໃໝ່
                    </button>
                    <button
                      type="button"
                      className="primary-button"
                      onClick={() => window.print()}
                    >
                      <Printer size={15} /> ພິມ QR Code
                    </button>
                  </div>
                </div>
              );
            })()}
          </div>
        </div>
      )}
    </main>
  );
}