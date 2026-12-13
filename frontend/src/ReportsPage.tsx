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
import { api, downloadFile } from "./api";

type Branch = {
  id: string;
  name: string;
  code: string;
};

type SalesPeriodType = "daily" | "weekly" | "monthly" | "yearly";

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

type SalesCashierSummary = {
  cashier_id: string;
  cashier_name: string;
  payment_count: number;
  order_count: number;
  total_amount: string;
};

type SalesCashShiftSummary = {
  shift_id: string;
  shift_number: string;
  status: string;
  opened_by_name: string;
  closed_by_name: string | null;
  opened_at: string;
  closed_at: string | null;
  opening_cash: string;
  expected_cash: string | null;
  counted_cash: string | null;
  variance_cash: string | null;
};

type ReportOptions = {
  cashiers: { id: string; name: string }[];
  categories: { id: string; name_lo: string; name_en: string }[];
  menu_items: { id: string; category_id: string; name_lo: string; name_en: string }[];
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
  by_cashier: SalesCashierSummary[];
  refund_summary: { count: number; total_amount: string };
  cash_shifts: SalesCashShiftSummary[];
};

type ProfitLossReport = {
  period: SalesPeriodType;
  date_label: string;
  paid_order_count: number;
  gross_sales: string;
  discounts: string;
  refunds: string;
  refunded_tax: string;
  service_charge: string;
  delivery_fee: string;
  tax_collected: string;
  recognized_revenue: string;
  cost_of_goods_sold: string;
  gross_profit: string;
  unpriced_ingredient_count: number;
  orders_missing_stock_snapshot: number;
  cogs_complete: boolean;
};

