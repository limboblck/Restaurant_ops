import { useEffect, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Edit3,
  FileText,
  PackageCheck,
  Phone,
  Plus,
  Power,
  Search,
  Trash2,
  Truck,
  UserCheck,
  X,
  XCircle,
} from "lucide-react";
import { api } from "./api";

type BranchOption = {
  id: string;
  name: string;
  code: string;
};

type SupplierRecord = {
  id: string;
  restaurant_id: string;
  name: string;
  contact_person?: string | null;
  phone?: string | null;
  email?: string | null;
  address?: string | null;
  notes?: string | null;
  is_active: boolean;
};

type InventoryOption = {
  id: string;
  sku: string;
  barcode?: string | null;
  name_lo: string;
  unit: string;
  current_stock: string | number;
  unit_cost: string | number;
  is_active: boolean;
};

type PurchaseOrderItemRecord = {
  id: string;
  inventory_item_id: string;
  sku_snapshot: string;
  name_lo_snapshot: string;
  unit_snapshot: string;
  quantity: string | number;
  unit_cost: string | number;
  line_total: string | number;
};

type PurchaseOrderRecord = {
  id: string;
  branch_id: string;
  supplier_id: string;
  supplier_name: string;
  po_number: string;
  status: "ordered" | "received" | "cancelled";
  total_amount: string | number;
  notes?: string | null;
  ordered_at: string;
  received_at?: string | null;
  items: PurchaseOrderItemRecord[];
};

type PurchaseReport = {
  branch_id: string;
  date_from?: string | null;
  date_to?: string | null;
  supplier_id?: string | null;
  status_filter: string;
  order_count: number;
  total_amount: string | number;
  by_status: Array<{ key: string; label: string; order_count: number; total_amount: string | number }>;
  by_supplier: Array<{ key: string; label: string; order_count: number; total_amount: string | number }>;
};

type SupplierFormState = {
  name: string;
  contact_person: string;
  phone: string;
  email: string;
  address: string;
  notes: string;
  is_active: boolean;
};

type DraftPOLine = {
  inventory_item_id: string;
  quantity: string;
  unit_cost: string;
};

const EMPTY_SUPPLIER: SupplierFormState = {
  name: "",
  contact_person: "",
  phone: "",
  email: "",
  address: "",
  notes: "",
  is_active: true,
};

function formatNum(val: string | number | undefined): string {
  const n = Number(val ?? 0);
  if (Number.isNaN(n)) return "0";
  return new Intl.NumberFormat("lo-LA", { maximumFractionDigits: 3 }).format(n);
}

function formatLAK(val: string | number | undefined): string {
  const n = Number(val ?? 0);
  if (Number.isNaN(n)) return "0 ກີບ";
  return `${new Intl.NumberFormat("lo-LA", { maximumFractionDigits: 0 }).format(n)} ກີບ`;
}

