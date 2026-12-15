import { useEffect, useState } from "react";
import UserKitchenStationsSection from "./UserKitchenStationsSection";
import RolesModal from "./RolesModal";
import {
  AlertCircle,
  Building2,
  CheckCircle2,
  Edit3,
  Eye,
  EyeOff,
  Mail,
  Phone,
  Plus,
  Power,
  RefreshCw,
  Search,
  Shield,
  Users,
  X,
} from "lucide-react";

import { api } from "./api";

type RoleItem = {
  id: string;
  name: string;
  is_system?: boolean;
};

type BranchItem = {
  id: string;
  restaurant_id: string;
  name: string;
  code: string;
  is_active: boolean;
};

type UserRecord = {
  id: string;
  restaurant_id: string;
  full_name: string;
  email: string;
  phone?: string | null;
  is_active: boolean;
  roles?: RoleItem[];
  role_ids?: string[];
  user_roles?: { role_id: string; role?: RoleItem }[];
  branches?: BranchItem[];
  branch_ids?: string[];
  user_branches?: { branch_id: string; branch?: BranchItem }[];
};

type UserFormState = {
  full_name: string;
  email: string;
  phone: string;
  password: string;
  is_active: boolean;
  role_ids: string[];
  branch_ids: string[];
};

const EMPTY_FORM: UserFormState = {
  full_name: "",
  email: "",
  phone: "",
  password: "",
  is_active: true,
  role_ids: [],
  branch_ids: [],
};

function extractRoleIds(user: UserRecord): string[] {
  if (Array.isArray(user.role_ids)) return user.role_ids;
  if (Array.isArray(user.roles)) return user.roles.map((r) => r.id);
  if (Array.isArray(user.user_roles)) return user.user_roles.map((ur) => ur.role_id);
  return [];
}

function extractBranchIds(user: UserRecord): string[] {
  if (Array.isArray(user.branch_ids)) return user.branch_ids;
  if (Array.isArray(user.branches)) return user.branches.map((b) => b.id);
  if (Array.isArray(user.user_branches)) return user.user_branches.map((ub) => ub.branch_id);
  return [];
}

function checkPasswordRules(password: string) {
  return {
    minLength: password.length >= 8,
    hasUpper: /[A-Z]/.test(password),
    hasLower: /[a-z]/.test(password),
    hasNumber: /[0-9]/.test(password),
  };
}

function generateStrongPassword(): string {
  const upper = "ABCDEFGHJKLMNPQRSTUVWXYZ";
  const lower = "abcdefghijkmnopqrstuvwxyz";
  const digits = "23456789";
  const special = "@#$!";
  const pick = (str: string) => str[Math.floor(Math.random() * str.length)];
  const raw = [
    pick(upper),
    pick(lower),
    pick(digits),
    pick(special),
    pick(upper),
    pick(lower),
    pick(digits),
    pick(lower),
  ];
  return raw.sort(() => Math.random() - 0.5).join("");
}

function formatErrorMessage(err: unknown): string {
  if (err instanceof Error) {
    if (err.message === "Email already exists") {
      return "ອີເມວນີ້ຖືກໃຊ້ງານໃນລະບົບແລ້ວ ກະລຸນາໃຊ້ອີເມວອື່ນ";
    }
    if (typeof err.message === "string" && err.message !== "[object Object]") {
      return err.message;
    }
  }
  return "ຂໍ້ມູນບໍ່ຖືກຕ້ອງ ກະລຸນາກວດສອບຊ່ອງຂໍ້ມູນ, ສິດ (Role) ຫຼື ລະຫັດຜ່ານອີກຄັ້ງ";
}

