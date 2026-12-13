import { useEffect, useState } from "react";
import {
  AlertCircle,
  AlertTriangle,
  ArrowLeftRight,
  ArrowDownCircle,
  ArrowUpCircle,
  CheckCircle2,
  Download,
  Edit3,
  History,
  Package,
  Plus,
  Search,
  SlidersHorizontal,
  X,
} from "lucide-react";
import { api, downloadFile } from "./api";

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
  barcode: string | null;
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
  barcode: string;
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

type TransferRecord = {
  id: string;
  source_branch_id: string;
  destination_branch_id: string;
  status: "draft" | "in_transit" | "received" | "cancelled";
  note?: string | null;
  created_at: string;
  items: Array<{
    source_inventory_item_id: string;
    destination_inventory_item_id: string;
    sku: string;
    name_lo: string;
    unit: string;
    quantity: string | number;
  }>;
};

type TransferLineDraft = {
  source_inventory_item_id: string;
  quantity: string;
};

const EMPTY_FORM: ItemFormState = {
  sku: "",
  barcode: "",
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
  if (type === "stock_transfer_in") return { text: "ຮັບໂອນເຂົ້າ", color: "#166534", bg: "#dcfce7" };
  if (type === "stock_transfer_out") return { text: "ໂອນອອກ", color: "#0369a1", bg: "#e0f2fe" };
  if (type === "waste") return { text: "ຂອງເສຍ / ໝົດອາຍຸ", color: "#b91c1c", bg: "#fee2e2" };
  return { text: "ປັບຍອດນັບຈິງ", color: "#b45309", bg: "#fef3c7" };
}

