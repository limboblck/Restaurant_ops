import { useEffect, useState } from "react";
import {
  AlertCircle,
  Award,
  Calendar,
  CheckCircle2,
  Edit3,
  History,
  Mail,
  Phone,
  Plus,
  Power,
  Receipt,
  Search,
  Sparkles,
  Users,
  X,
} from "lucide-react";
import { api } from "./api";

type CustomerRecord = {
  id: string;
  restaurant_id: string;
  full_name: string;
  phone: string;
  email?: string | null;
  tier: string;
  loyalty_points: number;
  birth_date?: string | null;
  notes?: string | null;
  is_active: boolean;
  total_orders: number;
  total_spent: string | number;
  last_order_at?: string | null;
};

type OrderHistoryItem = {
  id: string;
  order_number: string;
  order_type: string;
  status: string;
  payment_status: string;
  grand_total: string | number;
  created_at: string;
};

type CustomerDetailRecord = CustomerRecord & {
  recent_orders: OrderHistoryItem[];
};

type CustomerFormState = {
  full_name: string;
  phone: string;
  email: string;
  tier: string;
  loyalty_points: number;
  birth_date: string;
  notes: string;
  is_active: boolean;
};

const EMPTY_FORM: CustomerFormState = {
  full_name: "",
  phone: "",
  email: "",
  tier: "general",
  loyalty_points: 0,
  birth_date: "",
  notes: "",
  is_active: true,
};

const TIER_LABELS: Record<string, { label: string; bg: string; color: string }> = {
  general: { label: "ທົ່ວໄປ (General)", bg: "#f3f4f6", color: "#374151" },
  silver: { label: "Silver", bg: "#e0f2fe", color: "#0369a1" },
  gold: { label: "Gold", bg: "#fef3c7", color: "#b45309" },
  vip: { label: "VIP", bg: "#fce7f3", color: "#be185d" },
};

function formatLAK(value: string | number | undefined): string {
  const num = Number(String(value ?? "0").replace(/,/g, ""));
  if (Number.isNaN(num)) return "0 ກີບ";
  return `${new Intl.NumberFormat("lo-LA", {
    minimumFractionDigits: 0,
    maximumFractionDigits: 0,
  }).format(num)} ກີບ`;
}

