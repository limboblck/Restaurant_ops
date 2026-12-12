import { useEffect, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  KeyRound,
  Plus,
  Save,
  Shield,
  Store,
  UserCog,
  X,
} from "lucide-react";
import { api } from "./api";

type RestaurantSettings = {
  restaurant_id: string;
  name_lo: string;
  name_en?: string | null;
  phone?: string | null;
  email?: string | null;
  address?: string | null;
  tax_id?: string | null;
  currency_code: string;
  default_tax_rate: string | number;
  default_service_charge: string | number;
  receipt_footer_lo?: string | null;
  receipt_footer_en?: string | null;
  auto_print_receipt: boolean;
};

type PermissionOption = {
  id: string;
  code: string;
  name?: string | null;
};

type RoleDetail = {
  id: string;
  code: string;
  name: string;
  is_system: boolean;
  permission_codes: string[];
};

type CurrentUserInfo = {
  id: string;
  full_name: string;
  email: string;
  phone?: string | null;
  roles: string[];
};

const PERMISSION_LABELS_LO: Record<string, string> = {
  "pos.access": "ເຂົ້າໃຊ້ໜ້າຂາຍ / ອໍເດີ (POS)",
  "orders.create": "ສ້າງອໍເດີໃໝ່",
  "orders.void": "ຍົກເລີກລາຍການ / ບິນ (Void)",
  "payments.process": "ຮັບຊຳລະເງິນ",
  "kitchen.view": "ເບິ່ງໜ້າຈໍຄົວ (KDS)",
  "kitchen.update": "ອັບເດດສະຖານະອາຫານໃນຄົວ",
  "menu.manage": "ຈັດການເມນູ ແລະ ໝວດໝູ່",
  "tables.manage": "ຈັດການໂຕະ ແລະ ໂຊນ",
  "inventory.manage": "ຈັດການສາງວັດຖຸດິບ",
  "purchasing.manage": "ຈັດການການສັ່ງຊື້ (PO)",
  "customers.manage": "ຈັດການຂໍ້ມູນລູກຄ້າ",
  "reports.view": "ເບິ່ງລາຍງານຍອດຂາຍ",
  "users.manage": "ຈັດການພະນັກງານ",
  "branches.manage": "ຈັດການສາຂາ",
  "settings.manage": "ຕັ້ງຄ່າລະບົບ ແລະ ສິດ",
};

