import { useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  Banknote,
  Calendar,
  ChevronDown,
  CreditCard,
  Printer,
  QrCode,
  Receipt,
  ShoppingBag,
  TrendingUp,
} from "lucide-react";
import { api } from "./api";

type Branch = {
  id: string;
  name: string;
  code: string;
};

type SalesPeriodType = "daily" | "monthly" | "yearly";

type SalesBreakdownPoint = {
  label: string;
  order_count: number;
  total_sales: string;
};

type SalesPaymentMethodSummary = {
  payment_method: string;
  count: number;
  total_amount: string;
};

type SalesTopItemSummary = {
  menu_item_id: string;
  name_lo: string;
  name_en: string;
  quantity_sold: number;
  total_revenue: string;
};

type SalesReport = {
  period: SalesPeriodType;
  date_label: string;
  total_orders: number;
  gross_sales: string;
  total_discount: string;
  total_service_charge: string;
  total_tax: string;
  total_delivery_fee: string;
  net_sales: string;
  average_order_value: string;
  by_payment_method: SalesPaymentMethodSummary[];
  by_order_type: Record<string, string>;
  trend: SalesBreakdownPoint[];
  top_items: SalesTopItemSummary[];
};

const PERIOD_LABELS: Record<SalesPeriodType, string> = {
  daily: "ປະຈຳວັນ",
  monthly: "ປະຈຳເດືອນ",
  yearly: "ປະຈຳປີ",
};

const PAYMENT_METHOD_LABELS: Record<string, string> = {
  CASH: "ເງິນສົດ",
  QR_TRANSFER: "ໂອນ / QR",
  CARD: "ບັດ",
};

const ORDER_TYPE_LABELS: Record<string, string> = {
  dine_in: "ກິນຢູ່ຮ້ານ",
  takeaway: "ຮັບກັບບ້ານ",
  delivery: "ຈັດສົ່ງ",
};

function formatLAK(value: string | number | undefined): string {
  const num = Number(String(value ?? "0").replace(/,/g, ""));
  if (Number.isNaN(num)) return "0.00 ₭";
  return `${new Intl.NumberFormat("lo-LA", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(num)} ₭`;
}

function getTodayStrings() {
  const now = new Date();
  const yyyy = now.getFullYear();
  const mm = String(now.getMonth() + 1).padStart(2, "0");
  const dd = String(now.getDate()).padStart(2, "0");
  return {
    daily: `${yyyy}-${mm}-${dd}`,
    monthly: `${yyyy}-${mm}`,
    yearly: `${yyyy}`,
  };
}

