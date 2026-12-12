import { useEffect, useState } from "react";
import {
  AlertCircle,
  Building2,
  CheckCircle2,
  Edit3,
  MapPin,
  Percent,
  Phone,
  Plus,
  Power,
  Search,
  X,
} from "lucide-react";
import { api } from "./api";

type Branch = {
  id: string;
  restaurant_id: string;
  name: string;
  code: string;
  address?: string | null;
  phone?: string | null;
  tax_rate?: string | number | null;
  service_charge_rate?: string | number | null;
  is_active: boolean;
  created_at?: string;
};

type BranchFormState = {
  name: string;
  code: string;
  address: string;
  phone: string;
  tax_rate: string;
  service_charge_rate: string;
  is_active: boolean;
};

const EMPTY_FORM: BranchFormState = {
  name: "",
  code: "",
  address: "",
  phone: "",
  tax_rate: "0",
  service_charge_rate: "0",
  is_active: true,
};

function formatPercent(val: string | number | null | undefined): string {
  const num = Number(val ?? 0);
  if (Number.isNaN(num)) return "0%";
  return `${num}%`;
}

export default function BranchesPage() {
  const [branches, setBranches] = useState<Branch[]>([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const [modalOpen, setModalOpen] = useState(false);
  const [editingBranch, setEditingBranch] = useState<Branch | null>(null);
  const [form, setForm] = useState<BranchFormState>(EMPTY_FORM);

  const storedUser = JSON.parse(localStorage.getItem("pos_user") || "{}");

  async function loadBranches() {
    setLoading(true);
    setError("");
    try {
      const data = await api<Branch[]>("/api/branches");
      setBranches(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "ໂຫຼດຂໍ້ມູນສາຂາບໍ່ສຳເລັດ");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadBranches();
  }, []);

  function openCreateModal() {
    setEditingBranch(null);
    setForm(EMPTY_FORM);
    setError("");
    setSuccess("");
    setModalOpen(true);
  }

  function openEditModal(branch: Branch) {
    setEditingBranch(branch);
    setForm({
      name: branch.name ?? "",
      code: branch.code ?? "",
      address: branch.address ?? "",
      phone: branch.phone ?? "",
      tax_rate: String(branch.tax_rate ?? "0"),
      service_charge_rate: String(branch.service_charge_rate ?? "0"),
      is_active: branch.is_active,
    });
    setError("");
    setSuccess("");
    setModalOpen(true);
  }

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setSaving(true);
    setError("");
    setSuccess("");

    try {
      const restaurantId =
        editingBranch?.restaurant_id ||
        branches[0]?.restaurant_id ||
        storedUser.restaurant_id;

      if (!editingBranch && !restaurantId) {
        throw new Error("ບໍ່ພົບລະຫັດຮ້ານອາຫານ (restaurant_id)");
      }

      if (editingBranch) {
        await api<Branch>(`/api/branches/${editingBranch.id}`, {
          method: "PATCH",
          body: JSON.stringify({
            name: form.name.trim(),
            code: form.code.trim(),
            address: form.address.trim() || null,
            phone: form.phone.trim() || null,
            tax_rate: Number(form.tax_rate || 0),
            service_charge_rate: Number(form.service_charge_rate || 0),
            is_active: form.is_active,
          }),
        });
        setSuccess("ອັບເດດຂໍ້ມູນສາຂາສຳເລັດແລ້ວ");
      } else {
        const created = await api<Branch>("/api/branches", {
          method: "POST",
          body: JSON.stringify({
            restaurant_id: restaurantId,
            name: form.name.trim(),
            code: form.code.trim(),
            address: form.address.trim() || null,
            phone: form.phone.trim() || null,
            is_active: form.is_active,
          }),
        });

        const taxRate = Number(form.tax_rate || 0);
        const serviceRate = Number(form.service_charge_rate || 0);
        if (taxRate > 0 || serviceRate > 0) {
          await api<Branch>(`/api/branches/${created.id}`, {
            method: "PATCH",
            body: JSON.stringify({
              tax_rate: taxRate,
              service_charge_rate: serviceRate,
            }),
          });
        }
        setSuccess("ເພີ່ມສາຂາໃໝ່ສຳເລັດແລ້ວ");
      }

      setModalOpen(false);
      await loadBranches();
    } catch (err) {
      setError(err instanceof Error ? err.message : "ບັນທຶກຂໍ້ມູນສາຂາບໍ່ສຳເລັດ");
    } finally {
      setSaving(false);
    }
  }

  async function toggleBranchActive(branch: Branch) {
    setError("");
    setSuccess("");
    try {
      await api<Branch>(`/api/branches/${branch.id}`, {
        method: "PATCH",
        body: JSON.stringify({ is_active: !branch.is_active }),
      });
      setSuccess(
        !branch.is_active
          ? `ເປີດໃຊ້ງານສາຂາ "${branch.name}" ແລ້ວ`
          : `ປິດການໃຊ້ງານສາຂາ "${branch.name}" ແລ້ວ`,
      );
      await loadBranches();
    } catch (err) {
      setError(err instanceof Error ? err.message : "ປ່ຽນສະຖານະສາຂາບໍ່ສຳເລັດ");
    }
  }

  const filteredBranches = branches.filter((b) => {
    const q = search.trim().toLowerCase();
    if (!q) return true;
    return (
      b.name.toLowerCase().includes(q) ||
      b.code.toLowerCase().includes(q) ||
      (b.address ?? "").toLowerCase().includes(q) ||
      (b.phone ?? "").toLowerCase().includes(q)
    );
  });

  const activeCount = branches.filter((b) => b.is_active).length;

  return (
    <main className="branches-page">
      <div className="pos-heading">
        <div>
          <span className="eyebrow">ການຕັ້ງຄ່າໂຄງສ້າງຮ້ານ</span>
          <h2>ຈັດການສາຂາ ({branches.length} ສາຂາ)</h2>
        </div>

        <button type="button" className="primary-button" onClick={openCreateModal}>
          <Plus size={18} /> ເພີ່ມສາຂາໃໝ່
        </button>
      </div>

      {/* Summary & Search Bar */}
      <section className="branch-toolbar">
        <div className="branch-stats-pills">
          <span className="branch-pill">ທັງໝົດ: <strong>{branches.length}</strong></span>
          <span className="branch-pill active">ເປີດໃຊ້ງານ: <strong>{activeCount}</strong></span>
          <span className="branch-pill inactive">ປິດໃຊ້ງານ: <strong>{branches.length - activeCount}</strong></span>
        </div>

        <div className="branch-search-box">
          <Search size={17} />
          <input
            type="text"
            placeholder="ຄົ້ນຫາຊື່ສາຂາ, ລະຫັດ, ທີ່ຢູ່ ຫຼື ເບີໂທ..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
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
        <div className="pos-loading">ກຳລັງໂຫຼດຂໍ້ມູນສາຂາ...</div>
      ) : filteredBranches.length === 0 ? (
        <div className="report-card" style={{ alignItems: "center", padding: "3rem 1rem" }}>
          <Building2 size={40} color="#9ca3af" />
          <p className="report-empty-text">ບໍ່ພົບຂໍ້ມູນສາຂາ</p>
        </div>
      ) : (
        <section className="branches-grid">
          {filteredBranches.map((branch) => (
            <article
              key={branch.id}
              className={`branch-card ${branch.is_active ? "" : "is-inactive"}`}
            >
              <div className="branch-card-header">
                <div className="branch-title-group">
                  <div className="branch-icon-box">
                    <Building2 size={20} />
                  </div>
                  <div>
                    <h3>{branch.name}</h3>
                    <span className="branch-code-badge">{branch.code}</span>
                  </div>
                </div>

                <span className={`branch-status-badge ${branch.is_active ? "active" : "inactive"}`}>
                  {branch.is_active ? "ເປີດໃຊ້ງານ" : "ປິດໃຊ້ງານ"}
                </span>
              </div>

              <div className="branch-card-body">
                <div className="branch-info-row">
                  <MapPin size={15} />
                  <span>{branch.address || "ຍັງບໍ່ໄດ້ລະບຸທີ່ຢູ່"}</span>
                </div>
                <div className="branch-info-row">
                  <Phone size={15} />
                  <span>{branch.phone || "ຍັງບໍ່ໄດ້ລະບຸເບີໂທ"}</span>
                </div>
                <div className="branch-rates-box">
                  <div>
                    <span><Percent size={13} /> ພາສີ (Tax)</span>
                    <strong>{formatPercent(branch.tax_rate)}</strong>
                  </div>
                  <div>
                    <span><Percent size={13} /> ຄ່າບໍລິການ (Service)</span>
                    <strong>{formatPercent(branch.service_charge_rate)}</strong>
                  </div>
                </div>
              </div>

              <div className="branch-card-actions">
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => openEditModal(branch)}
                >
                  <Edit3 size={15} /> ແກ້ໄຂ
                </button>
                <button
                  type="button"
                  className={`secondary-button ${branch.is_active ? "danger-outline" : ""}`}
                  onClick={() => toggleBranchActive(branch)}
                >
                  <Power size={15} /> {branch.is_active ? "ປິດໃຊ້ງານ" : "ເປີດໃຊ້ງານ"}
                </button>
              </div>
            </article>
          ))}
        </section>
      )}

      {/* Create / Edit Modal */}
      {modalOpen && (
        <div className="pos-modal-backdrop" role="dialog" aria-modal="true">
          <div className="pos-modal-card branch-modal-card">
            <div className="pos-modal-header">
              <div>
                <h3>{editingBranch ? "ແກ້ໄຂຂໍ້ມູນສາຂາ" : "ເພີ່ມສາຂາໃໝ່"}</h3>
                <p>ກຳນົດຂໍ້ມູນພື້ນຖານ, ອັດຕາພາສີ ແລະ ຄ່າບໍລິການຂອງສາຂາ</p>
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

            <form className="branch-form" onSubmit={handleSubmit}>
              <div className="branch-form-grid">
                <label className="branch-field">
                  <span>ຊື່ສາຂາ *</span>
                  <input
                    type="text"
                    required
                    placeholder="ເຊັ່ນ: ສາຂາວຽງຈັນ 1"
                    value={form.name}
                    onChange={(e) => setForm({ ...form, name: e.target.value })}
                  />
                </label>

                <label className="branch-field">
                  <span>ລະຫັດສາຂາ (Code) *</span>
                  <input
                    type="text"
                    required
                    placeholder="ເຊັ່ນ: VTE-01"
                    value={form.code}
                    onChange={(e) => setForm({ ...form, code: e.target.value })}
                  />
                </label>

                <label className="branch-field">
                  <span>ເບີໂທລະສັບ</span>
                  <input
                    type="text"
                    placeholder="020 XXXX XXXX"
                    value={form.phone}
                    onChange={(e) => setForm({ ...form, phone: e.target.value })}
                  />
                </label>

                <label className="branch-field">
                  <span>ສະຖານະ</span>
                  <select
                    value={form.is_active ? "true" : "false"}
                    onChange={(e) => setForm({ ...form, is_active: e.target.value === "true" })}
                  >
                    <option value="true">ເປີດໃຊ້ງານ</option>
                    <option value="false">ປິດໃຊ້ງານ</option>
                  </select>
                </label>

                <label className="branch-field full">
                  <span>ທີ່ຢູ່ສາຂາ</span>
                  <input
                    type="text"
                    placeholder="ບ້ານ, ເມືອງ, ແຂວງ"
                    value={form.address}
                    onChange={(e) => setForm({ ...form, address: e.target.value })}
                  />
                </label>

                <label className="branch-field">
                  <span>ອັດຕາພາສີ Tax (%)</span>
                  <input
                    type="number"
                    min="0"
                    max="100"
                    step="0.01"
                    value={form.tax_rate}
                    onChange={(e) => setForm({ ...form, tax_rate: e.target.value })}
                  />
                </label>

                <label className="branch-field">
                  <span>ຄ່າບໍລິການ Service Charge (%)</span>
                  <input
                    type="number"
                    min="0"
                    max="100"
                    step="0.01"
                    value={form.service_charge_rate}
                    onChange={(e) =>
                      setForm({ ...form, service_charge_rate: e.target.value })
                    }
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
                  {saving ? "ກຳລັງບັນທຶກ..." : "ບັນທຶກຂໍ້ມູນສາຂາ"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </main>
  );
}