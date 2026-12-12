import { Link, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useEffect, useMemo, useState } from "react";
import {
  Building2,
  LayoutDashboard,
  Menu as MenuIcon,
  ShoppingBag,
  TableProperties,
  Users,
  LogOut,
  Settings,
  CookingPot,
  Package,
  Truck,
  ChartNoAxesColumnIncreasing,
} from "lucide-react";
import { API_URL, api } from "./api";
import MenuPage from "./MenuPage";
import POSPage from "./POSPage";
import TableManagementPage from "./TableManagementPage";
import KitchenPage from "./KitchenPage";
import ReportsPage from "./ReportsPage";
import BranchesPage from "./BranchesPage";
import UsersPage from "./UsersPage";
import CustomersPage from "./CustomersPage";
import InventoryPage from "./InventoryPage";
import PurchasingPage from "./PurchasingPage";
import SettingsPage from "./SettingsPage";
import GuestOrderPage from "./GuestOrderPage";

const navItems = [
  { label: "Dashboard", lo: "ແຜງຄວບຄຸມ", path: "/dashboard", icon: LayoutDashboard },
  { label: "POS / Orders", lo: "ຂາຍ / ອໍເດີ", path: "/pos", icon: ShoppingBag },
  { label: "Tables", lo: "ໂຕະ", path: "/tables", icon: TableProperties },
  { label: "Kitchen", lo: "ຄົວ", path: "/kitchen", icon: CookingPot },
  { label: "Menu", lo: "ເມນູ", path: "/menu", icon: MenuIcon },
  { label: "Inventory", lo: "ສາງ", path: "/inventory", icon: Package },
  { label: "Purchasing", lo: "ການສັ່ງຊື້", path: "/purchasing", icon: Truck },
  { label: "Customers", lo: "ລູກຄ້າ", path: "/customers", icon: Users },
  { label: "Employees", lo: "ພະນັກງານ", path: "/users", icon: Users },
  { label: "Reports", lo: "ລາຍງານ", path: "/reports", icon: ChartNoAxesColumnIncreasing },
  { label: "Branches", lo: "ສາຂາ", path: "/branches", icon: Building2 },
  { label: "Settings", lo: "ຕັ້ງຄ່າ", path: "/settings", icon: Settings },
];

