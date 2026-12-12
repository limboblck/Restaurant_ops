import { useEffect, useState } from "react";
import {
  AlertCircle,
  AlertTriangle,
  ArrowDownCircle,
  ArrowUpCircle,
  CheckCircle2,
  Edit3,
  History,
  Package,
  Plus,
  Search,
  SlidersHorizontal,
  X,
} from "lucide-react";
import { api } from "./api";

type BranchOption = {
  id: string;
  name: string;
  code: string;
};

type InventoryItemRecord = {
  id: string;
  restaurant_id: string;
  branch_id: string;
  sku: string;
  name_lo: string;
  name_en?: string | null;
  category: string;
  unit: string;
  current_stock: string | number;
  reorder_level: string | number;
  unit_cost: string | number;
  stock_value: string | number;
  is_low_stock: boolean;
  is_out_of_stock: boolean;
  notes?: string | null;
  is_active: boolean;
};

type MovementRecord = {
  id: string;
  item_id: string;
  movement_type: string;
  quantity_delta: string | number;
  balance_before: string | number;
  balance_after: string | number;
  unit_cost?: string | number | null;
  reason?: string | null;
  created_by_name: string;
  created_at: string;
};

type ItemFormState = {
  sku: string;
  name_lo: string;
  name_en: string;
  category: string;
  unit: string;
  current_stock: string;
  reorder_level: string;
  unit_cost: string;
  notes: string;
  is_active: boolean;
};

const EMPTY_FORM: ItemFormState = {
  sku: "",
  name_lo: "",
  name_en: "",
  category: "ຊີ້ນສັດ ແລະ ອາຫານທະເລ",
  unit: "ກິໂລ",
  current_stock: "0",
  reorder_level: "5",
  unit_cost: "0",
  notes: "",
  is_active: true,
};

const CATEGORY_PRESETS = [
  "ຊີ້ນສັດ ແລະ ອາຫານທະເລ",
  "ຜັກ ແລະ ໝາກໄມ້",
  "ເຄື່ອງປຸງ ແລະ ຊອສ",
  "ເຄື່ອງດື່ມ ແລະ ກາເຟ",
  "ເຂົ້າ, ເສັ້ນ ແລະ ແປ້ງ",
  "ບັນຈຸພັນ (ກ່ອງ/ແກ້ວ/ຖົງ)",
  "ທົ່ວໄປ",
];

const UNIT_PRESETS = ["ກິໂລ", "ກຣາມ", "ລິດ", "ມິລລິລິດ", "ແກ້ວ", "ກະປ໋ອງ", "ແພັກ", "ອັນ", "ຖົງ"];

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