const PERIOD_LABELS: Record<SalesPeriodType, string> = {
  daily: "ປະຈຳວັນ",
  weekly: "ປະຈຳອາທິດ",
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
  const [options, setOptions] = useState<ReportOptions>({
    cashiers: [],
    categories: [],
    menu_items: [],
  });
  const [cashierId, setCashierId] = useState("");
  const [paymentMethod, setPaymentMethod] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [menuItemId, setMenuItemId] = useState("");
  const [report, setReport] = useState<SalesReport | null>(null);
  const [profitLoss, setProfitLoss] = useState<ProfitLossReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [downloading, setDownloading] = useState("");

  const activeDateParam =
    period === "daily" || period === "weekly"
      ? dailyDate
      : period === "monthly"
        ? monthlyDate
        : yearlyDate;
  const reportParams = useMemo(() => {
    const params = new URLSearchParams({
      branch_id: branchId,
      period,
      date: activeDateParam,
    });
    if (cashierId) params.set("cashier_id", cashierId);
    if (paymentMethod) params.set("payment_method", paymentMethod);
    if (categoryId) params.set("category_id", categoryId);
    if (menuItemId) params.set("menu_item_id", menuItemId);
    return params;
  }, [branchId, period, activeDateParam, cashierId, paymentMethod, categoryId, menuItemId]);
  const profitLossParams = useMemo(
    () => new URLSearchParams({ branch_id: branchId, period, date: activeDateParam }),
    [branchId, period, activeDateParam],
  );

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
    if (!branchId) return;
    let active = true;
    async function loadOptions() {
      try {
        const result = await api<ReportOptions>(
          `/api/reports/options?branch_id=${encodeURIComponent(branchId)}`,
        );
        if (active) setOptions(result);
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "ໂຫຼດຕົວກອງບໍ່ສຳເລັດ");
      }
    }
    void loadOptions();
    return () => {
      active = false;
    };
  }, [branchId]);

  useEffect(() => {
    if (!branchId || !activeDateParam) return;
    let active = true;
    async function loadReport() {
      setLoading(true);
      setError("");
      try {
        const [salesResult, profitLossResult] = await Promise.all([
          api<SalesReport>(`/api/reports/sales?${reportParams.toString()}`),
          api<ProfitLossReport>(`/api/reports/profit-loss?${profitLossParams.toString()}`),
        ]);
        if (active) {
          setReport(salesResult);
          setProfitLoss(profitLossResult);
        }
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
  }, [branchId, period, activeDateParam, reportParams, profitLossParams]);

  async function downloadReport(kind: "sales" | "profit-loss", format: "xlsx" | "pdf") {
    if (!report || !profitLoss) return;
    const key = `${kind}-${format}`;
    setDownloading(key);
    setError("");
    try {
      const params = kind === "sales" ? reportParams : profitLossParams;
      const datePart = activeDateParam.replace(/[^0-9-]/g, "_");
      await downloadFile(
        `/api/reports/${kind}/export.${format}?${params.toString()}`,
        `${kind}_${datePart}.${format}`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "ດາວໂຫຼດລາຍງານບໍ່ສຳເລັດ");
    } finally {
      setDownloading("");
    }
  }

  const maxTrendSales = useMemo(() => {
    if (!report?.trend.length) return 1;
    const max = Math.max(...report.trend.map((pt) => Number(pt.total_sales) || 0));
    return max > 0 ? max : 1;
  }, [report]);

  const yearOptions = useMemo(() => {
    const currentYear = new Date().getFullYear();
    return Array.from({ length: 6 }, (_, i) => String(currentYear - i));
  }, []);
  const menuItemOptions = useMemo(
    () => options.menu_items.filter((item) => !categoryId || item.category_id === categoryId),
    [options, categoryId],
  );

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
          <button
            type="button"
            className="secondary-button"
            disabled={!report || !profitLoss || !!downloading}
            onClick={() => void downloadReport("sales", "xlsx")}
          >
            {downloading === "sales-xlsx" ? "..." : "Excel"}
          </button>
          <button
            type="button"
            className="secondary-button"
            disabled={!report || !profitLoss || !!downloading}
            onClick={() => void downloadReport("sales", "pdf")}
          >
            {downloading === "sales-pdf" ? "..." : "PDF"}
          </button>
          <button
            type="button"
            className="secondary-button"
            disabled={!report || !profitLoss || !!downloading}
            onClick={() => void downloadReport("profit-loss", "xlsx")}
          >
            ກຳໄລ Excel
          </button>
          <button
            type="button"
            className="secondary-button"
            disabled={!report || !profitLoss || !!downloading}
            onClick={() => void downloadReport("profit-loss", "pdf")}
          >
            ກຳໄລ PDF
          </button>
          <button type="button" className="secondary-button" onClick={() => window.print()}>
            <Printer size={16} /> ພິມລາຍງານ
          </button>
        </div>
      </div>

      {/* Filter Bar */}
      <section className="report-filter-bar no-print">
        <div className="pos-type-buttons" role="group" aria-label="ປະເພດລາຍງານ">
          {(["daily", "weekly", "monthly", "yearly"] as const).map((p) => (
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
          {(period === "daily" || period === "weekly") && (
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
        <label className="pos-select-field">
          ພະນັກງານຮັບເງິນ
          <span className="pos-select-wrap">
            <select value={cashierId} onChange={(e) => setCashierId(e.target.value)}>
              <option value="">ທຸກຄົນ</option>
              {options.cashiers.map((cashier) => (
                <option key={cashier.id} value={cashier.id}>{cashier.name}</option>
              ))}
            </select>
            <ChevronDown size={16} />
          </span>
        </label>
        <label className="pos-select-field">
          ວິທີຊຳລະ
          <span className="pos-select-wrap">
            <select value={paymentMethod} onChange={(e) => setPaymentMethod(e.target.value)}>
              <option value="">ທຸກວິທີ</option>
              <option value="CASH">ເງິນສົດ</option>
              <option value="QR_TRANSFER">ໂອນ / QR</option>
              <option value="CARD">ບັດ</option>
            </select>
            <ChevronDown size={16} />
          </span>
        </label>
        <label className="pos-select-field">
          ໝວດໝູ່
          <span className="pos-select-wrap">
            <select
              value={categoryId}
              onChange={(e) => {
                setCategoryId(e.target.value);
                setMenuItemId("");
              }}
            >
              <option value="">ທຸກໝວດໝູ່</option>
              {options.categories.map((category) => (
                <option key={category.id} value={category.id}>
                  {category.name_lo} ({category.name_en})
                </option>
              ))}
            </select>
            <ChevronDown size={16} />
          </span>
        </label>
        <label className="pos-select-field">
          ເມນູ
          <span className="pos-select-wrap">
            <select value={menuItemId} onChange={(e) => setMenuItemId(e.target.value)}>
              <option value="">ທຸກເມນູ</option>
              {menuItemOptions.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name_lo} ({item.name_en})
                </option>
              ))}
            </select>
            <ChevronDown size={16} />
          </span>
        </label>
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
                    : period === "weekly"
                      ? "ຍອດຂາຍແຍກຕາມວັນ"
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
                <div className="report-breakdown-row">
                  <span>ຈຳນວນຄືນເງິນ ({report.refund_summary.count})</span>
                  <span>{formatLAK(report.refund_summary.total_amount)}</span>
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

          <section className="report-main-grid">
            <article className="report-card">
              <header>
                <h3>ຍອດຊຳລະຕາມພະນັກງານ</h3>
              </header>
              {report.by_cashier.length === 0 ? (
                <p className="report-empty-text">ບໍ່ມີຂໍ້ມູນພະນັກງານໃນຊ່ວງນີ້</p>
              ) : (
                <div className="report-table-wrap">
                  <table className="report-table">
                    <thead>
                      <tr>
                        <th>ພະນັກງານ</th>
                        <th className="num">ຈຳນວນບິນ</th>
                        <th className="num">ຈຳນວນການຊຳລະ</th>
                        <th className="num">ຍອດຊຳລະ</th>
                      </tr>
                    </thead>
                    <tbody>
                      {report.by_cashier.map((cashier) => (
                        <tr key={cashier.cashier_id}>
                          <td>{cashier.cashier_name}</td>
                          <td className="num">{cashier.order_count.toLocaleString("lo-LA")}</td>
                          <td className="num">{cashier.payment_count.toLocaleString("lo-LA")}</td>
                          <td className="num"><strong>{formatLAK(cashier.total_amount)}</strong></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </article>

            <article className="report-card">
              <header>
                <h3>ກະເງິນ ແລະ ການປິດກະ</h3>
              </header>
              {report.cash_shifts.length === 0 ? (
                <p className="report-empty-text">ບໍ່ມີຂໍ້ມູນກະເງິນໃນຊ່ວງນີ້</p>
              ) : (
                <div className="report-table-wrap">
                  <table className="report-table">
                    <thead>
                      <tr>
                        <th>ເລກກະ / ສະຖານະ</th>
                        <th>ເປີດໂດຍ</th>
                        <th className="num">ຄາດໝາຍ</th>
                        <th className="num">ນັບໄດ້</th>
                        <th className="num">ຜິດດ່ຽງ</th>
                      </tr>
                    </thead>
                    <tbody>
                      {report.cash_shifts.map((shift) => (
                        <tr key={shift.shift_id}>
                          <td>{shift.shift_number} ({shift.status === "open" ? "ເປີດ" : "ປິດ"})</td>
                          <td>{shift.opened_by_name}</td>
                          <td className="num">{formatLAK(shift.expected_cash ?? shift.opening_cash)}</td>
                          <td className="num">{shift.counted_cash ? formatLAK(shift.counted_cash) : "—"}</td>
                          <td className="num">{shift.variance_cash ? formatLAK(shift.variance_cash) : "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </article>
          </section>

          {profitLoss && (
            <section className="report-card">
              <header>
                <h3>ສະຫຼຸບກຳໄລຂັ້ນຕົ້ນ ({profitLoss.date_label})</h3>
                <span>{profitLoss.cogs_complete ? "ຕົ້ນທຶນຄົບຖ້ວນ" : "ກວດສອບຂໍ້ມູນຕົ້ນທຶນ"}</span>
              </header>
              <div className="report-breakdown-list report-tax-summary">
                <div className="report-breakdown-row">
                  <span>ຍອດຂາຍລວມ</span>
                  <strong>{formatLAK(profitLoss.gross_sales)}</strong>
                </div>
                <div className="report-breakdown-row">
                  <span>ສ່ວນຫຼຸດ / ປັບຫຼຸດ</span>
                  <span>-{formatLAK(profitLoss.discounts)}</span>
                </div>
                <div className="report-breakdown-row">
                  <span>ຄືນເງິນ</span>
                  <span>-{formatLAK(profitLoss.refunds)}</span>
                </div>
                <div className="report-breakdown-row">
                  <span>ພາສີຈາກຄືນເງິນ (ປັນສ່ວນ)</span>
                  <span>{formatLAK(profitLoss.refunded_tax)}</span>
                </div>
                <div className="report-breakdown-row">
                  <span>ຄ່າບໍລິການ</span>
                  <span>{formatLAK(profitLoss.service_charge)}</span>
                </div>
                <div className="report-breakdown-row">
                  <span>ຄ່າຈັດສົ່ງ</span>
                  <span>{formatLAK(profitLoss.delivery_fee)}</span>
                </div>
                <div className="report-breakdown-row">
                  <span>ພາສີ (ບໍ່ນັບເປັນລາຍຮັບ)</span>
                  <span>{formatLAK(profitLoss.tax_collected)}</span>
                </div>
                <div className="report-breakdown-row">
                  <span>ລາຍຮັບຮັບຮູ້</span>
                  <strong>{formatLAK(profitLoss.recognized_revenue)}</strong>
                </div>
                <div className="report-breakdown-row">
                  <span>ຕົ້ນທຶນວັດຖຸດິບ</span>
                  <span>-{formatLAK(profitLoss.cost_of_goods_sold)}</span>
                </div>
                <div className="report-breakdown-row">
                  <strong>ກຳໄລຂັ້ນຕົ້ນ</strong>
                  <strong>{formatLAK(profitLoss.gross_profit)}</strong>
                </div>
              </div>
              {!profitLoss.cogs_complete && (
                <p className="report-empty-text">
                  ມີວັດຖຸດິບຂາດລາຄາ {profitLoss.unpriced_ingredient_count} ລາຍການ
                  ແລະອໍເດີຂາດປະຫວັດສະຕັອກ {profitLoss.orders_missing_stock_snapshot} ບິນ;
                  ກຳໄລອາດບໍ່ຄົບຖ້ວນ.
                </p>
              )}
            </section>
          )}
        </>
      ) : null}
    </main>
  );
}