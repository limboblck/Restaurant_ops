import { useEffect, useState } from "react";
import { AlertCircle, CheckCircle2, Edit3, Plus, Shield, X } from "lucide-react";
import { api } from "./api";

export type PermissionItem = {
  id: string;
  code: string;
  name: string;
  description?: string | null;
};

export type RoleDetailItem = {
  id: string;
  name: string;
  is_system?: boolean;
  permissions?: PermissionItem[];
  permission_codes?: string[];
};

type RolesModalProps = {
  open: boolean;
  onClose: () => void;
  onRolesUpdated: () => Promise<void> | void;
};

function extractPermissionCodes(role: RoleDetailItem | null): string[] {
  if (!role) return [];
  if (Array.isArray(role.permission_codes)) return role.permission_codes;
  if (Array.isArray(role.permissions)) return role.permissions.map((p) => p.code);
  return [];
}

export default function RolesModal({ open, onClose, onRolesUpdated }: RolesModalProps) {
  const [roles, setRoles] = useState<RoleDetailItem[]>([]);
  const [permissions, setPermissions] = useState<PermissionItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const [editingRoleId, setEditingRoleId] = useState<string | null>(null);
  const [roleName, setRoleName] = useState("");
  const [selectedCodes, setSelectedCodes] = useState<string[]>([]);

  async function loadRolesAndPermissions() {
    setLoading(true);
    setError("");
    try {
      const [roleList, permList] = await Promise.all([
        api<RoleDetailItem[]>("/api/roles"),
        api<PermissionItem[]>("/api/permissions"),
      ]);
      setRoles(roleList);
      setPermissions(permList);
    } catch (err) {
      setError(
        err instanceof Error && err.message
          ? `ບໍ່ສາມາດໂຫຼດຂໍ້ມູນ Roles/Permissions ໄດ້ (${err.message})`
          : "ບໍ່ສາມາດໂຫຼດຂໍ້ມູນ Roles/Permissions ໄດ້ (ກວດສອບສິດ roles.manage)",
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (open) {
      resetForm();
      void loadRolesAndPermissions();
    }
  }, [open]);

  function resetForm() {
    setEditingRoleId(null);
    setRoleName("");
    setSelectedCodes([]);
    setError("");
  }

  function startEditRole(role: RoleDetailItem) {
    setEditingRoleId(role.id);
    setRoleName(role.name);
    setSelectedCodes(extractPermissionCodes(role));
    setError("");
    setSuccess("");
  }

  function togglePermissionCode(code: string) {
    setSelectedCodes((prev) =>
      prev.includes(code) ? prev.filter((item) => item !== code) : [...prev, code],
    );
  }

  async function handleSaveRole(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    setSuccess("");

    const trimmedName = roleName.trim();
    if (!trimmedName) {
      setError("ກະລຸນາປ້ອນຊື່ຕຳແໜ່ງ / Role");
      return;
    }

    setSaving(true);
    try {
      if (editingRoleId) {
        await api<RoleDetailItem>(`/api/roles/${editingRoleId}`, {
          method: "PATCH",
          body: JSON.stringify({
            name: trimmedName,
            permission_codes: selectedCodes,
          }),
        });
        setSuccess(`ອັບເດດ Role "${trimmedName}" ສຳເລັດແລ້ວ`);
      } else {
        await api<RoleDetailItem>("/api/roles", {
          method: "POST",
          body: JSON.stringify({
            name: trimmedName,
            permission_codes: selectedCodes,
          }),
        });
        setSuccess(`ສ້າງ Role "${trimmedName}" ສຳເລັດແລ້ວ`);
      }

      resetForm();
      await loadRolesAndPermissions();
      await onRolesUpdated();
    } catch (err) {
      setError(
        err instanceof Error && err.message
          ? err.message
          : "ບັນທຶກ Role ບໍ່ສຳເລັດ ກະລຸນາກວດສອບຊື່ຊ້ຳ ຫຼື ສິດການໃຊ້ງານ",
      );
    } finally {
      setSaving(false);
    }
  }

  if (!open) return null;

  return (
    <div className="pos-modal-backdrop" role="dialog" aria-modal="true">
      <div className="pos-modal-card user-modal-card" style={{ maxWidth: "820px" }}>
        <div className="pos-modal-header">
          <div>
            <h3>ຈັດການຕຳແໜ່ງ ແລະ ສິດການໃຊ້ງານ (Roles & Permissions)</h3>
            <p>ສ້າງ ຫຼື ແກ້ໄຂ Role ແລະ ກຳນົດສິດທີ່ອະນຸຍາດໃຫ້ແຕ່ລະຕຳແໜ່ງ</p>
          </div>
          <button
            type="button"
            className="icon-button"
            onClick={onClose}
            aria-label="ປິດ"
          >
            <X size={18} />
          </button>
        </div>

        {error && (
          <div className="menu-alert error-alert" role="alert" style={{ marginTop: "0.75rem" }}>
            <span><AlertCircle size={16} /> {error}</span>
          </div>
        )}

        {success && (
          <div className="menu-alert success-alert" role="status" style={{ marginTop: "0.75rem" }}>
            <span><CheckCircle2 size={16} /> {success}</span>
          </div>
        )}

        {loading ? (
          <div className="pos-loading">ກຳລັງໂຫຼດຂໍ້ມູນ Roles ແລະ Permissions...</div>
        ) : (
          <div style={{ display: "grid", gap: "1.25rem", marginTop: "1rem" }}>
            {/* ລາຍການ Role ທີ່ມີ */}
            <div>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.5rem" }}>
                <strong>ລາຍການ Roles ({roles.length})</strong>
                {editingRoleId && (
                  <button type="button" className="secondary-button" onClick={resetForm}>
                    <Plus size={14} /> ສ້າງ Role ໃໝ່ແທນ
                  </button>
                )}
              </div>

              <div style={{ display: "grid", gap: "0.5rem", maxHeight: "200px", overflowY: "auto" }}>
                {roles.map((role) => {
                  const codes = extractPermissionCodes(role);
                  return (
                    <div
                      key={role.id}
                      className="branch-card"
                      style={{
                        padding: "0.7rem 0.9rem",
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        gap: "0.75rem",
                      }}
                    >
                      <div>
                        <div style={{ display: "flex", alignItems: "center", gap: "0.4rem" }}>
                          <Shield size={14} />
                          <strong>{role.name}</strong>
                          {role.is_system && (
                            <span className="branch-status-badge active">System Role</span>
                          )}
                        </div>
                        <div className="user-tags-list" style={{ marginTop: "0.3rem" }}>
                          {codes.length === 0 ? (
                            <span className="user-tag empty">ບໍ່ມີ permission</span>
                          ) : (
                            codes.map((code) => (
                              <span key={code} className="user-tag role">{code}</span>
                            ))
                          )}
                        </div>
                      </div>

                      <button
                        type="button"
                        className="secondary-button"
                        disabled={Boolean(role.is_system)}
                        title={role.is_system ? "System roles cannot be modified" : "ແກ້ໄຂ Role"}
                        onClick={() => startEditRole(role)}
                      >
                        <Edit3 size={14} /> ແກ້ໄຂ
                      </button>
                    </div>
                  );
                })}
              </div>
            </div>

            {/* ฟอร์มສ້າງ / ແກ້ໄຂ Role */}
            <form className="branch-form" onSubmit={handleSaveRole} noValidate>
              <label className="branch-field">
                <span>{editingRoleId ? "ແກ້ໄຂຊື່ Role *" : "ຊື່ Role ໃໝ່ *"}</span>
                <input
                  type="text"
                  placeholder="ເຊັ່ນ: Cashier, Kitchen Staff, Branch Manager"
                  value={roleName}
                  onChange={(e) => setRoleName(e.target.value)}
                />
              </label>

              <div className="branch-field" style={{ marginTop: "0.75rem" }}>
                <span>ເລືອກສິດທີ່ອະນຸຍາດ (Permissions: {selectedCodes.length} ລາຍການ)</span>
                <div className="user-checkbox-grid" style={{ maxHeight: "220px", overflowY: "auto" }}>
                  {permissions.map((perm) => {
                    const checked = selectedCodes.includes(perm.code);
                    return (
                      <label
                        key={perm.id}
                        className={`user-check-pill ${checked ? "checked" : ""}`}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => togglePermissionCode(perm.code)}
                        />
                        <span>
                          <strong>{perm.name}</strong>{" "}
                          <small style={{ opacity: 0.75 }}>({perm.code})</small>
                        </span>
                      </label>
                    );
                  })}
                </div>
              </div>

              <div className="pos-modal-footer" style={{ marginTop: "1rem" }}>
                <button type="button" className="secondary-button" onClick={onClose}>
                  ປິດ
                </button>
                <button type="submit" className="primary-button" disabled={saving}>
                  {saving
                    ? "ກຳລັງບັນທຶກ..."
                    : editingRoleId
                      ? "ບັນທຶກການແກ້ໄຂ Role"
                      : "ສ້າງ Role ໃໝ່"}
                </button>
              </div>
            </form>
          </div>
        )}
      </div>
    </div>
  );
}