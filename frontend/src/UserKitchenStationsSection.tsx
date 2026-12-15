import { useEffect, useState } from "react";
import { ChefHat } from "lucide-react";
import { api } from "./api";

type KitchenStationItem = {
  id: string;
  branch_id: string;
  name?: string;
  name_lo?: string;
  name_en?: string;
  code?: string;
  is_active?: boolean;
};

type StationUserItem = {
  user_id?: string;
  id?: string;
};

type UserKitchenStationsSectionProps = {
  userId: string;
  branchIds: string[];
  onChanged?: () => void;
};

export default function UserKitchenStationsSection({
  userId,
  branchIds,
  onChanged,
}: UserKitchenStationsSectionProps) {
  const [stations, setStations] = useState<KitchenStationItem[]>([]);
  const [assignedIds, setAssignedIds] = useState<string[]>([]);
  const [initialIds, setInitialIds] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [statusMsg, setStatusMsg] = useState("");
  const [errMsg, setErrMsg] = useState("");

  const branchKey = branchIds.join(",");

  useEffect(() => {
    let active = true;

    async function loadStationsForUser() {
      setLoading(true);
      setErrMsg("");
      setStatusMsg("");
      try {
        if (branchIds.length === 0) {
          if (!active) return;
          setStations([]);
          setAssignedIds([]);
          setInitialIds([]);
          return;
        }

        const stationLists = await Promise.all(
          branchIds.map((bId) =>
            api<KitchenStationItem[]>(
              `/api/kitchen/stations?branch_id=${encodeURIComponent(bId)}`,
            ).catch(() => [] as KitchenStationItem[]),
          ),
        );

        const uniqueMap = new Map<string, KitchenStationItem>();
        for (const list of stationLists) {
          for (const st of list) {
            uniqueMap.set(st.id, st);
          }
        }
        const mergedStations = Array.from(uniqueMap.values());

        const assignedSet = new Set<string>();
        await Promise.all(
          mergedStations.map(async (st) => {
            const members = await api<StationUserItem[]>(
              `/api/kitchen/stations/${st.id}/users?branch_id=${encodeURIComponent(st.branch_id)}`,
            ).catch(() => [] as StationUserItem[]);
            const isMember = members.some(
              (m) => (m.user_id || m.id) === userId,
            );
            if (isMember) assignedSet.add(st.id);
          }),
        );

        const currentAssigned = Array.from(assignedSet);
        if (!active) return;
        setStations(mergedStations);
        setAssignedIds(currentAssigned);
        setInitialIds(currentAssigned);
      } catch (e) {
        if (!active) return;
        setErrMsg(
          e instanceof Error && e.message
            ? e.message
            : "ບໍ່ສາມາດໂຫຼດຂໍ້ມູນສະຖານີຄົວໄດ້",
        );
      } finally {
        if (active) setLoading(false);
      }
    }

    void loadStationsForUser();
    return () => {
      active = false;
    };
  }, [userId, branchKey]);

  function toggleStation(stationId: string) {
    setStatusMsg("");
    setErrMsg("");
    setAssignedIds((prev) =>
      prev.includes(stationId)
        ? prev.filter((id) => id !== stationId)
        : [...prev, stationId],
    );
  }

  async function handleSaveStations() {
    setSaving(true);
    setErrMsg("");
    setStatusMsg("");
    try {
      const stationBranchMap = new Map(stations.map((st) => [st.id, st.branch_id]));
      const toAdd = assignedIds.filter((id) => !initialIds.includes(id));
      const toRemove = initialIds.filter((id) => !assignedIds.includes(id));

      await Promise.all([
        ...toAdd.map((stationId) => {
          const bId = stationBranchMap.get(stationId) || branchIds[0];
          return api(
            `/api/kitchen/stations/${stationId}/users/${userId}?branch_id=${encodeURIComponent(bId)}`,
            { method: "PUT" },
          );
        }),
        ...toRemove.map((stationId) => {
          const bId = stationBranchMap.get(stationId) || branchIds[0];
          return api(
            `/api/kitchen/stations/${stationId}/users/${userId}?branch_id=${encodeURIComponent(bId)}`,
            { method: "DELETE" },
          );
        }),
      ]);

      setInitialIds(assignedIds);
      setStatusMsg("ອັບເດດສະຖານີຄົວຂອງພະນັກງານສຳເລັດແລ້ວ");
      onChanged?.();
    } catch (e) {
      setErrMsg(
        e instanceof Error && e.message
          ? e.message
          : "ບັນທຶກສະຖານີຄົວບໍ່ສຳເລັດ",
      );
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="branch-field full" style={{ marginTop: "0.5rem" }}>
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          gap: "0.5rem",
        }}
      >
        <span style={{ display: "inline-flex", alignItems: "center", gap: "0.35rem" }}>
          <ChefHat size={15} /> ສະຖານີຄົວທີ່ຮັບຜິດຊອບ (Kitchen Stations)
        </span>
        {stations.length > 0 && (
          <button
            type="button"
            className="secondary-button"
            disabled={saving || loading}
            onClick={handleSaveStations}
          >
            {saving ? "ກຳລັງບັນທຶກ..." : "ບັນທຶກສະຖານີຄົວ"}
          </button>
        )}
      </div>

      {errMsg && (
        <div className="menu-alert error-alert" style={{ marginTop: "0.4rem" }}>
          <span>{errMsg}</span>
        </div>
      )}
      {statusMsg && (
        <div className="menu-alert success-alert" style={{ marginTop: "0.4rem" }}>
          <span>{statusMsg}</span>
        </div>
      )}

      {loading ? (
        <span className="report-empty-text">ກຳລັງໂຫຼດສະຖານີຄົວ...</span>
      ) : branchIds.length === 0 ? (
        <span className="report-empty-text">
          ກະລຸນາເລືອກສາຂາກ່ອນ ເພື່ອເບິ່ງສະຖານີຄົວຂອງສາຂານັ້ນ
        </span>
      ) : stations.length === 0 ? (
        <span className="report-empty-text">ບໍ່ພົບສະຖານີຄົວໃນສາຂາທີ່ເລືອກ</span>
      ) : (
        <div className="user-checkbox-grid">
          {stations.map((st) => {
            const checked = assignedIds.includes(st.id);
            const label = st.name_lo || st.name_en || st.name || st.id;
            return (
              <label
                key={st.id}
                className={`user-check-pill ${checked ? "checked" : ""}`}
              >
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={() => toggleStation(st.id)}
                />
                <span>
                  {label} {st.code ? `(${st.code})` : ""}
                </span>
              </label>
            );
          })}
        </div>
      )}
    </div>
  );
}