function Login() {
  const [email, setEmail] = useState("admin@example.com");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    try {
      const response = await fetch(`${API_URL}/api/auth/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password }),
      });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || "ເຂົ້າສູ່ລະບົບບໍ່ສຳເລັດ");
      localStorage.setItem("pos_token", body.access_token);
      localStorage.setItem("pos_user", JSON.stringify(body.user));
      window.location.href = "/dashboard";
    } catch (err) {
      setError(err instanceof Error ? err.message : "ເຂົ້າສູ່ລະບົບບໍ່ສຳເລັດ");
    }
  }

  return (
    <main className="login-page">
      <form className="login-card" onSubmit={submit}>
        <div className="login-mark"><ShoppingBag size={30} /></div>
        <h1>ເຂົ້າສູ່ລະບົບ POS</h1>
        <p>ລະບົບຈັດການຮ້ານອາຫານ</p>
        <label>ອີເມວ</label>
        <input value={email} onChange={(event) => setEmail(event.target.value)} type="email" required />
        <label>ລະຫັດຜ່ານ</label>
        <input value={password} onChange={(event) => setPassword(event.target.value)} type="password" required />
        {error && <div className="error">{error}</div>}
        <button type="submit">ເຂົ້າສູ່ລະບົບ</button>
      </form>
    </main>
  );
}

function AppShell() {
  const location = useLocation();
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const user = JSON.parse(localStorage.getItem("pos_user") || '{"full_name":"User"}');

  function logout() {
    localStorage.removeItem("pos_token");
    localStorage.removeItem("pos_user");
    window.location.href = "/login";
  }

  const title = navItems.find((item) => item.path === location.pathname)?.lo || "ແຜງຄວບຄຸມ";

  return (
    <div className="app-shell">
      <aside className={sidebarOpen ? "sidebar" : "sidebar collapsed"}>
        <div className="brand">
          <div className="brand-icon"><ShoppingBag size={22} /></div>
          {sidebarOpen && <div><strong>LAO POS</strong><span>Restaurant</span></div>}
        </div>
        <nav>
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = location.pathname === item.path;
            return (
              <Link className={active ? "active" : ""} to={item.path} key={item.path} title={item.lo}>
                <Icon size={20} /><span>{sidebarOpen ? item.lo : ""}</span>
              </Link>
            );
          })}
        </nav>
        <button className="logout" onClick={logout}><LogOut size={20} /><span>{sidebarOpen ? "ອອກຈາກລະບົບ" : ""}</span></button>
      </aside>
      <div className="main">
        <header>
          <button className="menu-toggle" onClick={() => setSidebarOpen((open) => !open)}><MenuIcon size={22} /></button>
          <h1>{title}</h1>
          <div className="user"><div className="avatar">{user.full_name?.charAt(0) || "U"}</div><span>{user.full_name}</span></div>
        </header>
        <Routes>
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/pos" element={<POSPage />} />
          <Route path="/menu" element={<MenuPage />} />
          <Route path="/tables" element={<TableManagementPage />} />
          <Route path="/kitchen" element={<KitchenPage />} />
          <Route path="/reports" element={<ReportsPage />} />
          <Route path="/branches" element={<BranchesPage />} />
          <Route path="/users" element={<UsersPage />} />
          <Route path="/customers" element={<CustomersPage />} />
          <Route path="/inventory" element={<InventoryPage />} />
          <Route path="/purchasing" element={<PurchasingPage />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="/guest-order" element={<GuestOrderPage />} />
          {navItems
            .filter((item) => !["/dashboard", "/pos", "/menu", "/tables", "/kitchen", "/reports","/branches", "/users", "/customers", "/inventory", "/purchasing", "/settings", "/guest-order"].includes(item.path))
            .map((item) => (
              <Route key={item.path} path={item.path} element={<PlaceholderPage title={item.lo} />} />
            ))}
          <Route path="*" element={<Navigate to="/dashboard" replace />} />
        </Routes>
      </div>
    </div>
  );
}

type DashboardBranch = {
  id: string;
  name: string;
  code: string;
};

type DashboardReport = {
  total_orders: number;
  net_sales: string;
  average_order_value: string;
  trend: { label: string; order_count: number; total_sales: string }[];
};

type ActiveOrderSummary = {
  id: string;
  status: string;
};

function formatLAK(value: string | number | undefined): string {
  const num = Number(String(value ?? "0").replace(/,/g, ""));
  if (Number.isNaN(num)) return "0 ກີບ";
  return `${new Intl.NumberFormat("lo-LA", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(num)} ກີບ`;
}

function Dashboard() {
  const [branches, setBranches] = useState<DashboardBranch[]>([]);
  const [branchSales, setBranchSales] = useState<Record<string, DashboardReport>>({});
  const [pendingKitchenCount, setPendingKitchenCount] = useState(0);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    async function loadDashboard() {
      try {
        const branchList = await api<DashboardBranch[]>("/api/orders/branches");
        if (!active) return;
        setBranches(branchList);

        const now = new Date();
        const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;

        const reportsEntries = await Promise.all(
          branchList.map(async (branch) => {
            const [rep, openOrders] = await Promise.all([
              api<DashboardReport>(
                `/api/reports/sales?branch_id=${encodeURIComponent(branch.id)}&period=daily&date=${today}`,
              ),
              api<ActiveOrderSummary[]>(
                `/api/orders?branch_id=${encodeURIComponent(branch.id)}&include_closed=false`,
              ),
            ]);
            const kitchenPending = openOrders.filter((o) =>
              ["confirmed", "sent_to_kitchen", "preparing"].includes(o.status),
            ).length;
            return { branchId: branch.id, rep, kitchenPending };
          }),
        );

        if (!active) return;
        const map: Record<string, DashboardReport> = {};
        let totalPending = 0;
        for (const entry of reportsEntries) {
          map[entry.branchId] = entry.rep;
          totalPending += entry.kitchenPending;
        }
        setBranchSales(map);
        setPendingKitchenCount(totalPending);
      } catch {
        // Keep zero fallback if API fails
      } finally {
        if (active) setLoading(false);
      }
    }
    void loadDashboard();
    return () => {
      active = false;
    };
  }, []);

  const primaryReport = branches.length > 0 ? branchSales[branches[0].id] : undefined;
  const totalSales = useMemo(
    () =>
      Object.values(branchSales).reduce(
        (sum, r) => sum + (Number(r.net_sales) || 0),
        0,
      ),
    [branchSales],
  );
  const totalOrders = useMemo(
    () =>
      Object.values(branchSales).reduce((sum, r) => sum + (r.total_orders || 0), 0),
    [branchSales],
  );
  const avgOrder = totalOrders > 0 ? totalSales / totalOrders : 0;

  const maxHourly = useMemo(() => {
    if (!primaryReport?.trend.length) return 1;
    const max = Math.max(...primaryReport.trend.map((t) => Number(t.total_sales) || 0));
    return max > 0 ? max : 1;
  }, [primaryReport]);

  return (
    <main className="content">
      <section className="stats-grid">
        <Metric
          title="ຍອດຂາຍມື້ນີ້"
          value={loading ? "..." : formatLAK(totalSales)}
          detail={totalOrders > 0 ? `ຊຳລະແລ້ວ ${totalOrders} ບິນ` : "ຍັງບໍ່ມີການຂາຍ"}
        />
        <Metric
          title="ຈຳນວນອໍເດີ"
          value={loading ? "..." : String(totalOrders)}
          detail="ອໍເດີມື້ນີ້"
        />
        <Metric
          title="ມູນຄ່າສະເລ່ຍ"
          value={loading ? "..." : formatLAK(avgOrder)}
          detail="ຕໍ່ອໍເດີ"
        />
        <Metric
          title="ອໍເດີຄ້າງ"
          value={loading ? "..." : String(pendingKitchenCount)}
          detail="ລໍຖ້າໃນຄົວ"
        />
      </section>
      <section className="dashboard-grid">
        <div className="panel wide">
          <h2>ຍອດຂາຍມື້ນີ້ (ແຍກຕາມຊົ່ວໂມງ)</h2>
          {!primaryReport || totalOrders === 0 ? (
            <div className="empty-chart">
              <ChartNoAxesColumnIncreasing size={48} />
              <p>ສະແດງຂໍ້ມູນຫຼັງເລີ່ມຂາຍອໍເດີ</p>
            </div>
          ) : (
            <div className="dashboard-bar-chart">
              {primaryReport.trend.map((pt) => {
                const val = Number(pt.total_sales) || 0;
                const pct = val > 0 ? Math.max(6, Math.round((val / maxHourly) * 100)) : 0;
                return (
                  <div
                    className="report-bar-col"
                    key={pt.label}
                    title={`${pt.label}: ${formatLAK(pt.total_sales)} (${pt.order_count} ບິນ)`}
                  >
                    <div className="report-bar-track">
                      <div className="report-bar-fill" style={{ height: `${pct}%` }} />
                    </div>
                    <span className="report-bar-label">{pt.label.slice(0, 2)}</span>
                  </div>
                );
              })}
            </div>
          )}
        </div>
        <div className="panel">
          <h2>ສາຂາ</h2>
          {branches.length === 0 ? (
            <div className="empty-state">
              <Building2 size={36} />
              <p>ຍັງບໍ່ມີຂໍ້ມູນຂາຍ</p>
            </div>
          ) : (
            <div className="dashboard-branch-list">
              {branches.map((branch) => {
                const bRep = branchSales[branch.id];
                return (
                  <div className="dashboard-branch-item" key={branch.id}>
                    <div>
                      <strong>{branch.name}</strong>
                      <div style={{ fontSize: "0.8rem", color: "#6b7280" }}>
                        {branch.code} · {bRep?.total_orders ?? 0} ບິນ
                      </div>
                    </div>
                    <strong>{formatLAK(bRep?.net_sales ?? 0)}</strong>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </section>
    </main>
  );
}

function Metric({ title, value, detail }: { title: string; value: string; detail: string }) {
  return <article className="metric"><span>{title}</span><strong>{value}</strong><small>{detail}</small></article>;
}

function PlaceholderPage({ title }: { title: string }) {
  return <main className="content"><div className="module-placeholder"><Settings size={42} /><h2>{title}</h2><p>ໂມດູນນີ້ຈະຖືກເຊື່ອມຕໍ່ໃນຂັ້ນຕອນຖັດໄປ</p></div></main>;
}

export default function App() {
  const token = localStorage.getItem("pos_token");
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/*" element={token ? <AppShell /> : <Navigate to="/login" replace />} />
    </Routes>
  );
}