export default function SettingsPage() {
  const [activeTab, setActiveTab] = useState<"restaurant" | "roles" | "account">("restaurant");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  // Restaurant Settings State
  const [restForm, setRestForm] = useState({
    name_lo: "",
    name_en: "",
    phone: "",
    email: "",
    address: "",
    tax_id: "",
    currency_code: "LAK",
    default_tax_rate: "0",
    default_service_charge: "0",
    receipt_footer_lo: "",
    receipt_footer_en: "",
    auto_print_receipt: false,
  });

  // Roles & Permissions State
  const [permissions, setPermissions] = useState<PermissionOption[]>([]);
  const [roles, setRoles] = useState<RoleDetail[]>([]);
  const [selectedRoleId, setSelectedRoleId] = useState("");
  const [roleNameDraft, setRoleNameDraft] = useState("");
  const [rolePermsDraft, setRolePermsDraft] = useState<string[]>([]);

  // New Role Modal
  const [newRoleModalOpen, setNewRoleModalOpen] = useState(false);
  const [newRoleCode, setNewRoleCode] = useState("");
  const [newRoleName, setNewRoleName] = useState("");
  const [newRolePerms, setNewRolePerms] = useState<string[]>([]);

  // My Account State
  const [me, setMe] = useState<CurrentUserInfo | null>(null);
  const [profileName, setProfileName] = useState("");
  const [profilePhone, setProfilePhone] = useState("");
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");

  useEffect(() => {
    let active = true;
    async function loadAll() {
      setLoading(true);
      setError("");
      try {
        const [restData, permList, roleList, meData] = await Promise.all([
          api<RestaurantSettings>("/api/settings/restaurant"),
          api<PermissionOption[]>("/api/settings/permissions"),
          api<RoleDetail[]>("/api/settings/roles"),
          api<CurrentUserInfo>("/api/auth/me"),
        ]);
        if (!active) return;

        setRestForm({
          name_lo: restData.name_lo ?? "",
          name_en: restData.name_en ?? "",
          phone: restData.phone ?? "",
          email: restData.email ?? "",
          address: restData.address ?? "",
          tax_id: restData.tax_id ?? "",
          currency_code: restData.currency_code ?? "LAK",
          default_tax_rate: String(restData.default_tax_rate ?? 0),
          default_service_charge: String(restData.default_service_charge ?? 0),
          receipt_footer_lo: restData.receipt_footer_lo ?? "",
          receipt_footer_en: restData.receipt_footer_en ?? "",
          auto_print_receipt: Boolean(restData.auto_print_receipt),
        });

        setPermissions(permList);
        setRoles(roleList);
        if (roleList.length > 0) {
          setSelectedRoleId(roleList[0].id);
          setRoleNameDraft(roleList[0].name);
          setRolePermsDraft(roleList[0].permission_codes);
        }

        setMe(meData);
        setProfileName(meData.full_name ?? "");
        setProfilePhone(meData.phone ?? "");
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : "ໂຫຼດຂໍ້ມູນການຕັ້ງຄ່າບໍ່ສຳເລັດ");
        }
      } finally {
        if (active) setLoading(false);
      }
    }
    void loadAll();
    return () => {
      active = false;
    };
  }, []);

  function selectRole(role: RoleDetail) {
    setSelectedRoleId(role.id);
    setRoleNameDraft(role.name);
    setRolePermsDraft([...role.permission_codes]);
    setError("");
    setSuccess("");
  }

  function toggleDraftPerm(code: string) {
    setRolePermsDraft((prev) =>
      prev.includes(code) ? prev.filter((c) => c !== code) : [...prev, code],
    );
  }

  async function handleSaveRestaurant(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    setSuccess("");
    if (!restForm.name_lo.trim()) {
      setError("ກະລຸນາປ້ອນຊື່ຮ້ານອາຫານ (ພາສາລາວ)");
      return;
    }

    setSaving(true);
    try {
      await api<RestaurantSettings>("/api/settings/restaurant", {
        method: "PUT",
        body: JSON.stringify({
          name_lo: restForm.name_lo.trim(),
          name_en: restForm.name_en.trim() || null,
          phone: restForm.phone.trim() || null,
          email: restForm.email.trim() || null,
          address: restForm.address.trim() || null,
          tax_id: restForm.tax_id.trim() || null,
          currency_code: restForm.currency_code.trim() || "LAK",
          default_tax_rate: Number(restForm.default_tax_rate) || 0,
          default_service_charge: Number(restForm.default_service_charge) || 0,
          receipt_footer_lo: restForm.receipt_footer_lo.trim() || null,
          receipt_footer_en: restForm.receipt_footer_en.trim() || null,
          auto_print_receipt: restForm.auto_print_receipt,
        }),
      });
      setSuccess("ບັນທຶກການຕັ້ງຄ່າຂໍ້ມູນຮ້ານອາຫານສຳເລັດແລ້ວ");
    } catch (err) {
      setError(err instanceof Error ? err.message : "ບັນທຶກຂໍ້ມູນຮ້ານບໍ່ສຳເລັດ");
    } finally {
      setSaving(false);
    }
  }

  async function handleSaveRolePermissions(event: React.FormEvent) {
    event.preventDefault();
    if (!selectedRoleId) return;
    setError("");
    setSuccess("");
    setSaving(true);
    try {
      const updated = await api<RoleDetail>(`/api/settings/roles/${selectedRoleId}`, {
        method: "PUT",
        body: JSON.stringify({
          name: roleNameDraft.trim() || "Role",
          permission_codes: rolePermsDraft,
        }),
      });
      setRoles((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
      setSuccess(`ບັນທຶກສິດການໃຊ້ງານຂອງບົດບາດ "${updated.name}" ສຳເລັດແລ້ວ`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "ບັນທຶກສິດການໃຊ້ງານບໍ່ສຳເລັດ");
    } finally {
      setSaving(false);
    }
  }

  async function handleCreateRole(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    setSuccess("");
    if (!newRoleCode.trim() || !newRoleName.trim()) {
      setError("ກະລຸນາປ້ອນລະຫັດ ແລະ ຊື່ບົດບາດ");
      return;
    }
    setSaving(true);
    try {
      const created = await api<RoleDetail>("/api/settings/roles", {
        method: "POST",
        body: JSON.stringify({
          code: newRoleCode.trim(),
          name: newRoleName.trim(),
          permission_codes: newRolePerms,
        }),
      });
      setRoles((prev) => [...prev, created]);
      selectRole(created);
      setNewRoleModalOpen(false);
      setNewRoleCode("");
      setNewRoleName("");
      setNewRolePerms([]);
      setSuccess(`ສ້າງບົດບາດໃໝ່ "${created.name}" ສຳເລັດແລ້ວ`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "ສ້າງບົດບາດບໍ່ສຳເລັດ");
    } finally {
      setSaving(false);
    }
  }

  async function handleSaveProfile(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    setSuccess("");
    if (!profileName.trim()) {
      setError("ກະລຸນາປ້ອນຊື່ຜູ້ໃຊ້");
      return;
    }
    setSaving(true);
    try {
      await api("/api/settings/profile", {
        method: "PATCH",
        body: JSON.stringify({
          full_name: profileName.trim(),
          phone: profilePhone.trim() || null,
        }),
      });
      setSuccess("ອັບເດດຂໍ້ມູນສ່ວນຕົວສຳເລັດແລ້ວ");
    } catch (err) {
      setError(err instanceof Error ? err.message : "ອັບເດດຂໍ້ມູນສ່ວນຕົວບໍ່ສຳເລັດ");
    } finally {
      setSaving(false);
    }
  }

  async function handleChangePassword(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    setSuccess("");
    if (newPassword.length < 6) {
      setError("ລະຫັດຜ່ານໃໝ່ຕ້ອງມີຢ່າງໜ້ອຍ 6 ຕົວອັກສອນ");
      return;
    }
    if (newPassword !== confirmPassword) {
      setError("ຢືນຢັນລະຫັດຜ່ານໃໝ່ບໍ່ກົງກັນ");
      return;
    }
    setSaving(true);
    try {
      await api("/api/settings/change-password", {
        method: "POST",
        body: JSON.stringify({
          current_password: currentPassword,
          new_password: newPassword,
        }),
      });
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      setSuccess("ປ່ຽນລະຫັດຜ່ານສຳເລັດແລ້ວ");
    } catch (err) {
      setError(err instanceof Error ? err.message : "ປ່ຽນລະຫັດຜ່ານບໍ່ສຳເລັດ");
    } finally {
      setSaving(false);
    }
  }

  const activeRole = roles.find((r) => r.id === selectedRoleId) || null;

  return (
    <main className="users-page">
      <div className="pos-heading">
        <div>
          <span className="eyebrow">ການຕັ້ງຄ່າລະບົບ ແລະ ຄວາມປອດໄພ</span>
          <h2>ຕັ້ງຄ່າລະບົບ (Settings)</h2>
        </div>
      </div>

      {/* Tabs */}
      <section className="branch-toolbar">
        <div className="branch-stats-pills">
          <button
            type="button"
            className={`user-check-pill ${activeTab === "restaurant" ? "checked" : ""}`}
            onClick={() => {
              setActiveTab("restaurant");
              setError("");
              setSuccess("");
            }}
          >
            <Store size={15} /> ຂໍ້ມູນຮ້ານອາຫານ & ໃບບິນ
          </button>

          <button
            type="button"
            className={`user-check-pill ${activeTab === "roles" ? "checked" : ""}`}
            onClick={() => {
              setActiveTab("roles");
              setError("");
              setSuccess("");
            }}
          >
            <Shield size={15} /> ບົດບາດ & ສິດການໃຊ້ງານ ({roles.length})
          </button>

          <button
            type="button"
            className={`user-check-pill ${activeTab === "account" ? "checked" : ""}`}
            onClick={() => {
              setActiveTab("account");
              setError("");
              setSuccess("");
            }}
          >
            <UserCog size={15} /> ບັນຊີຂອງຂ້ອຍ
          </button>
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
        <div className="pos-loading">ກຳລັງໂຫຼດການຕັ້ງຄ່າ...</div>
      ) : activeTab === "restaurant" ? (
        <form className="report-card" onSubmit={handleSaveRestaurant}>
          <h3 style={{ margin: 0 }}>ຂໍ້ມູນທົ່ວໄປຂອງຮ້ານອາຫານ</h3>
          <p style={{ margin: "0 0 0.75rem", color: "#6b7280", fontSize: "0.88rem" }}>
            ຂໍ້ມູນນີ້ຈະສະແດງຢູ່ຫົວໃບບິນຮັບເງິນ ແລະ ລາຍງານຂອງທຸກສາຂາ
          </p>

          <div className="branch-form-grid">
            <label className="branch-field">
              <span>ຊື່ຮ້ານອາຫານ (ພາສາລາວ) *</span>
              <input
                type="text"
                required
                value={restForm.name_lo}
                onChange={(e) => setRestForm({ ...restForm, name_lo: e.target.value })}
              />
            </label>

            <label className="branch-field">
              <span>ຊື່ຮ້ານອາຫານ (ພາສາອັງກິດ)</span>
              <input
                type="text"
                value={restForm.name_en}
                onChange={(e) => setRestForm({ ...restForm, name_en: e.target.value })}
              />
            </label>

            <label className="branch-field">
              <span>ເບີໂທຕິດຕໍ່ຮ້ານ</span>
              <input
                type="text"
                placeholder="020 XXXX XXXX"
                value={restForm.phone}
                onChange={(e) => setRestForm({ ...restForm, phone: e.target.value })}
              />
            </label>

            <label className="branch-field">
              <span>ອີເມວຮ້ານ</span>
              <input
                type="email"
                placeholder="info@restaurant.la"
                value={restForm.email}
                onChange={(e) => setRestForm({ ...restForm, email: e.target.value })}
              />
            </label>

            <label className="branch-field">
              <span>ເລກປະຈຳຕົວຜູ້ເສຍອາກອນ (TIN / Tax ID)</span>
              <input
                type="text"
                value={restForm.tax_id}
                onChange={(e) => setRestForm({ ...restForm, tax_id: e.target.value })}
              />
            </label>

            <label className="branch-field">
              <span>ສະກຸນເງິນຫຼັກ</span>
              <select
                value={restForm.currency_code}
                onChange={(e) => setRestForm({ ...restForm, currency_code: e.target.value })}
              >
                <option value="LAK">LAK - ກີບລາວ (₭)</option>
                <option value="THB">THB - ບາດໄທ (฿)</option>
                <option value="USD">USD - ໂດລາສະຫະລັດ ($)</option>
              </select>
            </label>

            <label className="branch-field">
              <span>ອັດຕາພາສີເລີ່ມຕົ້ນ (%)</span>
              <input
                type="number"
                min={0}
                max={100}
                step="0.01"
                value={restForm.default_tax_rate}
                onChange={(e) => setRestForm({ ...restForm, default_tax_rate: e.target.value })}
              />
            </label>

            <label className="branch-field">
              <span>ຄ່າບໍລິການເລີ່ມຕົ້ນ (%)</span>
              <input
                type="number"
                min={0}
                max={100}
                step="0.01"
                value={restForm.default_service_charge}
                onChange={(e) =>
                  setRestForm({ ...restForm, default_service_charge: e.target.value })
                }
              />
            </label>

            <label className="branch-field full">
              <span>ທີ່ຢູ່ສຳນັກງານໃຫຍ່ / ຮ້ານ</span>
              <input
                type="text"
                placeholder="ຖະໜົນ, ບ້ານ, ເມືອງ, ນະຄອນຫຼວງວຽງຈັນ"
                value={restForm.address}
                onChange={(e) => setRestForm({ ...restForm, address: e.target.value })}
              />
            </label>

            <label className="branch-field">
              <span>ຂໍ້ຄວາມທ້າຍໃບບິນ (ພາສາລາວ)</span>
              <input
                type="text"
                placeholder="ຂອບໃຈທີ່ໃຊ້ບໍລິການ!"
                value={restForm.receipt_footer_lo}
                onChange={(e) => setRestForm({ ...restForm, receipt_footer_lo: e.target.value })}
              />
            </label>

            <label className="branch-field">
              <span>ຂໍ້ຄວາມທ້າຍໃບບິນ (ພາສາອັງກິດ)</span>
              <input
                type="text"
                placeholder="Thank you for dining with us!"
                value={restForm.receipt_footer_en}
                onChange={(e) => setRestForm({ ...restForm, receipt_footer_en: e.target.value })}
              />
            </label>
          </div>

          <label style={{ display: "inline-flex", alignItems: "center", gap: "0.5rem", marginTop: "0.5rem", cursor: "pointer" }}>
            <input
              type="checkbox"
              checked={restForm.auto_print_receipt}
              onChange={(e) =>
                setRestForm({ ...restForm, auto_print_receipt: e.target.checked })
              }
            />
            <span>ເປີດໜ້າຕ່າງພິມໃບບິນອັດຕະໂນມັດຫຼັງຮັບຊຳລະເງິນສຳເລັດ</span>
          </label>

          <div style={{ display: "flex", justifyContent: "flex-end", marginTop: "0.75rem" }}>
            <button type="submit" className="primary-button" disabled={saving}>
              <Save size={16} /> {saving ? "ກຳລັງບັນທຶກ..." : "ບັນທຶກການຕັ້ງຄ່າຮ້ານ"}
            </button>
          </div>
        </form>
      ) : activeTab === "roles" ? (
        <div className="settings-roles-layout">
          {/* Left Role List */}
          <div className="report-card">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.5rem" }}>
              <strong>ບົດບາດທັງໝົດ ({roles.length})</strong>
              <button
                type="button"
                className="secondary-button"
                style={{ padding: "0.35rem 0.65rem", fontSize: "0.82rem" }}
                onClick={() => {
                  setNewRoleCode("");
                  setNewRoleName("");
                  setNewRolePerms([]);
                  setNewRoleModalOpen(true);
                }}
              >
                <Plus size={14} /> ເພີ່ມບົດບາດ
              </button>
            </div>

            <div style={{ display: "grid", gap: "0.45rem" }}>
              {roles.map((r) => (
                <button
                  key={r.id}
                  type="button"
                  className={`user-check-pill ${r.id === selectedRoleId ? "checked" : ""}`}
                  style={{ justifyContent: "space-between", padding: "0.65rem 0.8rem" }}
                  onClick={() => selectRole(r)}
                >
                  <span>
                    <strong>{r.name}</strong>
                    <small style={{ display: "block", fontSize: "0.75rem", opacity: 0.8 }}>
                      {r.code}
                    </small>
                  </span>
                  <span className="branch-pill">{r.permission_codes.length} ສິດ</span>
                </button>
              ))}
            </div>
          </div>

          {/* Right Permissions Editor */}
          {activeRole && (
            <form className="report-card" onSubmit={handleSaveRolePermissions}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.5rem" }}>
                <div>
                  <h3 style={{ margin: 0 }}>ກຳນົດສິດການໃຊ້ງານ: {activeRole.name}</h3>
                  <small style={{ color: "#6b7280" }}>ລະຫັດບົດບາດ: {activeRole.code}</small>
                </div>
                <div style={{ display: "flex", gap: "0.45rem" }}>
                  <button
                    type="button"
                    className="secondary-button"
                    style={{ padding: "0.35rem 0.65rem", fontSize: "0.8rem" }}
                    onClick={() => setRolePermsDraft(permissions.map((p) => p.code))}
                  >
                    ເລືອກທັງໝົດ
                  </button>
                  <button
                    type="button"
                    className="secondary-button"
                    style={{ padding: "0.35rem 0.65rem", fontSize: "0.8rem" }}
                    onClick={() => setRolePermsDraft([])}
                  >
                    ລ້າງທັງໝົດ
                  </button>
                </div>
              </div>

              <label className="branch-field" style={{ marginTop: "0.75rem", maxWidth: "360px" }}>
                <span>ຊື່ສະແດງຂອງບົດບາດ</span>
                <input
                  type="text"
                  value={roleNameDraft}
                  onChange={(e) => setRoleNameDraft(e.target.value)}
                />
              </label>

              <div className="settings-perm-grid" style={{ marginTop: "0.75rem" }}>
                {permissions.map((perm) => {
                  const checked = rolePermsDraft.includes(perm.code);
                  const labelLo = PERMISSION_LABELS_LO[perm.code] || perm.name || perm.code;
                  return (
                    <label
                      key={perm.id}
                      className={`user-check-pill ${checked ? "checked" : ""}`}
                      style={{ justifyContent: "flex-start" }}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleDraftPerm(perm.code)}
                      />
                      <div>
                        <div style={{ fontWeight: 600, fontSize: "0.85rem" }}>{labelLo}</div>
                        <div style={{ fontSize: "0.73rem", color: "#6b7280" }}>{perm.code}</div>
                      </div>
                    </label>
                  );
                })}
              </div>

              <div style={{ display: "flex", justifyContent: "flex-end", marginTop: "1rem" }}>
                <button type="submit" className="primary-button" disabled={saving}>
                  <Save size={16} /> {saving ? "ກຳລັງບັນທຶກ..." : "ບັນທຶກສິດການໃຊ້ງານ"}
                </button>
              </div>
            </form>
          )}
        </div>
      ) : (
        <div className="users-grid">
          {/* Update Profile Card */}
          <form className="report-card" onSubmit={handleSaveProfile}>
            <h3 style={{ margin: 0 }}>ຂໍ້ມູນບັນຊີຂອງຂ້ອຍ</h3>
            <p style={{ margin: "0 0 0.75rem", color: "#6b7280", fontSize: "0.85rem" }}>
              ອີເມວເຂົ້າສູ່ລະບົບ: <strong>{me?.email}</strong>
            </p>

            <div className="branch-form">
              <label className="branch-field">
                <span>ຊື່ ແລະ ນາມສະກຸນ *</span>
                <input
                  type="text"
                  required
                  value={profileName}
                  onChange={(e) => setProfileName(e.target.value)}
                />
              </label>

              <label className="branch-field">
                <span>ເບີໂທລະສັບ</span>
                <input
                  type="text"
                  placeholder="020 XXXX XXXX"
                  value={profilePhone}
                  onChange={(e) => setProfilePhone(e.target.value)}
                />
              </label>

              <div style={{ display: "flex", justifyContent: "flex-end", marginTop: "0.5rem" }}>
                <button type="submit" className="primary-button" disabled={saving}>
                  <Save size={16} /> ບັນທຶກຂໍ້ມູນສ່ວນຕົວ
                </button>
              </div>
            </div>
          </form>

          {/* Change Password Card */}
          <form className="report-card" onSubmit={handleChangePassword}>
            <h3 style={{ margin: 0 }}>
              <KeyRound size={18} style={{ verticalAlign: "middle", marginRight: 6 }} />
              ປ່ຽນລະຫັດຜ່ານ
            </h3>
            <p style={{ margin: "0 0 0.75rem", color: "#6b7280", fontSize: "0.85rem" }}>
              ແນະນຳໃຫ້ຕັ້ງລະຫັດຜ່ານຢ່າງໜ້ອຍ 6 ຕົວອັກສອນຂຶ້ນໄປ
            </p>

            <div className="branch-form">
              <label className="branch-field">
                <span>ລະຫັດຜ່ານປັດຈຸບັນ *</span>
                <input
                  type="password"
                  required
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                />
              </label>

              <label className="branch-field">
                <span>ລະຫັດຜ່ານໃໝ່ *</span>
                <input
                  type="password"
                  required
                  minLength={6}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                />
              </label>

              <label className="branch-field">
                <span>ຢືນຢັນລະຫັດຜ່ານໃໝ່ *</span>
                <input
                  type="password"
                  required
                  minLength={6}
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                />
              </label>

              <div style={{ display: "flex", justifyContent: "flex-end", marginTop: "0.5rem" }}>
                <button type="submit" className="primary-button" disabled={saving}>
                  <KeyRound size={16} /> ຢືນຢັນປ່ຽນລະຫັດຜ່ານ
                </button>
              </div>
            </div>
          </form>
        </div>
      )}

      {/* Create New Role Modal */}
      {newRoleModalOpen && (
        <div className="pos-modal-backdrop" role="dialog" aria-modal="true">
          <div className="pos-modal-card user-modal-card">
            <div className="pos-modal-header">
              <div>
                <h3>ເພີ່ມບົດບາດພະນັກງານໃໝ່ (New Role)</h3>
                <p>ສ້າງຕຳແໜ່ງໃໝ່ ເຊັ່ນ: ພະນັກງານເສີບ, ແຄດເຊຍ, ຫົວໜ້າຄົວ</p>
              </div>
              <button
                type="button"
                className="icon-button"
                onClick={() => setNewRoleModalOpen(false)}
                aria-label="ປິດ"
              >
                <X size={18} />
              </button>
            </div>

            <form className="branch-form" onSubmit={handleCreateRole}>
              <div className="branch-form-grid">
                <label className="branch-field">
                  <span>ລະຫັດບົດບາດ (Code ພາສາອັງກິດ) *</span>
                  <input
                    type="text"
                    required
                    placeholder="ເຊັ່ນ: waiter, cashier"
                    value={newRoleCode}
                    onChange={(e) => setNewRoleCode(e.target.value)}
                  />
                </label>

                <label className="branch-field">
                  <span>ຊື່ບົດບາດ *</span>
                  <input
                    type="text"
                    required
                    placeholder="ເຊັ່ນ: ພະນັກງານເສີບ"
                    value={newRoleName}
                    onChange={(e) => setNewRoleName(e.target.value)}
                  />
                </label>
              </div>

              <div className="pos-modal-footer">
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => setNewRoleModalOpen(false)}
                >
                  ຍົກເລີກ
                </button>
                <button type="submit" className="primary-button" disabled={saving}>
                  {saving ? "ກຳລັງສ້າງ..." : "ສ້າງບົດບາດ"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </main>
  );
}