export default function InventoryPage() {
  const [branches, setBranches] = useState<BranchOption[]>([]);
  const [selectedBranchId, setSelectedBranchId] = useState("");
  const [items, setItems] = useState<InventoryItemRecord[]>([]);
  const [transfers, setTransfers] = useState<TransferRecord[]>([]);
  const [activeView, setActiveView] = useState<"items" | "transfers">("items");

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
  const [scannerCode, setScannerCode] = useState("");
  const [transferModalOpen, setTransferModalOpen] = useState(false);
  const [transferTargetBranchId, setTransferTargetBranchId] = useState("");
  const [transferLines, setTransferLines] = useState<TransferLineDraft[]>([]);
  const [transferNote, setTransferNote] = useState("");
  const [transferSaving, setTransferSaving] = useState(false);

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
      const [list, transferList] = await Promise.all([
        api<InventoryItemRecord[]>(`/api/inventory?branch_id=${encodeURIComponent(branchId)}`),
        api<TransferRecord[]>(`/api/inventory/transfers?branch_id=${encodeURIComponent(branchId)}`),
      ]);
      setItems(list);
      setTransfers(transferList);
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
      barcode: item.barcode ?? "",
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
            barcode: form.barcode.trim() || null,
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
            barcode: form.barcode.trim() || null,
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

  async function handleBarcodeLookup() {
    const code = scannerCode.trim();
    if (!selectedBranchId || !code) return;
    setError("");
    try {
      const result = await api<{ id: string; sku: string; name_lo: string }>(
        `/api/inventory/lookup?branch_id=${encodeURIComponent(selectedBranchId)}&code=${encodeURIComponent(code)}`,
      );
      const item = items.find((entry) => entry.id === result.id);
      setScannerCode("");
      if (!item) {
        await loadInventory(selectedBranchId);
        setSearch(result.sku);
        setSuccess(`ພົບສິນຄ້າ ${result.name_lo} (${result.sku})`);
        return;
      }
      setSuccess(`ສະແກນພົບ ${item.name_lo} (${item.sku})`);
      await openAdjustModal(item, "stock_in");
    } catch (err) {
      setError(err instanceof Error ? err.message : "ຄົ້ນຫາ Barcode ບໍ່ສຳເລັດ");
    }
  }

  async function handleInventoryExport() {
    if (!selectedBranchId) return;
    setError("");
    try {
      await downloadFile(
        `/api/inventory/export?branch_id=${encodeURIComponent(selectedBranchId)}`,
        `inventory-${selectedBranchId}.csv`,
      );
      setSuccess("ສົ່ງອອກຂໍ້ມູນສາງເປັນ CSV ສຳເລັດແລ້ວ");
    } catch (err) {
      setError(err instanceof Error ? err.message : "ສົ່ງອອກຂໍ້ມູນບໍ່ສຳເລັດ");
    }
  }

  function openTransferModal() {
    const otherBranch = branches.find((branch) => branch.id !== selectedBranchId);
    setTransferTargetBranchId(otherBranch?.id ?? "");
    setTransferLines(items.length > 0 ? [{ source_inventory_item_id: items[0].id, quantity: "1" }] : []);
    setTransferNote("");
    setModalError("");
    setTransferModalOpen(true);
  }

  function addTransferLine() {
    const usedIds = new Set(transferLines.map((line) => line.source_inventory_item_id));
    const nextItem = items.find((item) => item.is_active && !usedIds.has(item.id));
    if (!nextItem) {
      setModalError("ບໍ່ມີລາຍການອື່ນໃຫ້ເພີ່ມ");
      return;
    }
    setTransferLines((previous) => [
      ...previous,
      { source_inventory_item_id: nextItem.id, quantity: "1" },
    ]);
  }

  async function handleCreateTransfer(event: React.FormEvent) {
    event.preventDefault();
    setModalError("");
    if (!transferTargetBranchId || transferLines.length === 0) {
      setModalError("ກະລຸນາເລືອກສາຂາປາຍທາງ ແລະ ລາຍການສິນຄ້າ");
      return;
    }
    if (transferLines.some((line) => !Number.isFinite(Number(line.quantity)) || Number(line.quantity) <= 0)) {
      setModalError("ກະລຸນາປ້ອນຈຳນວນໂອນທີ່ຫຼາຍກວ່າ 0");
      return;
    }
    setTransferSaving(true);
    try {
      await api<TransferRecord>("/api/inventory/transfers", {
        method: "POST",
        body: JSON.stringify({
          source_branch_id: selectedBranchId,
          destination_branch_id: transferTargetBranchId,
          note: transferNote.trim() || null,
          items: transferLines.map((line) => ({
            source_inventory_item_id: line.source_inventory_item_id,
            quantity: line.quantity,
          })),
        }),
      });
      setTransferModalOpen(false);
      setActiveView("transfers");
      setSuccess("ສ້າງລາຍການໂອນສະຕັອກສຳເລັດແລ້ວ");
      await loadInventory(selectedBranchId);
    } catch (err) {
      setModalError(err instanceof Error ? err.message : "ສ້າງລາຍການໂອນບໍ່ສຳເລັດ");
    } finally {
      setTransferSaving(false);
    }
  }

  async function transitionTransfer(transfer: TransferRecord, action: "dispatch" | "receive" | "cancel") {
    setError("");
    setSaving(true);
    try {
      await api<TransferRecord>(`/api/inventory/transfers/${transfer.id}/${action}`, { method: "POST" });
      const actionLabel = action === "dispatch" ? "ສົ່ງອອກ" : action === "receive" ? "ຮັບເຂົ້າ" : "ຍົກເລີກ";
      setSuccess(`ອັບເດດການໂອນສະຕັອກ (${actionLabel}) ສຳເລັດແລ້ວ`);
      await loadInventory(selectedBranchId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "ອັບເດດລາຍການໂອນບໍ່ສຳເລັດ");
    } finally {
      setSaving(false);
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
  const transferStatusLabel = (state: TransferRecord["status"]) =>
    state === "draft" ? "ຮ່າງ" : state === "in_transit" ? "ກຳລັງຂົນສົ່ງ" : state === "received" ? "ຮັບແລ້ວ" : "ຍົກເລີກ";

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

          <button type="button" className="secondary-button" onClick={() => void handleInventoryExport()} disabled={!selectedBranchId}>
            <Download size={16} /> ສົ່ງອອກ CSV
          </button>
          <button
            type="button"
            className="secondary-button"
            onClick={openTransferModal}
            disabled={!selectedBranchId || branches.length < 2}
          >
            <ArrowLeftRight size={16} /> ໂອນສະຕັອກ
          </button>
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
          <button
            type="button"
            className={`user-check-pill ${activeView === "items" ? "checked" : ""}`}
            onClick={() => setActiveView("items")}
          >
            <Package size={15} /> ສາງ ({items.length})
          </button>
          <button
            type="button"
            className={`user-check-pill ${activeView === "transfers" ? "checked" : ""}`}
            onClick={() => setActiveView("transfers")}
          >
            <ArrowLeftRight size={15} /> ໂອນສະຕັອກ ({transfers.length})
          </button>
          {activeView === "items" && (
            <>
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
            </>
          )}
        </div>

        {activeView === "items" && (
          <div className="user-filters-group">
            <select
              className="user-role-filter"
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value)}
            >
              <option value="all">ທຸກໝວດໝູ່ວັດຖຸດິບ</option>
              {categories.map((cat) => (
                <option key={cat} value={cat}>{cat}</option>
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
            <div className="branch-search-box">
              <Search size={17} />
              <input
                type="text"
                placeholder="ສະແກນ Barcode / ປ້ອນ SKU..."
                value={scannerCode}
                onChange={(event) => setScannerCode(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter") {
                    event.preventDefault();
                    void handleBarcodeLookup();
                  }
                }}
              />
              <button type="button" className="secondary-button" onClick={() => void handleBarcodeLookup()}>
                ຄົ້ນຫາ
              </button>
            </div>
          </div>
        )}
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
      ) : activeView === "transfers" ? (
        transfers.length === 0 ? (
          <div className="report-card" style={{ alignItems: "center", padding: "3rem 1rem" }}>
            <ArrowLeftRight size={40} color="#9ca3af" />
            <p className="report-empty-text">ຍັງບໍ່ມີລາຍການໂອນສະຕັອກໃນສາຂານີ້</p>
          </div>
        ) : (
          <div className="report-card" style={{ padding: 0, overflow: "hidden" }}>
            <div className="report-table-wrap">
              <table className="report-table">
                <thead><tr><th>ຕົ້ນທາງ</th><th>ປາຍທາງ</th><th>ລາຍການ</th><th>ວັນທີ</th><th>ສະຖານະ</th><th>ຈັດການ</th></tr></thead>
                <tbody>
                  {transfers.map((transfer) => (
                    <tr key={transfer.id}>
                      <td>{branches.find((branch) => branch.id === transfer.source_branch_id)?.name ?? "-"}</td>
                      <td>{branches.find((branch) => branch.id === transfer.destination_branch_id)?.name ?? "-"}</td>
                      <td>{transfer.items.map((line) => `${line.sku} × ${formatNum(line.quantity)} ${line.unit}`).join(", ")}</td>
                      <td>{formatDateTime(transfer.created_at)}</td>
                      <td><span className={`branch-status-badge ${transfer.status === "received" ? "active" : transfer.status === "cancelled" ? "inactive" : ""}`}>{transferStatusLabel(transfer.status)}</span></td>
                      <td>
                        <div style={{ display: "flex", gap: "0.35rem" }}>
                          {transfer.status === "draft" && <>
                            <button type="button" className="primary-button" disabled={saving} onClick={() => void transitionTransfer(transfer, "dispatch")}>ສົ່ງອອກ</button>
                            <button type="button" className="secondary-button" disabled={saving} onClick={() => void transitionTransfer(transfer, "cancel")}>ຍົກເລີກ</button>
                          </>}
                          {transfer.status === "in_transit" && <button type="button" className="primary-button" disabled={saving} onClick={() => void transitionTransfer(transfer, "receive")}>ຮັບເຂົ້າ</button>}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )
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

      {transferModalOpen && (
        <div className="pos-modal-backdrop" role="dialog" aria-modal="true">
          <div className="pos-modal-card user-modal-card">
            <div className="pos-modal-header">
              <div>
                <h3>ໂອນສະຕັອກໄປສາຂາອື່ນ</h3>
                <p>ສິນຄ້າຈະຖືກຫັກຈາກສາງຕົ້ນທາງເມື່ອກົດສົ່ງ ແລະ ເພີ່ມເມື່ອສາຂາປາຍທາງຢືນຢັນຮັບ</p>
              </div>
              <button type="button" className="icon-button" onClick={() => setTransferModalOpen(false)} aria-label="ປິດ">
                <X size={18} />
              </button>
            </div>
            {modalError && (
              <div className="menu-alert error-alert" role="alert" style={{ marginTop: "0.75rem" }}>
                <span><AlertCircle size={16} /> {modalError}</span>
              </div>
            )}
            <form className="branch-form" onSubmit={handleCreateTransfer}>
              <label className="branch-field">
                <span>ສາຂາປາຍທາງ</span>
                <select value={transferTargetBranchId} onChange={(event) => setTransferTargetBranchId(event.target.value)}>
                  {branches.filter((branch) => branch.id !== selectedBranchId).map((branch) => (
                    <option key={branch.id} value={branch.id}>{branch.name} ({branch.code})</option>
                  ))}
                </select>
              </label>
              <div style={{ marginTop: "0.75rem" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.5rem" }}>
                  <strong>ລາຍການສິນຄ້າ</strong>
                  <button type="button" className="secondary-button" onClick={addTransferLine}>
                    <Plus size={14} /> ເພີ່ມລາຍການ
                  </button>
                </div>
                {transferLines.map((line, index) => (
                  <div className="po-line-row" key={`${index}-${line.source_inventory_item_id}`}>
                    <select
                      value={line.source_inventory_item_id}
                      onChange={(event) => setTransferLines((previous) => previous.map((entry, row) =>
                        row === index ? { ...entry, source_inventory_item_id: event.target.value } : entry
                      ))}
                    >
                      {items.filter((item) => item.is_active).map((item) => (
                        <option key={item.id} value={item.id}>[{item.sku}] {item.name_lo} (ເຫຼືອ {formatNum(item.current_stock)} {item.unit})</option>
                      ))}
                    </select>
                    <input
                      type="number"
                      min="0.001"
                      step="0.001"
                      aria-label="ຈຳນວນໂອນ"
                      value={line.quantity}
                      onChange={(event) => setTransferLines((previous) => previous.map((entry, row) =>
                        row === index ? { ...entry, quantity: event.target.value } : entry
                      ))}
                    />
                    <button
                      type="button"
                      className="icon-button"
                      title="ລົບລາຍການ"
                      disabled={transferLines.length <= 1}
                      onClick={() => setTransferLines((previous) => previous.filter((_, row) => row !== index))}
                    >
                      <X size={15} />
                    </button>
                  </div>
                ))}
              </div>
              <label className="branch-field" style={{ marginTop: "0.75rem" }}>
                <span>ໝາຍເຫດ (ຖ້າມີ)</span>
                <input value={transferNote} onChange={(event) => setTransferNote(event.target.value)} maxLength={500} />
              </label>
              <div className="pos-modal-footer">
                <button type="button" className="secondary-button" onClick={() => setTransferModalOpen(false)}>ປິດ</button>
                <button type="submit" className="primary-button" disabled={transferSaving || !transferTargetBranchId || items.length === 0}>
                  {transferSaving ? "ກຳລັງບັນທຶກ..." : "ສ້າງການໂອນ"}
                </button>
              </div>
            </form>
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
                  <span>Barcode / ລະຫັດສະແກນ</span>
                  <input
                    type="text"
                    maxLength={100}
                    placeholder="ລະຫັດຈາກບາໂຄດ"
                    value={form.barcode}
                    onChange={(e) => setForm({ ...form, barcode: e.target.value })}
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