function formatDateTime(iso: string): string {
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

function movementLabel(type: string): { text: string; color: string; bg: string } {
  if (type === "stock_in") return { text: "ຮັບເຂົ້າສາງ", color: "#166534", bg: "#dcfce7" };
  if (type === "stock_out") return { text: "ເບີກອອກໃຊ້", color: "#0369a1", bg: "#e0f2fe" };
  if (type === "waste") return { text: "ຂອງເສຍ / ໝົດອາຍຸ", color: "#b91c1c", bg: "#fee2e2" };
  return { text: "ປັບຍອດນັບຈິງ", color: "#b45309", bg: "#fef3c7" };
}

export default function InventoryPage() {
  const [branches, setBranches] = useState<BranchOption[]>([]);
  const [selectedBranchId, setSelectedBranchId] = useState("");
  const [items, setItems] = useState<InventoryItemRecord[]>([]);

  const [search, setSearch] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("all");
  const [lowStockOnly, setLowStockOnly] = useState(false);

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [modalError, setModalError] = useState("");
  const [success, setSuccess] = useState("");

  // Create / Edit Modal
  const [modalOpen, setModalOpen] = useState(false);
  const [editingItem, setEditingItem] = useState<InventoryItemRecord | null>(null);
  const [form, setForm] = useState<ItemFormState>(EMPTY_FORM);

  // Stock Adjust & Movement History Modal
  const [adjustModalOpen, setAdjustModalOpen] = useState(false);
  const [activeItem, setActiveItem] = useState<InventoryItemRecord | null>(null);
  const [movements, setMovements] = useState<MovementRecord[]>([]);
  const [loadingMovements, setLoadingMovements] = useState(false);

  const [movementType, setMovementType] = useState<"stock_in" | "stock_out" | "waste" | "adjustment">("stock_in");
  const [adjustQty, setAdjustQty] = useState("");
  const [adjustCost, setAdjustCost] = useState("");
  const [adjustReason, setAdjustReason] = useState("");
  const [adjusting, setAdjusting] = useState(false);

  useEffect(() => {
    let active = true;
    async function initBranches() {
      try {
        const list = await api<BranchOption[]>("/api/orders/branches");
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
    void initBranches();
    return () => {
      active = false;
    };
  }, []);

  async function loadInventory(branchId: string) {
    if (!branchId) return;
    setLoading(true);
    setError("");
    try {
      const list = await api<InventoryItemRecord[]>(
        `/api/inventory?branch_id=${encodeURIComponent(branchId)}`,
      );
      setItems(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "ໂຫຼດຂໍ້ມູນສາງວັດຖຸດິບບໍ່ສຳເລັດ");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (selectedBranchId) {
      void loadInventory(selectedBranchId);
    }
  }, [selectedBranchId]);

  function openCreateModal() {
    setEditingItem(null);
    const nextCode = `ING-${String(items.length + 1).padStart(3, "0")}`;
    setForm({ ...EMPTY_FORM, sku: nextCode });
    setModalError("");
    setSuccess("");
    setModalOpen(true);
  }

  function openEditModal(item: InventoryItemRecord) {
    setEditingItem(item);
    setForm({
      sku: item.sku,
      name_lo: item.name_lo,
      name_en: item.name_en ?? "",
      category: item.category,
      unit: item.unit,
      current_stock: String(item.current_stock),
      reorder_level: String(item.reorder_level),
      unit_cost: String(item.unit_cost),
      notes: item.notes ?? "",
      is_active: item.is_active,
    });
    setModalError("");
    setSuccess("");
    setModalOpen(true);
  }

  async function openAdjustModal(
    item: InventoryItemRecord,
    defaultMode: "stock_in" | "stock_out" | "waste" | "adjustment" = "stock_in",
  ) {
    setActiveItem(item);
    setMovementType(defaultMode);
    setAdjustQty(defaultMode === "adjustment" ? String(item.current_stock) : "");
    setAdjustCost(String(item.unit_cost));
    setAdjustReason("");
    setModalError("");
    setAdjustModalOpen(true);

    setLoadingMovements(true);
    try {
      const history = await api<MovementRecord[]>(`/api/inventory/${item.id}/movements`);
      setMovements(history);
    } catch {
      setMovements([]);
    } finally {
      setLoadingMovements(false);
    }
  }

  async function handleSaveItem(event: React.FormEvent) {
    event.preventDefault();
    setModalError("");
    setSuccess("");

    if (!form.sku.trim() || !form.name_lo.trim()) {
      setModalError("ກະລຸນາປ້ອນລະຫັດ (SKU) ແລະ ຊື່ວັດຖຸດິບ");
      return;
    }

    setSaving(true);
    try {
      if (editingItem) {
        await api<InventoryItemRecord>(`/api/inventory/${editingItem.id}`, {
          method: "PATCH",
          body: JSON.stringify({
            sku: form.sku.trim(),
            name_lo: form.name_lo.trim(),
            name_en: form.name_en.trim() || null,
            category: form.category.trim() || "ທົ່ວໄປ",
            unit: form.unit.trim() || "ກິໂລ",
            reorder_level: Number(form.reorder_level) || 0,
            unit_cost: Number(form.unit_cost) || 0,
            notes: form.notes.trim() || null,
            is_active: form.is_active,
          }),
        });
        setSuccess("ອັບເດດຂໍ້ມູນວັດຖຸດິບສຳເລັດແລ້ວ");
      } else {
        await api<InventoryItemRecord>("/api/inventory", {
          method: "POST",
          body: JSON.stringify({
            branch_id: selectedBranchId,
            sku: form.sku.trim(),
            name_lo: form.name_lo.trim(),
            name_en: form.name_en.trim() || null,
            category: form.category.trim() || "ທົ່ວໄປ",
            unit: form.unit.trim() || "ກິໂລ",
            current_stock: Number(form.current_stock) || 0,
            reorder_level: Number(form.reorder_level) || 0,
            unit_cost: Number(form.unit_cost) || 0,
            notes: form.notes.trim() || null,
          }),
        });
        setSuccess("ເພີ່ມລາຍການວັດຖຸດິບໃໝ່ສຳເລັດແລ້ວ");
      }

      setModalOpen(false);
      await loadInventory(selectedBranchId);
    } catch (err) {
      setModalError(err instanceof Error ? err.message : "ບັນທຶກຂໍ້ມູນບໍ່ສຳເລັດ");
    } finally {
      setSaving(false);
    }
  }

  async function handleStockAdjustment(event: React.FormEvent) {
    event.preventDefault();
    if (!activeItem) return;
    setModalError("");

    const qtyNum = Number(adjustQty);
    if (Number.isNaN(qtyNum) || qtyNum < 0 || (movementType !== "adjustment" && qtyNum <= 0)) {
      setModalError("ກະລຸນາປ້ອນຈຳນວນທີ່ຖືກຕ້ອງ");
      return;
    }

    setAdjusting(true);
    try {
      const updated = await api<InventoryItemRecord>(`/api/inventory/${activeItem.id}/adjust`, {
        method: "POST",
        body: JSON.stringify({
          movement_type: movementType,
          quantity: qtyNum,
          unit_cost: adjustCost !== "" ? Number(adjustCost) : null,
          reason: adjustReason.trim() || null,
        }),
      });
      setActiveItem(updated);
      setAdjustQty(movementType === "adjustment" ? String(updated.current_stock) : "");
      setAdjustReason("");
      setSuccess(`ອັບເດດສະຕັອກ "${updated.name_lo}" ສຳເລັດແລ້ວ`);

      const history = await api<MovementRecord[]>(`/api/inventory/${updated.id}/movements`);
      setMovements(history);
      await loadInventory(selectedBranchId);
    } catch (err) {
      setModalError(err instanceof Error ? err.message : "ປັບສະຕັອກບໍ່ສຳເລັດ");
    } finally {
      setAdjusting(false);
    }
  }

  const categories = Array.from(new Set(items.map((i) => i.category))).sort();

  const filteredItems = items.filter((item) => {
    if (lowStockOnly && !item.is_low_stock) return false;
    if (categoryFilter !== "all" && item.category !== categoryFilter) return false;
    const q = search.trim().toLowerCase();
    if (!q) return true;
    return (
      item.name_lo.toLowerCase().includes(q) ||
      (item.name_en ?? "").toLowerCase().includes(q) ||
      item.sku.toLowerCase().includes(q) ||
      item.category.toLowerCase().includes(q)
    );
  });

  const lowStockItems = items.filter((i) => i.is_active && i.is_low_stock);
  const outOfStockCount = items.filter((i) => i.is_active && i.is_out_of_stock).length;
  const totalStockValue = items.reduce((sum, i) => sum + (Number(i.stock_value) || 0), 0);

  return (
    <main className="users-page">
      <div className="pos-heading">
        <div>
          <span className="eyebrow">ການຄວບຄຸມສະຕັອກ ແລະ ວັດຖຸດິບ</span>
          <h2>ສາງວັດຖຸດິບ ({items.length} ລາຍການ)</h2>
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

          <button
            type="button"
            className="primary-button"
            onClick={openCreateModal}
            disabled={!selectedBranchId}
          >
            <Plus size={18} /> ເພີ່ມວັດຖຸດິບໃໝ່
          </button>
        </div>
      </div>

      {/* Low Stock Alert Banner */}
      {lowStockItems.length > 0 && (
        <div className="inventory-alert-banner">
          <div style={{ display: "flex", alignItems: "center", gap: "0.6rem" }}>
            <AlertTriangle size={20} color="#b45309" />
            <div>
              <strong>ແຈ້ງເຕືອນວັດຖຸດິບໃກ້ໝົດ / ໝົດສະຕັອກ ({lowStockItems.length} ລາຍການ):</strong>{" "}
              <span>
                {lowStockItems
                  .slice(0, 5)
                  .map((i) => `${i.name_lo} (ເຫຼືອ ${formatNum(i.current_stock)} ${i.unit})`)
                  .join(", ")}
                {lowStockItems.length > 5 ? ` ແລະ ອີກ ${lowStockItems.length - 5} ລາຍການ...` : ""}
              </span>
            </div>
          </div>
          <button
            type="button"
            className="secondary-button"
            onClick={() => setLowStockOnly((prev) => !prev)}
          >
            {lowStockOnly ? "ສະແດງທັງໝົດ" : "ເບິ່ງສະເພາະລາຍການໃກ້ໝົດ"}
          </button>
        </div>
      )}

      <section className="branch-toolbar">
        <div className="branch-stats-pills">
          <span className="branch-pill">ທັງໝົດ: <strong>{items.length}</strong></span>
          <span
            className="branch-pill"
            style={{
              background: lowStockItems.length > 0 ? "#fef3c7" : "#f3f4f6",
              color: lowStockItems.length > 0 ? "#b45309" : "#374151",
              cursor: "pointer",
            }}
            onClick={() => setLowStockOnly((prev) => !prev)}
          >
            ໃກ້ໝົດ / ໝົດ: <strong>{lowStockItems.length}</strong> (ໝົດ {outOfStockCount})
          </span>
          <span className="branch-pill active">
            ມູນຄ່າສາງລວມ: <strong>{formatLAK(totalStockValue)}</strong>
          </span>
        </div>

        <div className="user-filters-group">
          <select
            className="user-role-filter"
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
          >
            <option value="all">ທຸກໝວດໝູ່ວັດຖຸດິບ</option>
            {categories.map((cat) => (
              <option key={cat} value={cat}>
                {cat}
              </option>
            ))}
          </select>

          <div className="branch-search-box">
            <Search size={17} />
            <input
              type="text"
              placeholder="ຄົ້ນຫາຊື່ວັດຖຸດິບ ຫຼື SKU..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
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
        <div className="pos-loading">ກຳລັງໂຫຼດຂໍ້ມູນສາງວັດຖຸດິບ...</div>
      ) : filteredItems.length === 0 ? (
        <div className="report-card" style={{ alignItems: "center", padding: "3rem 1rem" }}>
          <Package size={40} color="#9ca3af" />
          <p className="report-empty-text">ຍັງບໍ່ມີລາຍການວັດຖຸດິບໃນສາຂານີ້</p>
        </div>
      ) : (
        <div className="report-card" style={{ padding: 0, overflow: "hidden" }}>
          <div className="report-table-wrap">
            <table className="report-table">
              <thead>
                <tr>
                  <th>ລະຫັດ (SKU)</th>
                  <th>ຊື່ວັດຖຸດິບ</th>
                  <th>ໝວດໝູ່</th>
                  <th style={{ textAlign: "right" }}>ຄົງເຫຼືອ</th>
                  <th style={{ textAlign: "right" }}>ຈຸດສັ່ງຊື້ (Min)</th>
                  <th style={{ textAlign: "right" }}>ຕົ້ນທຶນ / ໜ່ວຍ</th>
                  <th style={{ textAlign: "right" }}>ມູນຄ່າລວມ</th>
                  <th>ສະຖານະ</th>
                  <th style={{ textAlign: "right" }}>ຈັດການສະຕັອກ</th>
                </tr>
              </thead>
              <tbody>
                {filteredItems.map((item) => (
                  <tr key={item.id} style={{ opacity: item.is_active ? 1 : 0.55 }}>
                    <td>
                      <span className="branch-code">{item.sku}</span>
                    </td>
                    <td>
                      <strong>{item.name_lo}</strong>
                      {item.name_en && (
                        <div style={{ fontSize: "0.78rem", color: "#6b7280" }}>{item.name_en}</div>
                      )}
                    </td>
                    <td>{item.category}</td>
                    <td style={{ textAlign: "right" }}>
                      <strong
                        style={{
                          color: item.is_out_of_stock
                            ? "#dc2626"
                            : item.is_low_stock
                              ? "#d97706"
                              : "#111827",
                        }}
                      >
                        {formatNum(item.current_stock)} {item.unit}
                      </strong>
                    </td>
                    <td style={{ textAlign: "right", color: "#6b7280" }}>
                      {formatNum(item.reorder_level)} {item.unit}
                    </td>
                    <td style={{ textAlign: "right" }}>{formatLAK(item.unit_cost)}</td>
                    <td style={{ textAlign: "right" }}>
                      <strong>{formatLAK(item.stock_value)}</strong>
                    </td>
                    <td>
                      {item.is_out_of_stock ? (
                        <span className="branch-status-badge inactive">ໝົດສະຕັອກ</span>
                      ) : item.is_low_stock ? (
                        <span
                          className="branch-status-badge"
                          style={{ background: "#fef3c7", color: "#b45309" }}
                        >
                          ໃກ້ໝົດ
                        </span>
                      ) : (
                        <span className="branch-status-badge active">ປົກກະຕິ</span>
                      )}
                    </td>
                    <td>
                      <div style={{ display: "flex", gap: "0.35rem", justifyContent: "flex-end" }}>
                        <button
                          type="button"
                          className="secondary-button"
                          style={{ padding: "0.35rem 0.6rem", fontSize: "0.8rem" }}
                          onClick={() => openAdjustModal(item, "stock_in")}
                          title="ຮັບເຂົ້າ / ເບີກອອກ / ປະຫວັດ"
                        >
                          <SlidersHorizontal size={14} /> ປັບສະຕັອກ
                        </button>
                        <button
                          type="button"
                          className="secondary-button"
                          style={{ padding: "0.35rem 0.55rem" }}
                          onClick={() => openEditModal(item)}
                          title="ແກ້ໄຂລາຍລະອຽດ"
                        >
                          <Edit3 size={14} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Create / Edit Inventory Item Modal */}
      {modalOpen && (
        <div className="pos-modal-backdrop" role="dialog" aria-modal="true">
          <div className="pos-modal-card user-modal-card">
            <div className="pos-modal-header">
              <div>
                <h3>{editingItem ? "ແກ້ໄຂຂໍ້ມູນວັດຖຸດິບ" : "ເພີ່ມວັດຖຸດິບໃໝ່"}</h3>
                <p>ກຳນົດລະຫັດສິນຄ້າ, ໜ່ວຍນັບ, ຈຸດແຈ້ງເຕືອນໃກ້ໝົດ ແລະ ຕົ້ນທຶນ</p>
              </div>
              <button
                type="button"
                className="icon-button"
                onClick={() => setModalOpen(false)}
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

            <form className="branch-form" onSubmit={handleSaveItem} noValidate>
              <div className="branch-form-grid">
                <label className="branch-field">
                  <span>ລະຫັດວັດຖຸດິບ (SKU) *</span>
                  <input
                    type="text"
                    required
                    placeholder="ING-001"
                    value={form.sku}
                    onChange={(e) => setForm({ ...form, sku: e.target.value })}
                  />
                </label>

                <label className="branch-field">
                  <span>ໝວດໝູ່</span>
                  <input
                    type="text"
                    list="inv-category-list"
                    value={form.category}
                    onChange={(e) => setForm({ ...form, category: e.target.value })}
                  />
                  <datalist id="inv-category-list">
                    {CATEGORY_PRESETS.map((c) => (
                      <option key={c} value={c} />
                    ))}
                  </datalist>
                </label>

                <label className="branch-field">
                  <span>ຊື່ວັດຖຸດິບ (ພາສາລາວ) *</span>
                  <input
                    type="text"
                    required
                    placeholder="ເຊັ່ນ: ຊີ້ນໝູສາມຊັ້ນ"
                    value={form.name_lo}
                    onChange={(e) => setForm({ ...form, name_lo: e.target.value })}
                  />
                </label>

                <label className="branch-field">
                  <span>ຊື່ພາສາອັງກິດ (ຖ້າມີ)</span>
                  <input
                    type="text"
                    placeholder="Pork Belly"
                    value={form.name_en}
                    onChange={(e) => setForm({ ...form, name_en: e.target.value })}
                  />
                </label>

                <label className="branch-field">
                  <span>ໜ່ວຍນັບ *</span>
                  <input
                    type="text"
                    list="inv-unit-list"
                    value={form.unit}
                    onChange={(e) => setForm({ ...form, unit: e.target.value })}
                  />
                  <datalist id="inv-unit-list">
                    {UNIT_PRESETS.map((u) => (
                      <option key={u} value={u} />
                    ))}
                  </datalist>
                </label>

                <label className="branch-field">
                  <span>ຕົ້ນທຶນຕໍ່ໜ່ວຍ (ກີບ)</span>
                  <input
                    type="number"
                    min={0}
                    step="any"
                    value={form.unit_cost}
                    onChange={(e) => setForm({ ...form, unit_cost: e.target.value })}
                  />
                </label>

                {!editingItem && (
                  <label className="branch-field">
                    <span>ຈຳນວນເລີ່ມຕົ້ນໃນສາງ</span>
                    <input
                      type="number"
                      min={0}
                      step="any"
                      value={form.current_stock}
                      onChange={(e) => setForm({ ...form, current_stock: e.target.value })}
                    />
                  </label>
                )}

                <label className="branch-field">
                  <span>ຈຸດແຈ້ງເຕືອນສິນຄ້າໃກ້ໝົດ (Reorder Level)</span>
                  <input
                    type="number"
                    min={0}
                    step="any"
                    value={form.reorder_level}
                    onChange={(e) => setForm({ ...form, reorder_level: e.target.value })}
                  />
                </label>

                {editingItem && (
                  <label className="branch-field">
                    <span>ສະຖານະການໃຊ້ງານ</span>
                    <select
                      value={form.is_active ? "true" : "false"}
                      onChange={(e) => setForm({ ...form, is_active: e.target.value === "true" })}
                    >
                      <option value="true">ເປີດໃຊ້ງານ</option>
                      <option value="false">ປິດໃຊ້ງານ</option>
                    </select>
                  </label>
                )}

                <label className="branch-field full">
                  <span>ໝາຍເຫດ / ບ່ອນຈັດເກັບ</span>
                  <input
                    type="text"
                    placeholder="ເຊັ່ນ: ຕູ້ແຊ່ແຂງຊັ້ນ 1..."
                    value={form.notes}
                    onChange={(e) => setForm({ ...form, notes: e.target.value })}
                  />
                </label>
              </div>

              <div className="pos-modal-footer">
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => setModalOpen(false)}
                >
                  ຍົກເລີກ
                </button>
                <button type="submit" className="primary-button" disabled={saving}>
                  {saving ? "ກຳລັງບັນທຶກ..." : "ບັນທຶກຂໍ້ມູນວັດຖຸດິບ"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Stock Adjustment & Movement History Modal */}
      {adjustModalOpen && activeItem && (
        <div className="pos-modal-backdrop" role="dialog" aria-modal="true">
          <div className="pos-modal-card user-modal-card">
            <div className="pos-modal-header">
              <div>
                <h3>ປັບສະຕັອກ: {activeItem.name_lo} ({activeItem.sku})</h3>
                <p>
                  ຍອດຄົງເຫຼືອປັດຈຸບັນ:{" "}
                  <strong style={{ color: "#ea580c", fontSize: "1rem" }}>
                    {formatNum(activeItem.current_stock)} {activeItem.unit}
                  </strong>
                </p>
              </div>
              <button
                type="button"
                className="icon-button"
                onClick={() => setAdjustModalOpen(false)}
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

            <form className="branch-form" onSubmit={handleStockAdjustment} style={{ marginTop: "0.75rem" }}>
              <div className="inventory-mode-tabs">
                <button
                  type="button"
                  className={`user-check-pill ${movementType === "stock_in" ? "checked" : ""}`}
                  onClick={() => {
                    setMovementType("stock_in");
                    setAdjustQty("");
                  }}
                >
                  <ArrowUpCircle size={15} /> ຮັບເຂົ້າ (+)
                </button>
                <button
                  type="button"
                  className={`user-check-pill ${movementType === "stock_out" ? "checked" : ""}`}
                  onClick={() => {
                    setMovementType("stock_out");
                    setAdjustQty("");
                  }}
                >
                  <ArrowDownCircle size={15} /> ເບີກອອກ (-)
                </button>
                <button
                  type="button"
                  className={`user-check-pill ${movementType === "waste" ? "checked" : ""}`}
                  onClick={() => {
                    setMovementType("waste");
                    setAdjustQty("");
                  }}
                >
                  <AlertTriangle size={15} /> ຂອງເສຍ (-)
                </button>
                <button
                  type="button"
                  className={`user-check-pill ${movementType === "adjustment" ? "checked" : ""}`}
                  onClick={() => {
                    setMovementType("adjustment");
                    setAdjustQty(String(activeItem.current_stock));
                  }}
                >
                  <SlidersHorizontal size={15} /> ນັບຍອດຈິງ (=)
                </button>
              </div>

              <div className="branch-form-grid" style={{ marginTop: "0.75rem" }}>
                <label className="branch-field">
                  <span>
                    {movementType === "adjustment"
                      ? `ຍອດນັບໄດ້ຈິງ (${activeItem.unit}) *`
                      : `ຈຳນວນ (${activeItem.unit}) *`}
                  </span>
                  <input
                    type="number"
                    min={0}
                    step="any"
                    required
                    placeholder="0"
                    value={adjustQty}
                    onChange={(e) => setAdjustQty(e.target.value)}
                  />
                </label>

                {movementType === "stock_in" && (
                  <label className="branch-field">
                    <span>ຕົ້ນທຶນຮັບເຂົ້າ / {activeItem.unit} (ກີບ)</span>
                    <input
                      type="number"
                      min={0}
                      step="any"
                      value={adjustCost}
                      onChange={(e) => setAdjustCost(e.target.value)}
                    />
                  </label>
                )}

                <label className={`branch-field ${movementType === "stock_in" ? "full" : ""}`}>
                  <span>ເຫດຜົນ / ໝາຍເຫດ</span>
                  <input
                    type="text"
                    placeholder={
                      movementType === "stock_in"
                        ? "ເຊັ່ນ: ຊື້ເຂົ້າສາງປະຈຳວັນ"
                        : movementType === "waste"
                          ? "ເຊັ່ນ: ໝົດອາຍຸ / ເສຍຫາຍ"
                          : "ເຊັ່ນ: ເບີກເຂົ້າຄົວ"
                    }
                    value={adjustReason}
                    onChange={(e) => setAdjustReason(e.target.value)}
                  />
                </label>
              </div>

              <div style={{ display: "flex", justifyContent: "flex-end", marginTop: "0.75rem" }}>
                <button type="submit" className="primary-button" disabled={adjusting}>
                  {adjusting ? "ກຳລັງບັນທຶກ..." : "ຢືນຢັນການປັບສະຕັອກ"}
                </button>
              </div>
            </form>

            {/* Movement History */}
            <div style={{ marginTop: "1.1rem", borderTop: "1px solid #e5e7eb", paddingTop: "0.85rem" }}>
              <strong style={{ display: "block", marginBottom: "0.5rem" }}>
                <History size={15} style={{ verticalAlign: "middle", marginRight: 5 }} />
                ປະຫວັດການເຄື່ອນໄຫວສະຕັອກຫຼ້າສຸດ
              </strong>

              {loadingMovements ? (
                <div className="report-empty-text">ກຳລັງໂຫຼດປະຫວັດ...</div>
              ) : movements.length === 0 ? (
                <div className="customer-note-box">ຍັງບໍ່ມີປະຫວັດການເຄື່ອນໄຫວ</div>
              ) : (
                <div className="customer-history-list">
                  {movements.map((mv) => {
                    const meta = movementLabel(mv.movement_type);
                    const delta = Number(mv.quantity_delta);
                    return (
                      <div className="customer-history-item" key={mv.id}>
                        <div>
                          <div style={{ display: "flex", alignItems: "center", gap: "0.45rem" }}>
                            <span
                              className="branch-status-badge"
                              style={{ background: meta.bg, color: meta.color }}
                            >
                              {meta.text}
                            </span>
                            <strong>
                              {delta > 0 ? `+${formatNum(delta)}` : formatNum(delta)} {activeItem.unit}
                            </strong>
                          </div>
                          <div style={{ fontSize: "0.78rem", color: "#6b7280", marginTop: "0.2rem" }}>
                            {mv.reason ? `${mv.reason} · ` : ""}
                            ໂດຍ {mv.created_by_name} · {formatDateTime(mv.created_at)}
                          </div>
                        </div>
                        <div style={{ textAlign: "right", fontSize: "0.82rem" }}>
                          <span style={{ color: "#6b7280" }}>{formatNum(mv.balance_before)} → </span>
                          <strong>{formatNum(mv.balance_after)} {activeItem.unit}</strong>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </main>
  );
}