function formatDateTime(iso?: string | null): string {
  if (!iso) return "-";
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  return dt.toLocaleString("lo-LA", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export default function PurchasingPage() {
  const [activeTab, setActiveTab] = useState<"orders" | "suppliers" | "reports">("orders");
  const [branches, setBranches] = useState<BranchOption[]>([]);
  const [selectedBranchId, setSelectedBranchId] = useState("");

  const [suppliers, setSuppliers] = useState<SupplierRecord[]>([]);
  const [orders, setOrders] = useState<PurchaseOrderRecord[]>([]);
  const [report, setReport] = useState<PurchaseReport | null>(null);
  const [reportLoading, setReportLoading] = useState(false);
  const [inventoryItems, setInventoryItems] = useState<InventoryOption[]>([]);

  const [statusFilter, setStatusFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [modalError, setModalError] = useState("");
  const [success, setSuccess] = useState("");

  // Supplier Modal
  const [supplierModalOpen, setSupplierModalOpen] = useState(false);
  const [editingSupplier, setEditingSupplier] = useState<SupplierRecord | null>(null);
  const [supplierForm, setSupplierForm] = useState<SupplierFormState>(EMPTY_SUPPLIER);

  // Create PO Modal
  const [poModalOpen, setPoModalOpen] = useState(false);
  const [poSupplierId, setPoSupplierId] = useState("");
  const [poNotes, setPoNotes] = useState("");
  const [receiveImmediately, setReceiveImmediately] = useState(false);
  const [poLines, setPoLines] = useState<DraftPOLine[]>([]);

  // PO Detail Modal
  const [detailPO, setDetailPO] = useState<PurchaseOrderRecord | null>(null);
  const [poBarcode, setPoBarcode] = useState("");
  const [reportSupplierId, setReportSupplierId] = useState("all");
  const [reportDateFrom, setReportDateFrom] = useState("");
  const [reportDateTo, setReportDateTo] = useState("");
  const [reportStatus, setReportStatus] = useState("all");

  useEffect(() => {
    let active = true;
    async function init() {
      try {
        const [branchList, supplierList] = await Promise.all([
          api<BranchOption[]>("/api/orders/branches"),
          api<SupplierRecord[]>("/api/purchasing/suppliers"),
        ]);
        if (!active) return;
        setBranches(branchList);
        setSuppliers(supplierList);
        if (branchList.length > 0) {
          setSelectedBranchId(branchList[0].id);
        } else {
          setLoading(false);
        }
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : "ໂຫຼດຂໍ້ມູນເບື້ອງຕົ້ນບໍ່ສຳເລັດ");
          setLoading(false);
        }
      }
    }
    void init();
    return () => {
      active = false;
    };
  }, []);

  async function loadBranchData(branchId: string) {
    if (!branchId) return;
    setLoading(true);
    setError("");
    try {
      const [poList, invList, supList] = await Promise.all([
        api<PurchaseOrderRecord[]>(`/api/purchasing/orders?branch_id=${encodeURIComponent(branchId)}`),
        api<InventoryOption[]>(`/api/inventory?branch_id=${encodeURIComponent(branchId)}`),
        api<SupplierRecord[]>("/api/purchasing/suppliers"),
      ]);
      setOrders(poList);
      setInventoryItems(invList.filter((i) => i.is_active));
      setSuppliers(supList);
    } catch (err) {
      setError(err instanceof Error ? err.message : "ໂຫຼດຂໍ້ມູນການສັ່ງຊື້ບໍ່ສຳເລັດ");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (selectedBranchId) {
      void loadBranchData(selectedBranchId);
    }
  }, [selectedBranchId]);

  useEffect(() => {
    if (!selectedBranchId || activeTab !== "reports") return;
    const params = new URLSearchParams({ branch_id: selectedBranchId, status_filter: reportStatus });
    if (reportSupplierId !== "all") params.set("supplier_id", reportSupplierId);
    if (reportDateFrom) params.set("date_from", reportDateFrom);
    if (reportDateTo) params.set("date_to", reportDateTo);
    let active = true;
    setReportLoading(true);
    api<PurchaseReport>(`/api/purchasing/reports/summary?${params.toString()}`)
      .then((result) => {
        if (active) {
          setReport(result);
          setError("");
          setReportLoading(false);
        }
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "ໂຫຼດລາຍງານບໍ່ສຳເລັດ");
          setReportLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, [selectedBranchId, activeTab, reportSupplierId, reportDateFrom, reportDateTo, reportStatus]);

  // --- Supplier Handlers ---
  function openCreateSupplier() {
    setEditingSupplier(null);
    setSupplierForm(EMPTY_SUPPLIER);
    setModalError("");
    setSupplierModalOpen(true);
  }

  function openEditSupplier(s: SupplierRecord) {
    setEditingSupplier(s);
    setSupplierForm({
      name: s.name,
      contact_person: s.contact_person ?? "",
      phone: s.phone ?? "",
      email: s.email ?? "",
      address: s.address ?? "",
      notes: s.notes ?? "",
      is_active: s.is_active,
    });
    setModalError("");
    setSupplierModalOpen(true);
  }

  async function handleSaveSupplier(event: React.FormEvent) {
    event.preventDefault();
    setModalError("");
    if (!supplierForm.name.trim()) {
      setModalError("ກະລຸນາປ້ອນຊື່ຮ້ານຄ້າ / ຜູ້ສະໜອງ");
      return;
    }

    setSaving(true);
    try {
      const payload = {
        name: supplierForm.name.trim(),
        contact_person: supplierForm.contact_person.trim() || null,
        phone: supplierForm.phone.trim() || null,
        email: supplierForm.email.trim() || null,
        address: supplierForm.address.trim() || null,
        notes: supplierForm.notes.trim() || null,
        ...(editingSupplier ? { is_active: supplierForm.is_active } : {}),
      };

      if (editingSupplier) {
        await api<SupplierRecord>(`/api/purchasing/suppliers/${editingSupplier.id}`, {
          method: "PATCH",
          body: JSON.stringify(payload),
        });
        setSuccess("ອັບເດດຂໍ້ມູນຜູ້ສະໜອງສຳເລັດແລ້ວ");
      } else {
        await api<SupplierRecord>("/api/purchasing/suppliers", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        setSuccess("ເພີ່ມຜູ້ສະໜອງໃໝ່ສຳເລັດແລ້ວ");
      }

      setSupplierModalOpen(false);
      await loadBranchData(selectedBranchId);
    } catch (err) {
      setModalError(err instanceof Error ? err.message : "ບັນທຶກຂໍ້ມູນຜູ້ສະໜອງບໍ່ສຳເລັດ");
    } finally {
      setSaving(false);
    }
  }

  async function toggleSupplierActive(s: SupplierRecord) {
    setError("");
    setSuccess("");
    try {
      await api<SupplierRecord>(`/api/purchasing/suppliers/${s.id}`, {
        method: "PATCH",
        body: JSON.stringify({ is_active: !s.is_active }),
      });
      setSuccess(
        !s.is_active
          ? `ເປີດໃຊ້ງານຜູ້ສະໜອງ "${s.name}" ແລ້ວ`
          : `ປິດການໃຊ້ງານຜູ້ສະໜອງ "${s.name}" ແລ້ວ`,
      );
      await loadBranchData(selectedBranchId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "ປ່ຽນສະຖານະບໍ່ສຳເລັດ");
    }
  }

  // --- Purchase Order Handlers ---
  function openCreatePOModal() {
    const activeSuppliers = suppliers.filter((s) => s.is_active);
    setPoSupplierId(activeSuppliers[0]?.id || "");
    setPoNotes("");
    setPoBarcode("");
    setReceiveImmediately(false);
    if (inventoryItems.length > 0) {
      setPoLines([
        {
          inventory_item_id: inventoryItems[0].id,
          quantity: "1",
          unit_cost: String(inventoryItems[0].unit_cost || 0),
        },
      ]);
    } else {
      setPoLines([]);
    }
    setModalError("");
    setPoModalOpen(true);
  }
function addPOLine() {
    if (inventoryItems.length === 0) return;
    const usedIds = new Set(poLines.map((l) => l.inventory_item_id));
    const unusedItem = inventoryItems.find((item) => !usedIds.has(item.id));

    if (!unusedItem) {
      setModalError("ວັດຖຸດິບທຸກລາຍການໃນສາຂານີ້ຖືກເພີ່ມລົງໃນໃບສັ່ງຊື້ແລ້ວ (ສາມາດແກ້ໄຂຈຳນວນໃນແຖວໄດ້ເລີຍ)");
      return;
    }

    setModalError("");
    setPoLines([
      ...poLines,
      {
        inventory_item_id: unusedItem.id,
        quantity: "1",
        unit_cost: String(unusedItem.unit_cost || 0),
      },
    ]);
  }

  function updatePOLine(index: number, patch: Partial<DraftPOLine>) {
    setModalError("");
    setPoLines((prev) => {
      // ຖ້າມີການປ່ຽນເລືອກວັດຖຸດິບ ແລະ ຊ້ຳກັບແຖວອື່ນທີ່ມີຢູ່ແລ້ວ -> ລວມຈຳນວນເຂົ້າແຖວເດີມແລ້ວລົບແຖວຊ້ຳອອກ
      if (patch.inventory_item_id) {
        const duplicateIdx = prev.findIndex(
          (line, i) => i !== index && line.inventory_item_id === patch.inventory_item_id,
        );
        if (duplicateIdx !== -1) {
          const currentQty = Number(prev[index].quantity) || 0;
          const existingQty = Number(prev[duplicateIdx].quantity) || 0;
          return prev
            .map((line, i) =>
              i === duplicateIdx
                ? { ...line, quantity: String(existingQty + currentQty) }
                : line,
            )
            .filter((_, i) => i !== index);
        }
      }

      return prev.map((line, i) => {
        if (i !== index) return line;
        const next = { ...line, ...patch };
        if (patch.inventory_item_id) {
          const found = inventoryItems.find((item) => item.id === patch.inventory_item_id);
          if (found) {
            next.unit_cost = String(found.unit_cost || 0);
          }
        }
        return next;
      });
    });
  }

  function removePOLine(index: number) {
    setPoLines((prev) => prev.filter((_, i) => i !== index));
  }

  async function addItemByBarcode() {
    const code = poBarcode.trim();
    if (!selectedBranchId || !code) return;
    setModalError("");
    try {
      const found = await api<InventoryOption>(
        `/api/inventory/lookup?branch_id=${encodeURIComponent(selectedBranchId)}&code=${encodeURIComponent(code)}`,
      );
      if (!inventoryItems.some((item) => item.id === found.id)) {
        throw new Error("ລາຍການນີ້ບໍ່ຢູ່ໃນສາງທີ່ເລືອກ");
      }
      const existingIndex = poLines.findIndex((line) => line.inventory_item_id === found.id);
      if (existingIndex >= 0) {
        const existing = poLines[existingIndex];
        updatePOLine(existingIndex, { quantity: String((Number(existing.quantity) || 0) + 1) });
      } else {
        setPoLines((previous) => [
          ...previous,
          { inventory_item_id: found.id, quantity: "1", unit_cost: String(found.unit_cost || 0) },
        ]);
      }
      setPoBarcode("");
    } catch (err) {
      setModalError(err instanceof Error ? err.message : "ຄົ້ນຫາ Barcode ບໍ່ສຳເລັດ");
    }
  }

  async function handleCreatePO(event: React.FormEvent) {
    event.preventDefault();
    setModalError("");
    if (!poSupplierId) {
      setModalError("ກະລຸນາເລືອກຜູ້ສະໜອງ (Supplier)");
      return;
    }
    if (poLines.length === 0) {
      setModalError("ກະລຸນາເພີ່ມລາຍການວັດຖຸດິບຢ່າງໜ້ອຍ 1 ລາຍການ");
      return;
    }

    const parsedItems = poLines.map((line) => ({
      inventory_item_id: line.inventory_item_id,
      quantity: Number(line.quantity),
      unit_cost: Number(line.unit_cost) || 0,
    }));

    if (parsedItems.some((it) => !it.inventory_item_id || Number.isNaN(it.quantity) || it.quantity <= 0)) {
      setModalError("ກະລຸນາກວດສອບລາຍການວັດຖຸດິບ ແລະ ຈຳນວນສັ່ງຊື້ໃຫ້ຖືກຕ້ອງ");
      return;
    }

    setSaving(true);
    try {
      const created = await api<PurchaseOrderRecord>("/api/purchasing/orders", {
        method: "POST",
        body: JSON.stringify({
          branch_id: selectedBranchId,
          supplier_id: poSupplierId,
          notes: poNotes.trim() || null,
          receive_immediately: receiveImmediately,
          items: parsedItems,
        }),
      });
      setPoModalOpen(false);
      setSuccess(
        receiveImmediately
          ? `ສ້າງໃບສັ່ງຊື້ ${created.po_number} ແລະ ຮັບສິນຄ້າເຂົ້າສາງສຳເລັດແລ້ວ`
          : `ສ້າງໃບສັ່ງຊື້ ${created.po_number} ສຳເລັດແລ້ວ`,
      );
      await loadBranchData(selectedBranchId);
    } catch (err) {
      setModalError(err instanceof Error ? err.message : "ສ້າງໃບສັ່ງຊື້ບໍ່ສຳເລັດ");
    } finally {
      setSaving(false);
    }
  }

  async function handleReceivePO(po: PurchaseOrderRecord) {
    setError("");
    setSuccess("");
    setModalError("");
    setSaving(true);
    try {
      const updated = await api<PurchaseOrderRecord>(`/api/purchasing/orders/${po.id}/receive`, {
        method: "POST",
      });
      setSuccess(`ຮັບສິນຄ້າຈາກ ${updated.po_number} ເຂົ້າສາງ ແລະ ບວກຍອດສະຕັອກອັດຕະໂນມັດແລ້ວ!`);
      setDetailPO(null);
      await loadBranchData(selectedBranchId);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "ຮັບສິນຄ້າເຂົ້າສາງບໍ່ສຳເລັດ";
      setError(msg);
      setModalError(msg);
    } finally {
      setSaving(false);
    }
  }

  async function handleCancelPO(po: PurchaseOrderRecord) {
    setError("");
    setSuccess("");
    setSaving(true);
    try {
      const updated = await api<PurchaseOrderRecord>(`/api/purchasing/orders/${po.id}/cancel`, {
        method: "POST",
      });
      setSuccess(`ຍົກເລີກໃບສັ່ງຊື້ ${updated.po_number} ແລ້ວ`);
      setDetailPO(null);
      await loadBranchData(selectedBranchId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "ຍົກເລີກໃບສັ່ງຊື້ບໍ່ສຳເລັດ");
    } finally {
      setSaving(false);
    }
  }

  const draftPOTotal = poLines.reduce((sum, line) => {
    const q = Number(line.quantity) || 0;
    const c = Number(line.unit_cost) || 0;
    return sum + q * c;
  }, 0);

  const filteredOrders = orders.filter((po) => {
    if (statusFilter !== "all" && po.status !== statusFilter) return false;
    const q = search.trim().toLowerCase();
    if (!q) return true;
    return (
      po.po_number.toLowerCase().includes(q) ||
      po.supplier_name.toLowerCase().includes(q)
    );
  });

  const filteredSuppliers = suppliers.filter((s) => {
    const q = search.trim().toLowerCase();
    if (!q) return true;
    return (
      s.name.toLowerCase().includes(q) ||
      (s.contact_person ?? "").toLowerCase().includes(q) ||
      (s.phone ?? "").toLowerCase().includes(q)
    );
  });

  const orderedCount = orders.filter((o) => o.status === "ordered").length;
  const receivedCount = orders.filter((o) => o.status === "received").length;

  return (
    <main className="users-page">
      <div className="pos-heading">
        <div>
          <span className="eyebrow">ການຈັດຊື້ວັດຖຸດິບ ແລະ ຜູ້ສະໜອງ</span>
          <h2>ການສັ່ງຊື້ (Purchasing)</h2>
        </div>

        <div style={{ display: "flex", gap: "0.65rem", flexWrap: "wrap" }}>
          <select
            className="user-role-filter"
            value={selectedBranchId}
            onChange={(e) => setSelectedBranchId(e.target.value)}
          >
            {branches.map((b) => (
              <option key={b.id} value={b.id}>
                ສາຂາ: {b.name} ({b.code})
              </option>
            ))}
          </select>

          <button type="button" className="secondary-button" onClick={openCreateSupplier}>
            <Plus size={16} /> ເພີ່ມຜູ້ສະໜອງ
          </button>

          <button
            type="button"
            className="primary-button"
            onClick={openCreatePOModal}
            disabled={!selectedBranchId}
          >
            <Plus size={18} /> ສ້າງໃບສັ່ງຊື້ (PO)
          </button>
        </div>
      </div>

      {/* Mode Switcher & Search Toolbar */}
      <section className="branch-toolbar">
        <div className="branch-stats-pills">
          <button
            type="button"
            className={`user-check-pill ${activeTab === "orders" ? "checked" : ""}`}
            onClick={() => setActiveTab("orders")}
          >
            <FileText size={15} /> ໃບສັ່ງຊື້ ({orders.length})
          </button>
          <button
            type="button"
            className={`user-check-pill ${activeTab === "suppliers" ? "checked" : ""}`}
            onClick={() => setActiveTab("suppliers")}
          >
            <Truck size={15} /> ຜູ້ສະໜອງ ({suppliers.length})
          </button>
          <button
            type="button"
            className={`user-check-pill ${activeTab === "reports" ? "checked" : ""}`}
            onClick={() => setActiveTab("reports")}
          >
            <FileText size={15} /> ລາຍງານຈັດຊື້
          </button>
          {activeTab === "orders" && (
            <>
              <span className="branch-pill">ລໍຖ້າຮັບສິນຄ້າ: <strong>{orderedCount}</strong></span>
              <span className="branch-pill active">ຮັບເຂົ້າສາງແລ້ວ: <strong>{receivedCount}</strong></span>
            </>
          )}
        </div>

        <div className="user-filters-group">
          {activeTab === "orders" && (
            <select
              className="user-role-filter"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              <option value="all">ທຸກສະຖານະ (All)</option>
              <option value="ordered">ລໍຖ້າຮັບສິນຄ້າ (Ordered)</option>
              <option value="received">ຮັບເຂົ້າສາງແລ້ວ (Received)</option>
              <option value="cancelled">ຍົກເລີກ (Cancelled)</option>
            </select>
          )}

          {activeTab !== "reports" ? (
            <div className="branch-search-box">
              <Search size={17} />
              <input
                type="text"
                placeholder={
                  activeTab === "orders"
                    ? "ຄົ້ນຫາເລກທີ PO ຫຼື ຜູ້ສະໜອງ..."
                    : "ຄົ້ນຫາຊື່ຜູ້ສະໜອງ ຫຼື ເບີໂທ..."
                }
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
          ) : (
            <>
              <input aria-label="ວັນທີເລີ່ມ" className="user-role-filter" type="date" value={reportDateFrom} onChange={(event) => setReportDateFrom(event.target.value)} />
              <input aria-label="ວັນທີສິ້ນສຸດ" className="user-role-filter" type="date" value={reportDateTo} onChange={(event) => setReportDateTo(event.target.value)} />
              <select className="user-role-filter" value={reportSupplierId} onChange={(event) => setReportSupplierId(event.target.value)}>
                <option value="all">ຜູ້ສະໜອງທັງໝົດ</option>
                {suppliers.map((supplier) => <option key={supplier.id} value={supplier.id}>{supplier.name}</option>)}
              </select>
              <select className="user-role-filter" value={reportStatus} onChange={(event) => setReportStatus(event.target.value)}>
                <option value="all">ທຸກສະຖານະ</option>
                <option value="ordered">ລໍຖ້າຮັບ</option>
                <option value="received">ຮັບແລ້ວ</option>
                <option value="cancelled">ຍົກເລີກ</option>
              </select>
            </>
          )}
        </div>
      </section>

      {error && (
        <div className="menu-alert error-alert" role="alert">
          <span><AlertCircle size={16} /> {error}</span>
        </div>
      )}

      {success && (
        <div className="menu-alert success-alert" role="status">
          <span><CheckCircle2 size={16} /> {success}</span>
        </div>
      )}

      {loading ? (
        <div className="pos-loading">ກຳລັງໂຫຼດຂໍ້ມູນການສັ່ງຊື້...</div>
      ) : activeTab === "orders" ? (
        filteredOrders.length === 0 ? (
          <div className="report-card" style={{ alignItems: "center", padding: "3rem 1rem" }}>
            <FileText size={40} color="#9ca3af" />
            <p className="report-empty-text">ຍັງບໍ່ມີໃບສັ່ງຊື້ວັດຖຸດິບໃນສາຂານີ້</p>
          </div>
        ) : (
          <div className="report-card" style={{ padding: 0, overflow: "hidden" }}>
            <div className="report-table-wrap">
              <table className="report-table">
                <thead>
                  <tr>
                    <th>ເລກທີໃບສັ່ງຊື້ (PO)</th>
                    <th>ຜູ້ສະໜອງ (Supplier)</th>
                    <th>ລາຍການ</th>
                    <th>ວັນທີສັ່ງຊື້</th>
                    <th style={{ textAlign: "right" }}>ຍອດລວມ</th>
                    <th>ສະຖານະ</th>
                    <th style={{ textAlign: "right" }}>ຈັດການ</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredOrders.map((po) => (
                    <tr key={po.id}>
                      <td>
                        <strong className="branch-code">{po.po_number}</strong>
                      </td>
                      <td>
                        <strong>{po.supplier_name}</strong>
                      </td>
                      <td>
                        {po.items.length} ລາຍການ (
                        {po.items
                          .slice(0, 2)
                          .map((i) => `${i.name_lo_snapshot} x${formatNum(i.quantity)}`)
                          .join(", ")}
                        {po.items.length > 2 ? "..." : ""})
                      </td>
                      <td style={{ fontSize: "0.84rem", color: "#4b5563" }}>
                        {formatDateTime(po.ordered_at)}
                      </td>
                      <td style={{ textAlign: "right" }}>
                        <strong>{formatLAK(po.total_amount)}</strong>
                      </td>
                      <td>
                        {po.status === "received" ? (
                          <span className="branch-status-badge active">ຮັບເຂົ້າສາງແລ້ວ</span>
                        ) : po.status === "cancelled" ? (
                          <span className="branch-status-badge inactive">ຍົກເລີກ</span>
                        ) : (
                          <span
                            className="branch-status-badge"
                            style={{ background: "#fef3c7", color: "#b45309" }}
                          >
                            ລໍຖ້າຮັບສິນຄ້າ
                          </span>
                        )}
                      </td>
                      <td>
                        <div style={{ display: "flex", gap: "0.35rem", justifyContent: "flex-end" }}>
                          <button
                            type="button"
                            className="secondary-button"
                            style={{ padding: "0.35rem 0.6rem", fontSize: "0.8rem" }}
                            onClick={() => {
                              setModalError("");
                              setDetailPO(po);
                            }}
                          >
                            ລາຍລະອຽດ
                          </button>
                          {po.status === "ordered" && (
                            <button
                              type="button"
                              className="primary-button"
                              style={{ padding: "0.35rem 0.65rem", fontSize: "0.8rem" }}
                              disabled={saving}
                              onClick={() => handleReceivePO(po)}
                            >
                              <PackageCheck size={14} /> ຮັບເຂົ້າສາງ
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )
      ) : activeTab === "suppliers" && filteredSuppliers.length === 0 ? (
        <div className="report-card" style={{ alignItems: "center", padding: "3rem 1rem" }}>
          <Truck size={40} color="#9ca3af" />
          <p className="report-empty-text">ຍັງບໍ່ມີລາຍຊື່ຜູ້ສະໜອງ</p>
        </div>
      ) : activeTab === "suppliers" ? (
        <section className="users-grid">
          {filteredSuppliers.map((sup) => (
            <article
              key={sup.id}
              className={`branch-card ${sup.is_active ? "" : "is-inactive"}`}
            >
              <div className="branch-card-header">
                <div className="branch-title-group">
                  <div className="user-avatar-circle">
                    {sup.name.charAt(0).toUpperCase()}
                  </div>
                  <div>
                    <h3>{sup.name}</h3>
                    {sup.contact_person && (
                      <div className="branch-info-row" style={{ marginTop: "0.15rem" }}>
                        <UserCheck size={13} />
                        <span>ຜູ້ຕິດຕໍ່: {sup.contact_person}</span>
                      </div>
                    )}
                  </div>
                </div>

                <span className={`branch-status-badge ${sup.is_active ? "active" : "inactive"}`}>
                  {sup.is_active ? "ໃຊ້ງານຢູ່" : "ປິດໃຊ້ງານ"}
                </span>
              </div>

              <div className="branch-card-body">
                <div className="branch-info-row">
                  <Phone size={14} />
                  <span>{sup.phone || "ບໍ່ໄດ້ລະບຸເບີໂທ"}</span>
                </div>
                {sup.address && (
                  <div className="branch-info-row">
                    <span>ທີ່ຢູ່: {sup.address}</span>
                  </div>
                )}
                {sup.notes && <div className="customer-note-box">{sup.notes}</div>}
              </div>

              <div className="branch-card-actions">
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => openEditSupplier(sup)}
                >
                  <Edit3 size={15} /> ແກ້ໄຂ
                </button>
                <button
                  type="button"
                  className={`secondary-button ${sup.is_active ? "danger-outline" : ""}`}
                  onClick={() => toggleSupplierActive(sup)}
                >
                  <Power size={15} /> {sup.is_active ? "ປິດໃຊ້ງານ" : "ເປີດໃຊ້ງານ"}
                </button>
              </div>
            </article>
          ))}
        </section>
      ) : reportLoading ? (
        <div className="pos-loading">ກຳລັງໂຫຼດລາຍງານການຈັດຊື້...</div>
      ) : report ? (
        <div style={{ display: "grid", gap: "1rem" }}>
          <div className="branch-stats-pills">
            <span className="branch-pill">ຈຳນວນໃບສັ່ງຊື້: <strong>{report.order_count}</strong></span>
            <span className="branch-pill active">ຍອດລວມ: <strong>{formatLAK(report.total_amount)}</strong></span>
          </div>
          <div className="report-card" style={{ padding: 0, overflow: "hidden" }}>
            <div className="report-table-wrap">
              <table className="report-table">
                <thead><tr><th>ສະຖານະ</th><th style={{ textAlign: "right" }}>ຈຳນວນ PO</th><th style={{ textAlign: "right" }}>ຍອດລວມ</th></tr></thead>
                <tbody>
                  {report.by_status.length === 0 ? (
                    <tr><td colSpan={3}>ບໍ່ມີຂໍ້ມູນຕາມຕົວກອງ</td></tr>
                  ) : report.by_status.map((bucket) => (
                    <tr key={bucket.key}>
                      <td>{bucket.key === "ordered" ? "ລໍຖ້າຮັບ" : bucket.key === "received" ? "ຮັບແລ້ວ" : "ຍົກເລີກ"}</td>
                      <td style={{ textAlign: "right" }}>{bucket.order_count}</td>
                      <td style={{ textAlign: "right" }}>{formatLAK(bucket.total_amount)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
          <div className="report-card" style={{ padding: 0, overflow: "hidden" }}>
            <div className="report-table-wrap">
              <table className="report-table">
                <thead><tr><th>ຜູ້ສະໜອງ</th><th style={{ textAlign: "right" }}>ຈຳນວນ PO</th><th style={{ textAlign: "right" }}>ຍອດລວມ</th></tr></thead>
                <tbody>
                  {report.by_supplier.length === 0 ? (
                    <tr><td colSpan={3}>ບໍ່ມີຂໍ້ມູນຕາມຕົວກອງ</td></tr>
                  ) : report.by_supplier.map((bucket) => (
                    <tr key={bucket.key}>
                      <td>{bucket.label}</td>
                      <td style={{ textAlign: "right" }}>{bucket.order_count}</td>
                      <td style={{ textAlign: "right" }}>{formatLAK(bucket.total_amount)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      ) : (
        <div className="report-card" style={{ alignItems: "center", padding: "3rem 1rem" }}>
          <FileText size={40} color="#9ca3af" />
          <p className="report-empty-text">ບໍ່ພົບຂໍ້ມູນລາຍງານ</p>
        </div>
      )}

      {/* Create / Edit Supplier Modal */}
      {supplierModalOpen && (
        <div className="pos-modal-backdrop" role="dialog" aria-modal="true">
          <div className="pos-modal-card user-modal-card">
            <div className="pos-modal-header">
              <div>
                <h3>{editingSupplier ? "ແກ້ໄຂຂໍ້ມູນຜູ້ສະໜອງ" : "ເພີ່ມຜູ້ສະໜອງໃໝ່ (Supplier)"}</h3>
                <p>ບັນທຶກລາຍຊື່ຮ້ານຄ້າ, ຕະຫຼາດ ຫຼື ບໍລິສັດທີ່ສົ່ງວັດຖຸດິບໃຫ້ຮ້ານ</p>
              </div>
              <button
                type="button"
                className="icon-button"
                onClick={() => setSupplierModalOpen(false)}
                aria-label="ປິດ"
              >
                <X size={18} />
              </button>
            </div>

            {modalError && (
              <div className="menu-alert error-alert" role="alert" style={{ marginTop: "0.75rem" }}>
                <span><AlertCircle size={16} /> {modalError}</span>
              </div>
            )}

            <form className="branch-form" onSubmit={handleSaveSupplier} noValidate>
              <div className="branch-form-grid">
                <label className="branch-field">
                  <span>ຊື່ຮ້ານຄ້າ / ຜູ້ສະໜອງ *</span>
                  <input
                    type="text"
                    required
                    placeholder="ເຊັ່ນ: ຮ້ານຂາຍຊີ້ນສົດ ຕະຫຼາດເຊົ້າ"
                    value={supplierForm.name}
                    onChange={(e) => setSupplierForm({ ...supplierForm, name: e.target.value })}
                  />
                </label>

                <label className="branch-field">
                  <span>ຊື່ຜູ້ຕິດຕໍ່</span>
                  <input
                    type="text"
                    placeholder="ເຊັ່ນ: ເອື້ອຍຄຳ"
                    value={supplierForm.contact_person}
                    onChange={(e) =>
                      setSupplierForm({ ...supplierForm, contact_person: e.target.value })
                    }
                  />
                </label>

                <label className="branch-field">
                  <span>ເບີໂທລະສັບ</span>
                  <input
                    type="text"
                    placeholder="020 XXXX XXXX"
                    value={supplierForm.phone}
                    onChange={(e) => setSupplierForm({ ...supplierForm, phone: e.target.value })}
                  />
                </label>

                <label className="branch-field">
                  <span>ອີເມວ</span>
                  <input
                    type="email"
                    placeholder="supplier@example.com"
                    value={supplierForm.email}
                    onChange={(e) => setSupplierForm({ ...supplierForm, email: e.target.value })}
                  />
                </label>

                <label className="branch-field full">
                  <span>ທີ່ຢູ່</span>
                  <input
                    type="text"
                    placeholder="ບ້ານ, ເມືອງ, ແຂວງ..."
                    value={supplierForm.address}
                    onChange={(e) => setSupplierForm({ ...supplierForm, address: e.target.value })}
                  />
                </label>

                <label className="branch-field full">
                  <span>ໝາຍເຫດ (ເຊັ່ນ: ເລກບັນຊີທະນາຄານ, ເງື່ອນໄຂການສົ່ງ)</span>
                  <input
                    type="text"
                    value={supplierForm.notes}
                    onChange={(e) => setSupplierForm({ ...supplierForm, notes: e.target.value })}
                  />
                </label>
              </div>

              <div className="pos-modal-footer">
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => setSupplierModalOpen(false)}
                >
                  ຍົກເລີກ
                </button>
                <button type="submit" className="primary-button" disabled={saving}>
                  {saving ? "ກຳລັງບັນທຶກ..." : "ບັນທຶກຜູ້ສະໜອງ"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Create Purchase Order Modal */}
      {poModalOpen && (
        <div className="pos-modal-backdrop" role="dialog" aria-modal="true">
          <div className="pos-modal-card user-modal-card" style={{ maxWidth: "760px" }}>
            <div className="pos-modal-header">
              <div>
                <h3>ສ້າງໃບສັ່ງຊື້ວັດຖຸດິບ (Purchase Order)</h3>
                <p>ເລືອກຜູ້ສະໜອງ ແລະ ລາຍການວັດຖຸດິບທີ່ຕ້ອງການສັ່ງເຂົ້າສາງ</p>
              </div>
              <button
                type="button"
                className="icon-button"
                onClick={() => setPoModalOpen(false)}
                aria-label="ປິດ"
              >
                <X size={18} />
              </button>
            </div>

            {modalError && (
              <div className="menu-alert error-alert" role="alert" style={{ marginTop: "0.75rem" }}>
                <span><AlertCircle size={16} /> {modalError}</span>
              </div>
            )}

            <form className="branch-form" onSubmit={handleCreatePO} noValidate>
              <div className="branch-form-grid">
                <label className="branch-field">
                  <span>ຜູ້ສະໜອງ (Supplier) *</span>
                  <select
                    value={poSupplierId}
                    onChange={(e) => setPoSupplierId(e.target.value)}
                  >
                    <option value="">-- ເລືອກຜູ້ສະໜອງ --</option>
                    {suppliers
                      .filter((s) => s.is_active)
                      .map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.name} {s.phone ? `(${s.phone})` : ""}
                        </option>
                      ))}
                  </select>
                </label>

                <label className="branch-field">
                  <span>ໝາຍເຫດໃບສັ່ງຊື້</span>
                  <input
                    type="text"
                    placeholder="ເຊັ່ນ: ສັ່ງຊື້ປະຈຳອາທິດ"
                    value={poNotes}
                    onChange={(e) => setPoNotes(e.target.value)}
                  />
                </label>
              </div>

              {suppliers.filter((s) => s.is_active).length === 0 && (
                <div className="customer-note-box" style={{ marginTop: "0.5rem" }}>
                  ຍັງບໍ່ມີຜູ້ສະໜອງໃນລະບົບ ກະລຸນາກົດປຸ່ມ <strong>"+ ເພີ່ມຜູ້ສະໜອງ"</strong> ກ່ອນສ້າງໃບສັ່ງຊື້
                </div>
              )}

              {inventoryItems.length === 0 ? (
                <div className="customer-note-box" style={{ marginTop: "0.5rem" }}>
                  ຍັງບໍ່ມີລາຍການວັດຖຸດິບໃນສາຂານີ້ ກະລຸນາໄປເພີ່ມລາຍການໃນເມນູ <strong>ສາງ (/inventory)</strong> ກ່ອນ
                </div>
              ) : (
                <div style={{ marginTop: "0.75rem" }}>
                  <div className="branch-search-box" style={{ marginBottom: "0.75rem" }}>
                    <Search size={17} />
                    <input
                      type="text"
                      placeholder="ສະແກນ Barcode / ປ້ອນ SKU ເພື່ອເພີ່ມລາຍການ..."
                      value={poBarcode}
                      onChange={(event) => setPoBarcode(event.target.value)}
                      onKeyDown={(event) => {
                        if (event.key === "Enter") {
                          event.preventDefault();
                          void addItemByBarcode();
                        }
                      }}
                    />
                    <button type="button" className="secondary-button" onClick={() => void addItemByBarcode()}>
                      ເພີ່ມ
                    </button>
                  </div>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.5rem" }}>
                    <strong>ລາຍການວັດຖຸດິບທີ່ສັ່ງຊື້ ({poLines.length} ລາຍການ)</strong>
                    <button
                      type="button"
                      className="secondary-button"
                      style={{ padding: "0.35rem 0.65rem", fontSize: "0.82rem" }}
                      onClick={addPOLine}
                    >
                      <Plus size={14} /> ເພີ່ມແຖວລາຍການ
                    </button>
                  </div>

                  <div className="po-lines-list">
                    {poLines.map((line, idx) => {
                      const inv = inventoryItems.find((i) => i.id === line.inventory_item_id);
                      const rowTotal = (Number(line.quantity) || 0) * (Number(line.unit_cost) || 0);
                      return (
                        <div className="po-line-row" key={idx}>
                          <select
                            value={line.inventory_item_id}
                            onChange={(e) =>
                              updatePOLine(idx, { inventory_item_id: e.target.value })
                            }
                          >
                            {inventoryItems.map((item) => (
                              <option key={item.id} value={item.id}>
                                [{item.sku}] {item.name_lo} (ເຫຼືອ {formatNum(item.current_stock)} {item.unit})
                              </option>
                            ))}
                          </select>

                          <input
                            type="number"
                            min={0.001}
                            step="any"
                            placeholder={`ຈຳນວນ (${inv?.unit || ""})`}
                            value={line.quantity}
                            onChange={(e) => updatePOLine(idx, { quantity: e.target.value })}
                          />

                          <input
                            type="number"
                            min={0}
                            step="any"
                            placeholder="ລາຄາ/ໜ່ວຍ"
                            value={line.unit_cost}
                            onChange={(e) => updatePOLine(idx, { unit_cost: e.target.value })}
                          />

                          <span style={{ fontWeight: 600, fontSize: "0.85rem", textAlign: "right" }}>
                            {formatLAK(rowTotal)}
                          </span>

                          <button
                            type="button"
                            className="icon-button"
                            onClick={() => removePOLine(idx)}
                            disabled={poLines.length <= 1}
                            title="ລົບແຖວ"
                          >
                            <Trash2 size={15} />
                          </button>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              <div className="po-summary-bar">
                <label style={{ display: "inline-flex", alignItems: "center", gap: "0.5rem", cursor: "pointer" }}>
                  <input
                    type="checkbox"
                    checked={receiveImmediately}
                    onChange={(e) => setReceiveImmediately(e.target.checked)}
                  />
                  <span>ຮັບສິນຄ້າເຂົ້າສາງທັນທີ (ບວກຍອດສະຕັອກໃນ /inventory ອັດຕະໂນມັດ)</span>
                </label>

                <div style={{ fontSize: "1.05rem" }}>
                  ຍອດລວມທັງໝົດ: <strong style={{ color: "#ea580c" }}>{formatLAK(draftPOTotal)}</strong>
                </div>
              </div>

              <div className="pos-modal-footer">
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => setPoModalOpen(false)}
                >
                  ຍົກເລີກ
                </button>
                <button
                  type="submit"
                  className="primary-button"
                  disabled={saving || inventoryItems.length === 0}
                >
                  {saving ? "ກຳລັງບັນທຶກ..." : "ບັນທຶກໃບສັ່ງຊື້"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* PO Detail Modal */}
      {detailPO && (
        <div className="pos-modal-backdrop" role="dialog" aria-modal="true">
          <div className="pos-modal-card user-modal-card">
            <div className="pos-modal-header">
              <div>
                <h3>ໃບສັ່ງຊື້: {detailPO.po_number}</h3>
                <p>
                  ຜູ້ສະໜອງ: <strong>{detailPO.supplier_name}</strong> · ວັນທີສັ່ງ:{" "}
                  {formatDateTime(detailPO.ordered_at)}
                </p>
              </div>
              <button
                type="button"
                className="icon-button"
                onClick={() => setDetailPO(null)}
                aria-label="ປິດ"
              >
                <X size={18} />
              </button>
            </div>

            {modalError && (
              <div className="menu-alert error-alert" role="alert" style={{ marginTop: "0.75rem" }}>
                <span><AlertCircle size={16} /> {modalError}</span>
              </div>
            )}

            <div className="customer-history-list" style={{ marginTop: "0.85rem" }}>
              {detailPO.items.map((item) => (
                <div className="customer-history-item" key={item.id}>
                  <div>
                    <strong>
                      [{item.sku_snapshot}] {item.name_lo_snapshot}
                    </strong>
                    <div style={{ fontSize: "0.8rem", color: "#6b7280" }}>
                      {formatNum(item.quantity)} {item.unit_snapshot} × {formatLAK(item.unit_cost)}
                    </div>
                  </div>
                  <strong>{formatLAK(item.line_total)}</strong>
                </div>
              ))}
            </div>

            {detailPO.notes && (
              <div className="customer-note-box" style={{ marginTop: "0.75rem" }}>
                ໝາຍເຫດ: {detailPO.notes}
              </div>
            )}

            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                marginTop: "1rem",
                paddingTop: "0.75rem",
                borderTop: "1px solid #e5e7eb",
              }}
            >
              <div>
                ຍອດລວມ: <strong style={{ fontSize: "1.1rem", color: "#ea580c" }}>{formatLAK(detailPO.total_amount)}</strong>
              </div>

              {detailPO.status === "ordered" ? (
                <div style={{ display: "flex", gap: "0.5rem" }}>
                  <button
                    type="button"
                    className="secondary-button danger-outline"
                    disabled={saving}
                    onClick={() => handleCancelPO(detailPO)}
                  >
                    <XCircle size={15} /> ຍົກເລີກໃບສັ່ງຊື້
                  </button>
                  <button
                    type="button"
                    className="primary-button"
                    disabled={saving}
                    onClick={() => handleReceivePO(detailPO)}
                  >
                    <PackageCheck size={16} /> ຢືນຢັນຮັບສິນຄ້າເຂົ້າສາງ
                  </button>
                </div>
              ) : (
                <span className={`branch-status-badge ${detailPO.status === "received" ? "active" : "inactive"}`}>
                  {detailPO.status === "received"
                    ? `ຮັບເຂົ້າສາງແລ້ວ (${formatDateTime(detailPO.received_at)})`
                    : "ຍົກເລີກແລ້ວ"}
                </span>
              )}
            </div>
          </div>
        </div>
      )}
    </main>
  );
}