export default function UsersPage() {
  const [users, setUsers] = useState<UserRecord[]>([]);
  const [roles, setRoles] = useState<RoleItem[]>([]);
  const [branches, setBranches] = useState<BranchItem[]>([]);

  const [search, setSearch] = useState("");
  const [roleFilter, setRoleFilter] = useState("all");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [rolesError, setRolesError] = useState("");
  const [modalError, setModalError] = useState("");
  const [success, setSuccess] = useState("");
  const [showPassword, setShowPassword] = useState(false);

  const [modalOpen, setModalOpen] = useState(false);
  const [rolesModalOpen, setRolesModalOpen] = useState(false);
  const [editingUser, setEditingUser] = useState<UserRecord | null>(null);
  const [form, setForm] = useState<UserFormState>(EMPTY_FORM);

  const storedUser = (() => {
    try {
      return JSON.parse(localStorage.getItem("pos_user") || "{}") as {
        id?: string;
        restaurant_id?: string;
      };
    } catch {
      return {};
    }
  })();

  async function loadAll() {
    setLoading(true);
    setError("");
    setRolesError("");
    try {
      const [userList, roleResult, branchList] = await Promise.all([
        api<UserRecord[]>("/api/users"),
        api<RoleItem[]>("/api/roles")
          .then((data) => ({ data, err: "" }))
          .catch((e) => ({
            data: [] as RoleItem[],
            err:
              e instanceof Error && e.message
                ? `ບໍ່ສາມາດໂຫຼດລາຍການ Role ໄດ້ (${e.message})`
                : "ບໍ່ສາມາດໂຫຼດລາຍການ Role ໄດ້ (ອາດບໍ່ມີສິດ roles.manage)",
          })),
        api<BranchItem[]>("/api/branches").catch(() => []),
      ]);
      setUsers(userList);
      setRoles(roleResult.data);
      setRolesError(roleResult.err);
      setBranches(branchList);
    } catch (err) {
      setError(formatErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadAll();
  }, []);

  function openCreateModal() {
    setEditingUser(null);
    setForm(EMPTY_FORM);
    setModalError("");
    setSuccess("");
    setShowPassword(false);
    setModalOpen(true);
  }

  function openEditModal(user: UserRecord) {
    setEditingUser(user);
    setForm({
      full_name: user.full_name ?? "",
      email: user.email ?? "",
      phone: user.phone ?? "",
      password: "",
      is_active: user.is_active,
      role_ids: extractRoleIds(user),
      branch_ids: extractBranchIds(user),
    });
    setModalError("");
    setSuccess("");
    setShowPassword(false);
    setModalOpen(true);
  }

  function toggleSelection(list: string[], id: string): string[] {
    return list.includes(id) ? list.filter((item) => item !== id) : [...list, id];
  }

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setModalError("");
    setSuccess("");

    if (!form.full_name.trim()) {
      setModalError("ກະລຸນາປ້ອນຊື່ ແລະ ນາມສະກຸນຂອງພະນັກງານ");
      return;
    }

    if (!editingUser) {
      if (!form.email.trim()) {
        setModalError("ກະລຸນາປ້ອນອີເມວສຳລັບເຂົ້າສູ່ລະບົບ");
        return;
      }

      const rules = checkPasswordRules(form.password);
      if (!rules.minLength || !rules.hasUpper || !rules.hasLower || !rules.hasNumber) {
        setModalError(
          "ລະຫັດຜ່ານຕ້ອງມີຢ່າງໜ້ອຍ 8 ຕົວອັກສອນ ແລະ ປະກອບມີຕົວພິມໃຫຍ່ (A-Z), ຕົວພິມນ້ອຍ (a-z) ແລະ ຕົວເລກ (0-9)",
        );
        return;
      }
    }

    if (form.role_ids.length === 0) {
      setModalError("ກະລຸນາເລືອກສິດການໃຊ້ງານ (Role) ຢ່າງໜ້ອຍ 1 ລາຍການ");
      return;
    }

    setSaving(true);
    try {
      const restaurantId =
        editingUser?.restaurant_id ||
        users[0]?.restaurant_id ||
        branches[0]?.restaurant_id ||
        storedUser.restaurant_id;

      if (!editingUser && !restaurantId) {
        throw new Error("ບໍ່ພົບລະຫັດຮ້ານອາຫານ (restaurant_id)");
      }

      if (editingUser) {
        await api<UserRecord>(`/api/users/${editingUser.id}`, {
          method: "PATCH",
          body: JSON.stringify({
            full_name: form.full_name.trim(),
            phone: form.phone.trim() || null,
            is_active: form.is_active,
            role_ids: form.role_ids,
            branch_ids: form.branch_ids,
          }),
        });
        setSuccess("ອັບເດດຂໍ້ມູນພະນັກງານສຳເລັດແລ້ວ");
      } else {
        await api<UserRecord>("/api/users", {
          method: "POST",
          body: JSON.stringify({
            restaurant_id: restaurantId,
            full_name: form.full_name.trim(),
            email: form.email.trim(),
            phone: form.phone.trim() || null,
            password: form.password,
            role_ids: form.role_ids,
            branch_ids: form.branch_ids,
          }),
        });
        setSuccess("ເພີ່ມພະນັກງານໃໝ່ສຳເລັດແລ້ວ");
      }

      setModalOpen(false);
      await loadAll();
    } catch (err) {
      setModalError(formatErrorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  async function toggleUserActive(user: UserRecord) {
    if (storedUser.id && user.id === storedUser.id && user.is_active) {
      setError("ບໍ່ສາມາດປິດການໃຊ້ງານບັນຊີຂອງຕົນເອງທີ່ກຳລັງໃຊ້ງານຢູ່ໄດ້");
      return;
    }

    setError("");
    setSuccess("");
    try {
      await api<UserRecord>(`/api/users/${user.id}`, {
        method: "PATCH",
        body: JSON.stringify({ is_active: !user.is_active }),
      });
      setSuccess(
        !user.is_active
          ? `ເປີດໃຊ້ງານບັນຊີ "${user.full_name}" ແລ້ວ`
          : `ປິດການໃຊ້ງານບັນຊີ "${user.full_name}" ແລ້ວ`,
      );
      await loadAll();
    } catch (err) {
      setError(formatErrorMessage(err));
    }
  }

  const effectiveRoles: RoleItem[] = (() => {
    if (roles.length > 0) return roles;
    const map = new Map<string, RoleItem>();
    for (const u of users) {
      for (const r of u.roles ?? []) {
        map.set(r.id, r);
      }
      for (const ur of u.user_roles ?? []) {
        if (ur.role) map.set(ur.role_id, ur.role);
      }
    }
    return Array.from(map.values());
  })();

  const roleMap = new Map(effectiveRoles.map((r) => [r.id, r]));
  const branchMap = new Map(branches.map((b) => [b.id, b]));

  const visibleRoles = effectiveRoles.filter(
    (r) => !/\s+[0-9a-f]{4,8}$/i.test(r.name.trim()) || form.role_ids.includes(r.id),
  );

  const filteredUsers = users.filter((u) => {
    const userRoleIds = extractRoleIds(u);
    if (roleFilter !== "all" && !userRoleIds.includes(roleFilter)) return false;

    const q = search.trim().toLowerCase();
    if (!q) return true;
    return (
      u.full_name.toLowerCase().includes(q) ||
      u.email.toLowerCase().includes(q) ||
      (u.phone ?? "").toLowerCase().includes(q)
    );
  });

  const activeCount = users.filter((u) => u.is_active).length;

  return (
    <main className="users-page">
      <div className="pos-heading">
        <div>
          <span className="eyebrow">ການບໍລິຫານບຸກຄະລາກອນ ແລະ ສິດ</span>
          <h2>ຈັດການພະນັກງານ ({users.length} ຄົນ)</h2>
        </div>

        <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
          <button
            type="button"
            className="secondary-button"
            onClick={() => setRolesModalOpen(true)}
          >
            <Shield size={17} /> ຈັດການ Roles & ສິດ
          </button>

          <button type="button" className="primary-button" onClick={openCreateModal}>
            <Plus size={18} /> ເພີ່ມພະນັກງານໃໝ່
          </button>
        </div>
      </div>

      <section className="branch-toolbar">
        <div className="branch-stats-pills">
          <span className="branch-pill">ທັງໝົດ: <strong>{users.length}</strong></span>
          <span className="branch-pill active">ໃຊ້ງານຢູ່: <strong>{activeCount}</strong></span>
          <span className="branch-pill inactive">ປິດໃຊ້ງານ: <strong>{users.length - activeCount}</strong></span>
        </div>

        <div className="user-filters-group">
          <select
            className="user-role-filter"
            value={roleFilter}
            onChange={(e) => setRoleFilter(e.target.value)}
          >
            <option value="all">ທຸກຕຳແໜ່ງ / ສິດ (All Roles)</option>
            {visibleRoles.map((r) => (
              <option key={r.id} value={r.id}>
                {r.name}
              </option>
            ))}
          </select>

          <div className="branch-search-box">
            <Search size={17} />
            <input
              type="text"
              placeholder="ຄົ້ນຫາຊື່, ອີເມວ ຫຼື ເບີໂທ..."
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

      {rolesError && (
        <div className="menu-alert error-alert" role="status">
          <span><AlertCircle size={16} /> {rolesError}</span>
        </div>
      )}

      {success && (
        <div className="menu-alert success-alert" role="status">
          <span><CheckCircle2 size={16} /> {success}</span>
        </div>
      )}

      {loading ? (
        <div className="pos-loading">ກຳລັງໂຫຼດຂໍ້ມູນພະນັກງານ...</div>
      ) : filteredUsers.length === 0 ? (
        <div className="report-card" style={{ alignItems: "center", padding: "3rem 1rem" }}>
          <Users size={40} color="#9ca3af" />
          <p className="report-empty-text">ບໍ່ພົບຂໍ້ມູນພະນັກງານ</p>
        </div>
      ) : (
        <section className="users-grid">
          {filteredUsers.map((user) => {
            const uRoleIds = extractRoleIds(user);
            const uBranchIds = extractBranchIds(user);

            const roleNames = uRoleIds.map(
              (id) =>
                roleMap.get(id)?.name ||
                user.roles?.find((r) => r.id === id)?.name ||
                user.user_roles?.find((ur) => ur.role_id === id)?.role?.name ||
                "Role",
            );

            const branchNames = uBranchIds.map(
              (id) =>
                branchMap.get(id)?.name ||
                user.branches?.find((b) => b.id === id)?.name ||
                user.user_branches?.find((ub) => ub.branch_id === id)?.branch?.name ||
                "Branch",
            );

            const isSelf = Boolean(storedUser.id && user.id === storedUser.id);

            return (
              <article
                key={user.id}
                className={`branch-card ${user.is_active ? "" : "is-inactive"}`}
              >
                <div className="branch-card-header">
                  <div className="branch-title-group">
                    <div className="user-avatar-circle">
                      {user.full_name.charAt(0).toUpperCase()}
                    </div>
                    <div>
                      <h3>{user.full_name}</h3>
                      <div className="branch-info-row" style={{ marginTop: "0.15rem" }}>
                        <Mail size={13} />
                        <span>{user.email}</span>
                      </div>
                    </div>
                  </div>

                  <span className={`branch-status-badge ${user.is_active ? "active" : "inactive"}`}>
                    {user.is_active ? "ເປີດໃຊ້ງານ" : "ປິດໃຊ້ງານ"}
                  </span>
                </div>

                <div className="branch-card-body">
                  <div className="branch-info-row">
                    <Phone size={15} />
                    <span>{user.phone || "ຍັງບໍ່ໄດ້ລະບຸເບີໂທ"}</span>
                  </div>

                  <div className="user-tags-section">
                    <span className="user-tags-label"><Shield size={13} /> ສິດ (Roles):</span>
                    <div className="user-tags-list">
                      {roleNames.length === 0 ? (
                        <span className="user-tag empty">ຍັງບໍ່ໄດ້ກຳນົດສິດ</span>
                      ) : (
                        roleNames.map((name, idx) => (
                          <span key={idx} className="user-tag role">{name}</span>
                        ))
                      )}
                    </div>
                  </div>

                  <div className="user-tags-section">
                    <span className="user-tags-label"><Building2 size={13} /> ສາຂາທີ່ຮັບຜິດຊອບ:</span>
                    <div className="user-tags-list">
                      {branchNames.length === 0 ? (
                        <span className="user-tag all-branch">ທຸກສາຂາ (Admin Scope)</span>
                      ) : (
                        branchNames.map((name, idx) => (
                          <span key={idx} className="user-tag branch">{name}</span>
                        ))
                      )}
                    </div>
                  </div>
                </div>

                <div className="branch-card-actions">
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={() => openEditModal(user)}
                  >
                    <Edit3 size={15} /> ແກ້ໄຂ
                  </button>
                  <button
                    type="button"
                    className={`secondary-button ${user.is_active ? "danger-outline" : ""}`}
                    disabled={isSelf && user.is_active}
                    title={isSelf && user.is_active ? "ບໍ່ສາມາດປິດບັນຊີຕົນເອງໄດ້" : undefined}
                    onClick={() => toggleUserActive(user)}
                  >
                    <Power size={15} /> {user.is_active ? "ປິດໃຊ້ງານ" : "ເປີດໃຊ້ງານ"}
                  </button>
                </div>
              </article>
            );
          })}
        </section>
      )}

      {/* Create / Edit User Modal */}
      {modalOpen && (
        <div className="pos-modal-backdrop" role="dialog" aria-modal="true">
          <div className="pos-modal-card user-modal-card">
            <div className="pos-modal-header">
              <div>
                <h3>{editingUser ? "ແກ້ໄຂຂໍ້ມູນພະນັກງານ" : "ເພີ່ມພະນັກງານໃໝ່"}</h3>
                <p>ກຳນົດຂໍ້ມູນສ່ວນຕົວ, ຕຳແໜ່ງສິດການໃຊ້ງານ ແລະ ສາຂາທີ່ສັງກັດ</p>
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
                    placeholder="ເຊັ່ນ: ທ້າວ ສົມຊາຍ ໃຈດີ"
                    value={form.full_name}
                    onChange={(e) => setForm({ ...form, full_name: e.target.value })}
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
                  <span>ອີເມວ (ໃຊ້ເຂົ້າສູ່ລະບົບ) *</span>
                  <input
                    type="email"
                    required
                    disabled={Boolean(editingUser)}
                    placeholder="staff@example.com"
                    value={form.email}
                    onChange={(e) => setForm({ ...form, email: e.target.value })}
                  />
                </label>

                {editingUser ? (
                  <label className="branch-field">
                    <span>ສະຖານະບັນຊີ</span>
                    <select
                      value={form.is_active ? "true" : "false"}
                      onChange={(e) => setForm({ ...form, is_active: e.target.value === "true" })}
                    >
                      <option value="true">ເປີດໃຊ້ງານ</option>
                      <option value="false">ປິດໃຊ້ງານ</option>
                    </select>
                  </label>
                ) : (
                  <div className="branch-field">
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                      <span>ລະຫັດຜ່ານ (Password) *</span>
                      <button
                        type="button"
                        onClick={() => {
                          setForm({ ...form, password: generateStrongPassword() });
                          setShowPassword(true);
                          setModalError("");
                        }}
                        style={{
                          background: "none",
                          border: "none",
                          color: "#ea580c",
                          fontSize: "0.78rem",
                          fontWeight: 600,
                          cursor: "pointer",
                          display: "inline-flex",
                          alignItems: "center",
                          gap: "0.25rem",
                        }}
                      >
                        <RefreshCw size={12} /> ສຸ່ມລະຫັດ
                      </button>
                    </div>

                    <div style={{ position: "relative", display: "flex", alignItems: "center" }}>
                      <input
                        type={showPassword ? "text" : "password"}
                        required
                        minLength={8}
                        placeholder="ເຊັ່ນ: Staff@1234"
                        value={form.password}
                        onChange={(e) => setForm({ ...form, password: e.target.value })}
                        style={{ width: "100%", paddingRight: "2.4rem" }}
                      />
                      <button
                        type="button"
                        onClick={() => setShowPassword((prev) => !prev)}
                        aria-label="ສະແດງ ຫຼື ເຊື່ອງລະຫັດຜ່ານ"
                        style={{
                          position: "absolute",
                          right: "0.6rem",
                          background: "none",
                          border: "none",
                          color: "#6b7280",
                          cursor: "pointer",
                          display: "grid",
                          placeItems: "center",
                        }}
                      >
                        {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                      </button>
                    </div>

                    {(() => {
                      const r = checkPasswordRules(form.password);
                      const badge = (ok: boolean, label: string) => (
                        <span
                          style={{
                            fontSize: "0.72rem",
                            padding: "0.1rem 0.4rem",
                            borderRadius: "5px",
                            background: ok ? "#dcfce7" : "#f3f4f6",
                            color: ok ? "#166534" : "#6b7280",
                            fontWeight: ok ? 600 : 400,
                          }}
                        >
                          {ok ? "✓" : "•"} {label}
                        </span>
                      );
                      return (
                        <div style={{ display: "flex", flexWrap: "wrap", gap: "0.3rem", marginTop: "0.2rem" }}>
                          {badge(r.minLength, "8+ ຕົວ")}
                          {badge(r.hasUpper, "ຕົວໃຫຍ່ (A-Z)")}
                          {badge(r.hasLower, "ຕົວນ້ອຍ (a-z)")}
                          {badge(r.hasNumber, "ຕົວເລກ (0-9)")}
                        </div>
                      );
                    })()}
                  </div>
                )}

                <div className="branch-field full">
                  <span>ກຳນົດສິດການໃຊ້ງານ (Roles) *</span>
                  <div className="user-checkbox-grid">
                    {visibleRoles.length === 0 ? (
                      <span className="report-empty-text">
                        {rolesError || "ບໍ່ພົບຂໍ້ມູນສິດ (Roles) ໃນລະບົບ"}
                      </span>
                    ) : (
                      visibleRoles.map((role) => {
                        const checked = form.role_ids.includes(role.id);
                        return (
                          <label
                            key={role.id}
                            className={`user-check-pill ${checked ? "checked" : ""}`}
                          >
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() =>
                                setForm({
                                  ...form,
                                  role_ids: toggleSelection(form.role_ids, role.id),
                                })
                              }
                            />
                            <span>{role.name}</span>
                          </label>
                        );
                      })
                    )}
                  </div>
                </div>

                <div className="branch-field full">
                  <span>ຜູກສາຂາທີ່ຮັບຜິດຊອບ (ບໍ່ເລືອກ = ເຂົ້າເຖິງໄດ້ທຸກສາຂາ)</span>
                  <div className="user-checkbox-grid branches-scroll">
                    {branches.map((branch) => {
                      const checked = form.branch_ids.includes(branch.id);
                      return (
                        <label
                          key={branch.id}
                          className={`user-check-pill ${checked ? "checked" : ""}`}
                        >
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() =>
                              setForm({
                                ...form,
                                branch_ids: toggleSelection(form.branch_ids, branch.id),
                              })
                            }
                          />
                          <span>{branch.name} ({branch.code})</span>
                        </label>
                      );
                    })}
                  </div>
                </div>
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
                  {saving ? "ກຳລັງບັນທຶກ..." : "ບັນທຶກຂໍ້ມູນພະນັກງານ"}
                </button>
              </div>

              {editingUser && (
                <UserKitchenStationsSection
                  userId={editingUser.id}
                  branchIds={form.branch_ids}
                />
              )}
            </form>
          </div>
        </div>
      )}

      <RolesModal
        open={rolesModalOpen}
        onClose={() => setRolesModalOpen(false)}
        onRolesUpdated={loadAll}
      />
    </main>
  );
}