function formatDateTime(iso?: string | null): string {
  if (!iso) return "ຍັງບໍ່ເຄີຍສັ່ງ";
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

function orderTypeLabel(type: string): string {
  if (type === "dine_in") return "ທານຢູ່ຮ້ານ";
  if (type === "takeaway") return "ສັ່ງກັບບ້ານ";
  if (type === "delivery") return "ຈັດສົ່ງ";
  return type;
}

export default function CustomersPage() {
  const [customers, setCustomers] = useState<CustomerRecord[]>([]);
  const [search, setSearch] = useState("");
  const [tierFilter, setTierFilter] = useState("all");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [modalError, setModalError] = useState("");
  const [success, setSuccess] = useState("");

  // Form Modal
  const [modalOpen, setModalOpen] = useState(false);
  const [editingCustomer, setEditingCustomer] = useState<CustomerRecord | null>(null);
  const [form, setForm] = useState<CustomerFormState>(EMPTY_FORM);

  // History & Points Modal
  const [historyModalOpen, setHistoryModalOpen] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [selectedDetail, setSelectedDetail] = useState<CustomerDetailRecord | null>(null);
  const [pointsDelta, setPointsDelta] = useState<string>("10");
  const [pointsReason, setPointsReason] = useState("");
  const [adjustingPoints, setAdjustingPoints] = useState(false);

  async function loadCustomers() {
    setLoading(true);
    setError("");
    try {
      const list = await api<CustomerRecord[]>("/api/customers");
      setCustomers(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "ໂຫຼດຂໍ້ມູນລູກຄ້າບໍ່ສຳເລັດ");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadCustomers();
  }, []);

  function openCreateModal() {
    setEditingCustomer(null);
    setForm(EMPTY_FORM);
    setModalError("");
    setSuccess("");
    setModalOpen(true);
  }

  function openEditModal(c: CustomerRecord) {
    setEditingCustomer(c);
    setForm({
      full_name: c.full_name,
      phone: c.phone,
      email: c.email ?? "",
      tier: c.tier || "general",
      loyalty_points: c.loyalty_points ?? 0,
      birth_date: c.birth_date ?? "",
      notes: c.notes ?? "",
      is_active: c.is_active,
    });
    setModalError("");
    setSuccess("");
    setModalOpen(true);
  }

  async function openHistoryModal(c: CustomerRecord) {
    setHistoryModalOpen(true);
    setHistoryLoading(true);
    setModalError("");
    setPointsDelta("10");
    setPointsReason("");
    try {
      const detail = await api<CustomerDetailRecord>(`/api/customers/${c.id}`);
      setSelectedDetail(detail);
    } catch (err) {
      setModalError(err instanceof Error ? err.message : "ດຶງປະຫວັດລູກຄ້າບໍ່ສຳເລັດ");
    } finally {
      setHistoryLoading(false);
    }
  }

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setModalError("");
    setSuccess("");

    if (!form.full_name.trim()) {
      setModalError("ກະລຸນາປ້ອນຊື່ ແລະ ນາມສະກຸນລູກຄ້າ");
      return;
    }
    if (!form.phone.trim()) {
      setModalError("ກະລຸນາປ້ອນເບີໂທລະສັບລູກຄ້າ");
      return;
    }

    setSaving(true);
    try {
      const payload = {
        full_name: form.full_name.trim(),
        phone: form.phone.trim(),
        email: form.email.trim() || null,
        tier: form.tier,
        loyalty_points: Number(form.loyalty_points) || 0,
        birth_date: form.birth_date || null,
        notes: form.notes.trim() || null,
        ...(editingCustomer ? { is_active: form.is_active } : {}),
      };

      if (editingCustomer) {
        await api<CustomerRecord>(`/api/customers/${editingCustomer.id}`, {
          method: "PATCH",
          body: JSON.stringify(payload),
        });
        setSuccess("ອັບເດດຂໍ້ມູນລູກຄ້າສຳເລັດແລ້ວ");
      } else {
        await api<CustomerRecord>("/api/customers", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        setSuccess("ເພີ່ມລູກຄ້າໃໝ່ສຳເລັດແລ້ວ");
      }

      setModalOpen(false);
      await loadCustomers();
    } catch (err) {
      setModalError(err instanceof Error ? err.message : "ບັນທຶກຂໍ້ມູນບໍ່ສຳເລັດ");
    } finally {
      setSaving(false);
    }
  }

  async function handleAdjustPoints(sign: 1 | -1) {
    if (!selectedDetail) return;
    const raw = Math.abs(parseInt(pointsDelta, 10) || 0);
    if (raw <= 0) {
      setModalError("ກະລຸນາປ້ອນຈຳນວນແຕ້ມທີ່ຖືກຕ້ອງ");
      return;
    }
    setModalError("");
    setAdjustingPoints(true);
    try {
      const updated = await api<CustomerRecord>(`/api/customers/${selectedDetail.id}/points`, {
        method: "POST",
        body: JSON.stringify({
          delta: sign * raw,
          reason: pointsReason.trim() || null,
        }),
      });
      setSelectedDetail({
        ...selectedDetail,
        loyalty_points: updated.loyalty_points,
      });
      setSuccess(
        sign > 0
          ? `ເພີ່ມ ${raw} ແຕ້ມໃຫ້ "${updated.full_name}" ແລ້ວ`
          : `ຫັກ ${raw} ແຕ້ມຈາກ "${updated.full_name}" ແລ້ວ`,
      );
      await loadCustomers();
    } catch (err) {
      setModalError(err instanceof Error ? err.message : "ປັບແຕ້ມສະສົມບໍ່ສຳເລັດ");
    } finally {
      setAdjustingPoints(false);
    }
  }

  async function toggleCustomerActive(c: CustomerRecord) {
    setError("");
    setSuccess("");
    try {
      await api<CustomerRecord>(`/api/customers/${c.id}`, {
        method: "PATCH",
        body: JSON.stringify({ is_active: !c.is_active }),
      });
      setSuccess(
        !c.is_active
          ? `ເປີດໃຊ້ງານສະມາຊິກ "${c.full_name}" ແລ້ວ`
          : `ປິດການໃຊ້ງານສະມາຊິກ "${c.full_name}" ແລ້ວ`,
      );
      await loadCustomers();
    } catch (err) {
      setError(err instanceof Error ? err.message : "ປ່ຽນສະຖານະບໍ່ສຳເລັດ");
    }
  }

  const filteredCustomers = customers.filter((c) => {
    if (tierFilter !== "all" && c.tier !== tierFilter) return false;
    const q = search.trim().toLowerCase();
    if (!q) return true;
    return (
      c.full_name.toLowerCase().includes(q) ||
      c.phone.toLowerCase().includes(q) ||
      (c.email ?? "").toLowerCase().includes(q)
    );
  });

  const totalPointsAll = customers.reduce((sum, c) => sum + (c.loyalty_points || 0), 0);
  const vipCount = customers.filter((c) => c.tier === "vip" || c.tier === "gold").length;

  return (
    <main className="users-page">
      <div className="pos-heading">
        <div>
          <span className="eyebrow">ລະບົບສະມາຊິກ ແລະ ແຕ້ມສະສົມ</span>
          <h2>ຈັດການລູກຄ້າ ({customers.length} ຄົນ)</h2>
        </div>

        <button type="button" className="primary-button" onClick={openCreateModal}>
          <Plus size={18} /> ເພີ່ມລູກຄ້າໃໝ່
        </button>
      </div>

      <section className="branch-toolbar">
        <div className="branch-stats-pills">
          <span className="branch-pill">ລູກຄ້າທັງໝົດ: <strong>{customers.length}</strong></span>
          <span className="branch-pill active">Gold / VIP: <strong>{vipCount}</strong></span>
          <span className="branch-pill">ແຕ້ມສະສົມລວມ: <strong>{totalPointsAll.toLocaleString()}</strong></span>
        </div>

        <div className="user-filters-group">
          <select
            className="user-role-filter"
            value={tierFilter}
            onChange={(e) => setTierFilter(e.target.value)}
          >
            <option value="all">ທຸກລະດັບສະມາຊິກ (All Tiers)</option>
            <option value="general">ທົ່ວໄປ (General)</option>
            <option value="silver">Silver</option>
            <option value="gold">Gold</option>
            <option value="vip">VIP</option>
          </select>

          <div className="branch-search-box">
            <Search size={17} />
            <input
              type="text"
              placeholder="ຄົ້ນຫາຊື່, ເບີໂທ ຫຼື ອີເມວ..."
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
        <div className="pos-loading">ກຳລັງໂຫຼດຂໍ້ມູນລູກຄ້າ...</div>
      ) : filteredCustomers.length === 0 ? (
        <div className="report-card" style={{ alignItems: "center", padding: "3rem 1rem" }}>
          <Users size={40} color="#9ca3af" />
          <p className="report-empty-text">ຍັງບໍ່ມີຂໍ້ມູນລູກຄ້າ ຫຼື ບໍ່ພົບຜົນການຄົ້ນຫາ</p>
        </div>
      ) : (
        <section className="users-grid">
          {filteredCustomers.map((customer) => {
            const tierMeta = TIER_LABELS[customer.tier] || TIER_LABELS.general;
            return (
              <article
                key={customer.id}
                className={`branch-card ${customer.is_active ? "" : "is-inactive"}`}
              >
                <div className="branch-card-header">
                  <div className="branch-title-group">
                    <div className="user-avatar-circle">
                      {customer.full_name.charAt(0).toUpperCase()}
                    </div>
                    <div>
                      <h3>{customer.full_name}</h3>
                      <div className="branch-info-row" style={{ marginTop: "0.15rem" }}>
                        <Phone size={13} />
                        <strong>{customer.phone}</strong>
                      </div>
                    </div>
                  </div>

                  <span
                    className="branch-status-badge"
                    style={{ background: tierMeta.bg, color: tierMeta.color }}
                  >
                    <Award size={12} style={{ marginRight: 4, verticalAlign: "middle" }} />
                    {tierMeta.label}
                  </span>
                </div>

                <div className="branch-card-body">
                  {customer.email && (
                    <div className="branch-info-row">
                      <Mail size={14} />
                      <span>{customer.email}</span>
                    </div>
                  )}

                  {customer.birth_date && (
                    <div className="branch-info-row">
                      <Calendar size={14} />
                      <span>ວັນເກີດ: {customer.birth_date}</span>
                    </div>
                  )}

                  <div className="customer-kpi-strip">
                    <div className="customer-kpi-box">
                      <span>ແຕ້ມສະສົມ</span>
                      <strong style={{ color: "#ea580c" }}>
                        <Sparkles size={13} style={{ verticalAlign: "middle", marginRight: 3 }} />
                        {customer.loyalty_points.toLocaleString()} ແຕ້ມ
                      </strong>
                    </div>
                    <div className="customer-kpi-box">
                      <span>ອໍເດີທັງໝົດ</span>
                      <strong>{customer.total_orders} ບິນ</strong>
                    </div>
                    <div className="customer-kpi-box">
                      <span>ຍອດໃຊ້ຈ່າຍ</span>
                      <strong>{formatLAK(customer.total_spent)}</strong>
                    </div>
                  </div>

                  {customer.notes && (
                    <div className="customer-note-box">
                      ໝາຍເຫດ: {customer.notes}
                    </div>
                  )}
                </div>

                <div className="branch-card-actions">
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={() => openHistoryModal(customer)}
                  >
                    <History size={15} /> ປະຫວັດ & ແຕ້ມ
                  </button>
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={() => openEditModal(customer)}
                  >
                    <Edit3 size={15} /> ແກ້ໄຂ
                  </button>
                  <button
                    type="button"
                    className={`secondary-button ${customer.is_active ? "danger-outline" : ""}`}
                    onClick={() => toggleCustomerActive(customer)}
                    title={customer.is_active ? "ປິດໃຊ້ງານ" : "ເປີດໃຊ້ງານ"}
                  >
                    <Power size={15} />
                  </button>
                </div>
              </article>
            );
          })}
        </section>
      )}

      {/* Create / Edit Customer Modal */}
      {modalOpen && (
        <div className="pos-modal-backdrop" role="dialog" aria-modal="true">
          <div className="pos-modal-card user-modal-card">
            <div className="pos-modal-header">
              <div>
                <h3>{editingCustomer ? "ແກ້ໄຂຂໍ້ມູນລູກຄ້າ" : "ເພີ່ມລູກຄ້າໃໝ່"}</h3>
                <p>ບັນທຶກຂໍ້ມູນສະມາຊິກ, ເບີໂທລະສັບ ແລະ ລະດັບແຕ້ມສະສົມ</p>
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

            <form className="branch-form" onSubmit={handleSubmit} noValidate>
              <div className="branch-form-grid">
                <label className="branch-field">
                  <span>ຊື່ ແລະ ນາມສະກຸນ *</span>
                  <input
                    type="text"
                    required
                    placeholder="ເຊັ່ນ: ນາງ ຄຳຫຼ້າ ພົມມະວົງ"
                    value={form.full_name}
                    onChange={(e) => setForm({ ...form, full_name: e.target.value })}
                  />
                </label>

                <label className="branch-field">
                  <span>ເບີໂທລະສັບ *</span>
                  <input
                    type="text"
                    required
                    placeholder="020 XXXX XXXX"
                    value={form.phone}
                    onChange={(e) => setForm({ ...form, phone: e.target.value })}
                  />
                </label>

                <label className="branch-field">
                  <span>ອີເມວ</span>
                  <input
                    type="email"
                    placeholder="customer@example.com"
                    value={form.email}
                    onChange={(e) => setForm({ ...form, email: e.target.value })}
                  />
                </label>

                <label className="branch-field">
                  <span>ລະດັບສະມາຊິກ (Tier)</span>
                  <select
                    value={form.tier}
                    onChange={(e) => setForm({ ...form, tier: e.target.value })}
                  >
                    <option value="general">ທົ່ວໄປ (General)</option>
                    <option value="silver">Silver</option>
                    <option value="gold">Gold</option>
                    <option value="vip">VIP</option>
                  </select>
                </label>

                <label className="branch-field">
                  <span>ແຕ້ມສະສົມເລີ່ມຕົ້ນ / ປັດຈຸບັນ</span>
                  <input
                    type="number"
                    min={0}
                    value={form.loyalty_points}
                    onChange={(e) =>
                      setForm({ ...form, loyalty_points: Math.max(0, Number(e.target.value) || 0) })
                    }
                  />
                </label>

                <label className="branch-field">
                  <span>ວັນເດືອນປີເກີດ</span>
                  <input
                    type="date"
                    value={form.birth_date}
                    onChange={(e) => setForm({ ...form, birth_date: e.target.value })}
                  />
                </label>

                <label className="branch-field full">
                  <span>ໝາຍເຫດ (ເຊັ່ນ: ອາຫານທີ່ແພ້, ໂຕະປະຈຳ, ຄວາມມັກ)</span>
                  <input
                    type="text"
                    placeholder="ລະບຸລາຍລະອຽດເພີ່ມເຕີມ..."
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
                  {saving ? "ກຳລັງບັນທຶກ..." : "ບັນທຶກຂໍ້ມູນລູກຄ້າ"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Loyalty Points & Order History Modal */}
      {historyModalOpen && (
        <div className="pos-modal-backdrop" role="dialog" aria-modal="true">
          <div className="pos-modal-card user-modal-card">
            <div className="pos-modal-header">
              <div>
                <h3>{selectedDetail?.full_name || "ປະຫວັດລູກຄ້າ"}</h3>
                <p>ເບີໂທ: {selectedDetail?.phone} · ແຕ້ມປັດຈຸບັນ: <strong>{selectedDetail?.loyalty_points.toLocaleString() ?? 0} ແຕ້ມ</strong></p>
              </div>
              <button
                type="button"
                className="icon-button"
                onClick={() => setHistoryModalOpen(false)}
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

            {historyLoading || !selectedDetail ? (
              <div className="pos-loading">ກຳລັງໂຫຼດປະຫວັດການສັ່ງຊື້...</div>
            ) : (
              <div style={{ display: "grid", gap: "1rem", marginTop: "1rem" }}>
                {/* Adjust Loyalty Points */}
                <div className="customer-points-panel">
                  <strong style={{ display: "block", marginBottom: "0.5rem" }}>
                    <Sparkles size={15} style={{ verticalAlign: "middle", marginRight: 5, color: "#ea580c" }} />
                    ຈັດການແຕ້ມສະສົມ (ບວກ / ແລກຂອງລາງວັນ)
                  </strong>
                  <div className="customer-points-controls">
                    <input
                      type="number"
                      min={1}
                      value={pointsDelta}
                      onChange={(e) => setPointsDelta(e.target.value)}
                      placeholder="ຈຳນວນແຕ້ມ"
                    />
                    <input
                      type="text"
                      value={pointsReason}
                      onChange={(e) => setPointsReason(e.target.value)}
                      placeholder="ເຫດຜົນ (ເຊັ່ນ: ແລກສ່ວນຫຼຸດ, ໂບນັດວັນເກີດ)"
                    />
                    <button
                      type="button"
                      className="primary-button"
                      disabled={adjustingPoints}
                      onClick={() => handleAdjustPoints(1)}
                    >
                      + ເພີ່ມແຕ້ມ
                    </button>
                    <button
                      type="button"
                      className="secondary-button danger-outline"
                      disabled={adjustingPoints}
                      onClick={() => handleAdjustPoints(-1)}
                    >
                      - ຫັກແຕ້ມ
                    </button>
                  </div>
                </div>

                {/* Order History List */}
                <div>
                  <strong style={{ display: "block", marginBottom: "0.5rem" }}>
                    <Receipt size={15} style={{ verticalAlign: "middle", marginRight: 5 }} />
                    ປະຫວັດການສັ່ງຊື້ຫຼ້າສຸດ ({selectedDetail.recent_orders.length} ບິນ)
                  </strong>

                  {selectedDetail.recent_orders.length === 0 ? (
                    <div className="customer-note-box">
                      ຍັງບໍ່ພົບປະຫວັດການສັ່ງຊື້ທີ່ໃຊ້ເບີໂທ {selectedDetail.phone}
                    </div>
                  ) : (
                    <div className="customer-history-list">
                      {selectedDetail.recent_orders.map((ord) => (
                        <div className="customer-history-item" key={ord.id}>
                          <div>
                            <strong>{ord.order_number}</strong>
                            <div style={{ fontSize: "0.78rem", color: "#6b7280" }}>
                              {orderTypeLabel(ord.order_type)} · {formatDateTime(ord.created_at)}
                            </div>
                          </div>
                          <div style={{ textAlign: "right" }}>
                            <strong>{formatLAK(ord.grand_total)}</strong>
                            <div style={{ fontSize: "0.75rem", color: ord.payment_status === "paid" ? "#15803d" : "#b45309" }}>
                              {ord.payment_status === "paid" ? "ຊຳລະແລ້ວ" : ord.status}
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </main>
  );
}