export default function ReportsPage() {
  const defaults = useMemo(() => getTodayStrings(), []);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [branchId, setBranchId] = useState("");
  const [period, setPeriod] = useState<SalesPeriodType>("daily");
  const [dailyDate, setDailyDate] = useState(defaults.daily);
  const [monthlyDate, setMonthlyDate] = useState(defaults.monthly);
  const [yearlyDate, setYearlyDate] = useState(defaults.yearly);
  const [report, setReport] = useState<SalesReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const activeDateParam =
    period === "daily" ? dailyDate : period === "monthly" ? monthlyDate : yearlyDate;

  useEffect(() => {
    let active = true;
    async function loadBranches() {
      try {
        const result = await api<Branch[]>("/api/orders/branches");
        if (!active) return;
        setBranches(result);
        if (result.length > 0) setBranchId(result[0].id);
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "ໂຫຼດຂໍ້ມູນສາຂາບໍ່ສຳເລັດ");
      }
    }
    void loadBranches();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!branchId || !activeDateParam) return;
    let active = true;
    async function loadReport() {
      setLoading(true);
      setError("");
      try {
        const result = await api<SalesReport>(
          `/api/reports/sales?branch_id=${encodeURIComponent(branchId)}&period=${period}&date=${encodeURIComponent(activeDateParam)}`,
        );
        if (active) setReport(result);
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "ໂຫຼດລາຍງານບໍ່ສຳເລັດ");
      } finally {
        if (active) setLoading(false);
      }
    }
    void loadReport();
    return () => {
      active = false;
    };
  }, [branchId, period, activeDateParam]);

  const maxTrendSales = useMemo(() => {
    if (!report?.trend.length) return 1;
    const max = Math.max(...report.trend.map((pt) => Number(pt.total_sales) || 0));
    return max > 0 ? max : 1;
  }, [report]);

  const yearOptions = useMemo(() => {
    const currentYear = new Date().getFullYear();
    return Array.from({ length: 6 }, (_, i) => String(currentYear - i));
  }, []);

  return (
    <main className="reports-page">
      <div className="pos-heading">
        <div>
          <span className="eyebrow">ສະຫຼຸບຜົນປະກອບການ</span>
          <h2>ລາຍງານຍອດຂາຍ ({PERIOD_LABELS[period]})</h2>
        </div>

        <div className="pos-top-controls no-print">
          <label className="pos-select-field">
            ສາຂາ
            <span className="pos-select-wrap">
              <select value={branchId} onChange={(e) => setBranchId(e.target.value)}>
                {branches.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.name} ({b.code})
                  </option>
                ))}
              </select>
              <ChevronDown size={16} />
            </span>
          </label>
          <button type="button" className="secondary-button" onClick={() => window.print()}>
            <Printer size={16} /> ພິມລາຍງານ
          </button>
        </div>
      </div>

      {/* Filter Bar */}
      <section className="report-filter-bar no-print">
        <div className="pos-type-buttons" role="group" aria-label="ປະເພດລາຍງານ">
          {(["daily", "monthly", "yearly"] as const).map((p) => (
            <button
              type="button"
              key={p}
              className={period === p ? "selected" : ""}
              onClick={() => setPeriod(p)}
            >
              {PERIOD_LABELS[p]}
            </button>
          ))}
        </div>

        <div className="report-date-picker">
          <Calendar size={17} />
          {period === "daily" && (
            <input
              type="date"
              value={dailyDate}
              onChange={(e) => setDailyDate(e.target.value)}
            />
          )}
          {period === "monthly" && (
            <input
              type="month"
              value={monthlyDate}
              onChange={(e) => setMonthlyDate(e.target.value)}
            />
          )}
          {period === "yearly" && (
            <select value={yearlyDate} onChange={(e) => setYearlyDate(e.target.value)}>
              {yearOptions.map((y) => (
                <option key={y} value={y}>
                  ປີ {y}
                </option>
              ))}
            </select>
          )}
        </div>
      </section>

      {error && (
        <div className="menu-alert error-alert" role="alert">
          <span>
            <AlertCircle size={16} /> {error}
          </span>
        </div>
      )}

      {loading ? (
        <div className="pos-loading">ກຳລັງໂຫຼດຂໍ້ມູນລາຍງານ...</div>
      ) : report ? (
        <>
          {/* KPI Summary Cards */}
          <section className="report-kpi-grid">
            <article className="report-kpi-card highlight">
              <div className="report-kpi-icon">
                <Banknote size={22} />
              </div>
              <div>
                <span>ຍອດຂາຍສຸດທິ ({report.date_label})</span>
                <strong>{formatLAK(report.net_sales)}</strong>
              </div>
            </article>

            <article className="report-kpi-card">
              <div className="report-kpi-icon">
                <Receipt size={22} />
              </div>
              <div>
                <span>ຈຳນວນບິນທີ່ຊຳລະແລ້ວ</span>
                <strong>{report.total_orders.toLocaleString("lo-LA")} ບິນ</strong>
              </div>
            </article>

            <article className="report-kpi-card">
              <div className="report-kpi-icon">
                <TrendingUp size={22} />
              </div>
              <div>
                <span>ຍອດສະເລ່ຍຕໍ່ບິນ</span>
                <strong>{formatLAK(report.average_order_value)}</strong>
              </div>
            </article>

            <article className="report-kpi-card">
              <div className="report-kpi-icon">
                <ShoppingBag size={22} />
              </div>
              <div>
                <span>ສ່ວນຫຼຸດລວມ</span>
                <strong>{formatLAK(report.total_discount)}</strong>
              </div>
            </article>
          </section>

          {/* Chart & Breakdown Grid */}
          <section className="report-main-grid">
            {/* Sales Trend Bar Chart */}
            <article className="report-card report-chart-card">
              <header>
                <h3>
                  {period === "daily"
                    ? "ຍອດຂາຍແຍກຕາມຊົ່ວໂມງ"
                    : period === "monthly"
                      ? "ຍອດຂາຍແຍກຕາມວັນທີ"
                      : "ຍອດຂາຍແຍກຕາມເດືອນ"}
                </h3>
                <span>{report.date_label}</span>
              </header>

              <div className="report-bar-chart">
                {report.trend.map((point) => {
                  const val = Number(point.total_sales) || 0;
                  const heightPercent = val > 0 ? Math.max(6, Math.round((val / maxTrendSales) * 100)) : 0;
                  return (
                    <div
                      className="report-bar-col"
                      key={point.label}
                      title={`${point.label}: ${formatLAK(point.total_sales)} (${point.order_count} ບິນ)`}
                    >
                      <div className="report-bar-track">
                        <div
                          className="report-bar-fill"
                          style={{ height: `${heightPercent}%` }}
                        />
                      </div>
                      <span className="report-bar-label">
                        {period === "daily" ? point.label.slice(0, 2) : point.label}
                      </span>
                    </div>
                  );
                })}
              </div>
            </article>

            {/* Payment Methods & Order Types */}
            <article className="report-card">
              <header>
                <h3>ແຍກຕາມຊ່ອງທາງຊຳລະ</h3>
              </header>
              <div className="report-breakdown-list">
                {report.by_payment_method.length === 0 ? (
                  <p className="report-empty-text">ຍັງບໍ່ມີຂໍ້ມູນການຊຳລະໃນຊ່ວງເວລານີ້</p>
                ) : (
                  report.by_payment_method.map((pm) => (
                    <div className="report-breakdown-row" key={pm.payment_method}>
                      <div className="report-breakdown-title">
                        {pm.payment_method === "CASH" ? (
                          <Banknote size={16} />
                        ) : pm.payment_method === "QR_TRANSFER" ? (
                          <QrCode size={16} />
                        ) : (
                          <CreditCard size={16} />
                        )}
                        <span>
                          {PAYMENT_METHOD_LABELS[pm.payment_method] ?? pm.payment_method} ({pm.count} ບິນ)
                        </span>
                      </div>
                      <strong>{formatLAK(pm.total_amount)}</strong>
                    </div>
                  ))
                )}
              </div>

              <hr className="report-divider" />

              <header>
                <h3>ແຍກຕາມປະເພດອໍເດີ</h3>
              </header>
              <div className="report-breakdown-list">
                {Object.entries(report.by_order_type).map(([type, amount]) => (
                  <div className="report-breakdown-row" key={type}>
                    <span>{ORDER_TYPE_LABELS[type] ?? type}</span>
                    <strong>{formatLAK(amount)}</strong>
                  </div>
                ))}
              </div>

              <hr className="report-divider" />

              <div className="report-breakdown-list report-tax-summary">
                <div className="report-breakdown-row">
                  <span>ຍອດຂາຍກ່ອນຫັກສ່ວນຫຼຸດ</span>
                  <span>{formatLAK(report.gross_sales)}</span>
                </div>
                <div className="report-breakdown-row">
                  <span>ຄ່າບໍລິການ (Service Charge)</span>
                  <span>{formatLAK(report.total_service_charge)}</span>
                </div>
                <div className="report-breakdown-row">
                  <span>ພາສີ (Tax)</span>
                  <span>{formatLAK(report.total_tax)}</span>
                </div>
                <div className="report-breakdown-row">
                  <span>ຄ່າຈັດສົ່ງ</span>
                  <span>{formatLAK(report.total_delivery_fee)}</span>
                </div>
              </div>
            </article>
          </section>

          {/* Top Selling Menu Items */}
          <section className="report-card">
            <header>
              <h3>10 ອັນດັບເມນູຂາຍດີ</h3>
              <span>ລຽງຕາມຈຳນວນທີ່ຂາຍໄດ້</span>
            </header>
            {report.top_items.length === 0 ? (
              <p className="report-empty-text">ບໍ່ມີລາຍການຂາຍໃນຊ່ວງເວລານີ້</p>
            ) : (
              <div className="report-table-wrap">
                <table className="report-table">
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>ຊື່ເມນູ</th>
                      <th className="num">ຈຳນວນທີ່ຂາຍ</th>
                      <th className="num">ຍອດຂາຍລວມ</th>
                    </tr>
                  </thead>
                  <tbody>
                    {report.top_items.map((item, idx) => (
                      <tr key={item.menu_item_id}>
                        <td>{idx + 1}</td>
                        <td>
                          <strong>{item.name_lo}</strong>
                          <small>{item.name_en}</small>
                        </td>
                        <td className="num">{item.quantity_sold.toLocaleString("lo-LA")}</td>
                        <td className="num">
                          <strong>{formatLAK(item.total_revenue)}</strong>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      ) : null}
    </main>
  );
}