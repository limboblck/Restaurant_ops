import { useCallback, useEffect, useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import {
  CheckCircle2,
  ChefHat,
  Clock,
  Minus,
  Plus,
  ReceiptText,
  Send,
  ShoppingBag,
  UtensilsCrossed,
  X,
} from "lucide-react";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

type ModifierOption = {
  id: string;
  name_lo: string;
  name_en: string;
  price_delta: string | number;
};

type ModifierGroup = {
  id: string;
  name_lo: string;
  name_en: string;
  min_selection: number;
  max_selection: number;
  options: ModifierOption[];
};

type GuestMenuItem = {
  id: string;
  category_id: string;
  name_lo: string;
  name_en: string;
  description_lo?: string | null;
  image_url?: string | null;
  price: string | number;
  modifier_groups: ModifierGroup[];
};

type GuestCategory = {
  id: string;
  name_lo: string;
  name_en: string;
};

type GuestMenuPayload = {
  restaurant_name: string;
  branch_name: string;
  table_id: string;
  table_number: string;
  area_name: string;
  currency: string;
  categories: GuestCategory[];
  items: GuestMenuItem[];
};

type GuestOrderItemStatus = {
  id: string;
  name_lo: string;
  quantity: number;
  unit_price: string | number;
  line_subtotal: string | number;
  notes?: string | null;
  kitchen_status: string;
};

type GuestOrderStatus = {
  has_active_order: boolean;
  order_number?: string | null;
  status?: string | null;
  subtotal: string | number;
  tax_amount: string | number;
  service_charge: string | number;
  grand_total: string | number;
  items: GuestOrderItemStatus[];
};

type CartEntry = {
  key: string;
  menu_item: GuestMenuItem;
  quantity: number;
  notes: string;
  selected_options: ModifierOption[];
  unit_price: number;
};

function formatLAK(value: string | number): string {
  const num = Number(value) || 0;
  return `${Math.round(num).toLocaleString("en-US")} ₭`;
}

function kitchenStatusLabel(st: string): { text: string; color: string } {
  switch (st) {
    case "preparing":
      return { text: "ກຳລັງປຸງແຕ່ງ", color: "#d97706" };
    case "ready":
      return { text: "ພ້ອມເສີບ", color: "#059669" };
    case "served":
      return { text: "ເສີບແລ້ວ", color: "#2563eb" };
    default:
      return { text: "ສົ່ງເຂົ້າຄົວແລ້ວ", color: "#6b7280" };
  }
}

export default function GuestOrderPage() {
  const { tableToken = "" } = useParams<{ tableToken: string }>();

  const [menuData, setMenuData] = useState<GuestMenuPayload | null>(null);
  const [orderStatus, setOrderStatus] = useState<GuestOrderStatus | null>(null);
  const [selectedCat, setSelectedCat] = useState<string>("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");

  // Cart & Modals
  const [cart, setCart] = useState<CartEntry[]>([]);
  const [cartDrawerOpen, setCartDrawerOpen] = useState(false);
  const [billModalOpen, setBillModalOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  // Item Customization Modal
  const [customItem, setCustomItem] = useState<GuestMenuItem | null>(null);
  const [customQty, setCustomQty] = useState(1);
  const [customNotes, setCustomNotes] = useState("");
  const [customSelectedOpts, setCustomSelectedOpts] = useState<Record<string, string[]>>({});

  const fetchOrderStatus = useCallback(async () => {
    if (!tableToken) return;
    try {
      const res = await fetch(`${API_BASE}/api/guest/orders/${tableToken}`);
      if (res.ok) {
        const data = (await res.json()) as GuestOrderStatus;
        setOrderStatus(data);
      }
    } catch {
      // ignore silent polling errors
    }
  }, [tableToken]);

  useEffect(() => {
    let active = true;
    async function init() {
      setLoading(true);
      setError("");
      try {
        const res = await fetch(`${API_BASE}/api/guest/menu/${tableToken}`);
        if (!res.ok) {
          const errBody = await res.json().catch(() => ({}));
          throw new Error(errBody.detail || "ບໍ່ສາມາດເປີດເມນູຂອງໂຕະນີ້ໄດ້");
        }
        const data = (await res.json()) as GuestMenuPayload;
        if (!active) return;
        setMenuData(data);
        await fetchOrderStatus();
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "ເກີດຂໍ້ຜິດພາດ");
      } finally {
        if (active) setLoading(false);
      }
    }
    void init();
    const timer = window.setInterval(() => {
      void fetchOrderStatus();
    }, 10000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [tableToken, fetchOrderStatus]);

  const filteredItems = useMemo(() => {
    if (!menuData) return [];
    if (selectedCat === "all") return menuData.items;
    return menuData.items.filter((i) => i.category_id === selectedCat);
  }, [menuData, selectedCat]);

  const cartCount = useMemo(
    () => cart.reduce((sum, entry) => sum + entry.quantity, 0),
    [cart],
  );
  const cartTotal = useMemo(
    () => cart.reduce((sum, entry) => sum + entry.unit_price * entry.quantity, 0),
    [cart],
  );

  function openItemSelector(item: GuestMenuItem) {
    setCustomItem(item);
    setCustomQty(1);
    setCustomNotes("");
    const defaults: Record<string, string[]> = {};
    for (const grp of item.modifier_groups) {
      if (grp.min_selection > 0 && grp.options.length > 0) {
        defaults[grp.id] = [grp.options[0].id];
      } else {
        defaults[grp.id] = [];
      }
    }
    setCustomSelectedOpts(defaults);
  }

  function toggleModifierOption(grp: ModifierGroup, optId: string) {
    setCustomSelectedOpts((prev) => {
      const current = prev[grp.id] ?? [];
      if (grp.max_selection === 1) {
        return { ...prev, [grp.id]: current.includes(optId) && grp.min_selection === 0 ? [] : [optId] };
      }
      if (current.includes(optId)) {
        return { ...prev, [grp.id]: current.filter((id) => id !== optId) };
      }
      if (current.length >= grp.max_selection) return prev;
      return { ...prev, [grp.id]: [...current, optId] };
    });
  }

  function confirmAddToCart() {
    if (!customItem) return;
    const chosenIds = Object.values(customSelectedOpts).flat();
    const allOpts = customItem.modifier_groups.flatMap((g) => g.options);
    const chosenOpts = allOpts.filter((o) => chosenIds.includes(o.id));
    const extra = chosenOpts.reduce((s, o) => s + (Number(o.price_delta) || 0), 0);
    const unitPrice = (Number(customItem.price) || 0) + extra;
    const cleanNotes = customNotes.trim();
    const key = `${customItem.id}:${chosenIds.sort().join(",")}:${cleanNotes}`;

    setCart((prev) => {
      const existing = prev.find((c) => c.key === key);
      if (existing) {
        return prev.map((c) =>
          c.key === key ? { ...c, quantity: c.quantity + customQty } : c,
        );
      }
      return [
        ...prev,
        {
          key,
          menu_item: customItem,
          quantity: customQty,
          notes: cleanNotes,
          selected_options: chosenOpts,
          unit_price: unitPrice,
        },
      ];
    });

    setCustomItem(null);
    setToast(`ເພີ່ມ "${customItem.name_lo}" ລົງກະຕ່າແລ້ວ`);
    window.setTimeout(() => setToast(""), 2200);
  }

  function updateCartQty(key: string, delta: number) {
    setCart((prev) =>
      prev
        .map((c) => (c.key === key ? { ...c, quantity: c.quantity + delta } : c))
        .filter((c) => c.quantity > 0),
    );
  }

  async function handleSubmitOrder() {
    if (cart.length === 0 || submitting) return;
    setSubmitting(true);
    setError("");
    try {
      const res = await fetch(`${API_BASE}/api/guest/orders/${tableToken}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          items: cart.map((c) => ({
            menu_item_id: c.menu_item.id,
            quantity: c.quantity,
            notes: c.notes || null,
            modifier_option_ids: c.selected_options.map((o) => o.id),
          })),
        }),
      });
      if (!res.ok) {
        const errBody = await res.json().catch(() => ({}));
        throw new Error(errBody.detail || "ສົ່ງອໍເດີບໍ່ສຳເລັດ");
      }
      const updatedOrder = (await res.json()) as GuestOrderStatus;
      setOrderStatus(updatedOrder);
      setCart([]);
      setCartDrawerOpen(false);
      setToast("ສົ່ງອໍເດີເຂົ້າຄົວສຳເລັດແລ້ວ! ກະລຸນາລໍຖ້າສັກຄູ່");
      window.setTimeout(() => setToast(""), 3500);
    } catch (err) {
      setError(err instanceof Error ? err.message : "ສົ່ງອໍເດີບໍ່ສຳເລັດ");
    } finally {
      setSubmitting(false);
    }
  }

  if (loading) {
    return (
      <div className="guest-shell">
        <div className="guest-center-box">ກຳລັງໂຫຼດເມນູອາຫານ...</div>
      </div>
    );
  }

  if (error && !menuData) {
    return (
      <div className="guest-shell">
        <div className="guest-center-box" style={{ color: "#dc2626" }}>
          <h3>ບໍ່ສາມາດເປີດໜ້າສັ່ງອາຫານໄດ້</h3>
          <p>{error}</p>
        </div>
      </div>
    );
  }

  if (!menuData) return null;

  return (
    <div className="guest-shell">
      {/* Top Restaurant & Table Header */}
      <header className="guest-header">
        <div>
          <span className="guest-branch-tag">{menuData.branch_name}</span>
          <h1>{menuData.restaurant_name}</h1>
          <div className="guest-table-badge">
            <UtensilsCrossed size={14} />
            <strong>ໂຕະ {menuData.table_number}</strong>
            {menuData.area_name && <span>• {menuData.area_name}</span>}
          </div>
        </div>

        {orderStatus?.has_active_order && (
          <button
            type="button"
            className="guest-ordered-btn"
            onClick={() => setBillModalOpen(true)}
          >
            <ReceiptText size={16} />
            <div>
              <small>ທີ່ສັ່ງແລ້ວ ({orderStatus.items.length})</small>
              <strong>{formatLAK(orderStatus.grand_total)}</strong>
            </div>
          </button>
        )}
      </header>

      {/* Category Pills */}
      <nav className="guest-cats">
        <button
          type="button"
          className={`guest-cat-pill ${selectedCat === "all" ? "active" : ""}`}
          onClick={() => setSelectedCat("all")}
        >
          ທັງໝົດ ({menuData.items.length})
        </button>
        {menuData.categories.map((cat) => (
          <button
            key={cat.id}
            type="button"
            className={`guest-cat-pill ${selectedCat === cat.id ? "active" : ""}`}
            onClick={() => setSelectedCat(cat.id)}
          >
            {cat.name_lo}
          </button>
        ))}
      </nav>

      {toast && (
        <div className="guest-toast">
          <CheckCircle2 size={16} /> {toast}
        </div>
      )}

      {/* Menu Grid */}
      <main className="guest-menu-list">
        {filteredItems.map((item) => (
          <article
            key={item.id}
            className="guest-food-card"
            onClick={() => openItemSelector(item)}
          >
            <div className="guest-food-info">
              <h3>{item.name_lo}</h3>
              {item.name_en && <small className="guest-food-en">{item.name_en}</small>}
              {item.description_lo && <p>{item.description_lo}</p>}
              <div className="guest-food-bottom">
                <strong className="guest-price">{formatLAK(item.price)}</strong>
                <span className="guest-add-circle">
                  <Plus size={16} />
                </span>
              </div>
            </div>
            {item.image_url && (
              <img src={item.image_url} alt={item.name_lo} className="guest-food-img" />
            )}
          </article>
        ))}
      </main>

      {/* Bottom Floating Cart Bar */}
      {cartCount > 0 && (
        <div className="guest-bottom-bar">
          <button
            type="button"
            className="guest-cart-trigger"
            onClick={() => setCartDrawerOpen(true)}
          >
            <span className="guest-cart-badge">
              <ShoppingBag size={18} /> {cartCount}
            </span>
            <span>ເບິ່ງກະຕ່າ & ສັ່ງອາຫານ</span>
            <strong>{formatLAK(cartTotal)}</strong>
          </button>
        </div>
      )}

      {/* Item Customization Modal */}
      {customItem && (
        <div className="guest-modal-backdrop" onClick={() => setCustomItem(null)}>
          <div className="guest-sheet" onClick={(e) => e.stopPropagation()}>
            <div className="guest-sheet-header">
              <div>
                <h3>{customItem.name_lo}</h3>
                <strong className="guest-price">{formatLAK(customItem.price)}</strong>
              </div>
              <button type="button" className="icon-button" onClick={() => setCustomItem(null)}>
                <X size={20} />
              </button>
            </div>

            {customItem.modifier_groups.map((grp) => (
              <div key={grp.id} className="guest-mod-group">
                <h4>
                  {grp.name_lo}{" "}
                  <small>
                    ({grp.max_selection === 1 ? "ເລືອກໄດ້ 1" : `ເລືອກໄດ້ສູງສຸດ ${grp.max_selection}`})
                  </small>
                </h4>
                <div className="guest-mod-list">
                  {grp.options.map((opt) => {
                    const selected = (customSelectedOpts[grp.id] ?? []).includes(opt.id);
                    return (
                      <button
                        key={opt.id}
                        type="button"
                        className={`guest-mod-opt ${selected ? "selected" : ""}`}
                        onClick={() => toggleModifierOption(grp, opt.id)}
                      >
                        <span>{opt.name_lo}</span>
                        {Number(opt.price_delta) > 0 && (
                          <span>+{formatLAK(opt.price_delta)}</span>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>
            ))}

            <label className="guest-note-box">
              <span>ໝາຍເຫດເຖິງຄົວ (ຖ້າມີ)</span>
              <input
                type="text"
                placeholder="ເຊັ່ນ: ບໍ່ໃສ່ຜັກຫອມ, ເຜັດໜ້ອຍ..."
                value={customNotes}
                onChange={(e) => setCustomNotes(e.target.value)}
              />
            </label>

            <div className="guest-sheet-actions">
              <div className="guest-qty-stepper">
                <button
                  type="button"
                  onClick={() => setCustomQty((q) => Math.max(1, q - 1))}
                >
                  <Minus size={16} />
                </button>
                <strong>{customQty}</strong>
                <button type="button" onClick={() => setCustomQty((q) => q + 1)}>
                  <Plus size={16} />
                </button>
              </div>

              <button
                type="button"
                className="guest-primary-btn"
                onClick={confirmAddToCart}
              >
                ເພີ່ມລົງກະຕ່າ
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Cart Review Drawer */}
      {cartDrawerOpen && (
        <div className="guest-modal-backdrop" onClick={() => setCartDrawerOpen(false)}>
          <div className="guest-sheet" onClick={(e) => e.stopPropagation()}>
            <div className="guest-sheet-header">
              <h3>ລາຍການໃນກະຕ່າ (ໂຕະ {menuData.table_number})</h3>
              <button type="button" className="icon-button" onClick={() => setCartDrawerOpen(false)}>
                <X size={20} />
              </button>
            </div>

            {error && <p style={{ color: "#dc2626", fontSize: "0.85rem" }}>{error}</p>}

            <div className="guest-cart-items">
              {cart.map((entry) => (
                <div key={entry.key} className="guest-cart-row">
                  <div>
                    <strong>{entry.menu_item.name_lo}</strong>
                    {entry.selected_options.length > 0 && (
                      <small style={{ display: "block", color: "#6b7280" }}>
                        + {entry.selected_options.map((o) => o.name_lo).join(", ")}
                      </small>
                    )}
                    {entry.notes && (
                      <small style={{ display: "block", color: "#d97706" }}>
                        ໝາຍເຫດ: {entry.notes}
                      </small>
                    )}
                    <div className="guest-price">{formatLAK(entry.unit_price * entry.quantity)}</div>
                  </div>

                  <div className="guest-qty-stepper">
                    <button type="button" onClick={() => updateCartQty(entry.key, -1)}>
                      <Minus size={14} />
                    </button>
                    <strong>{entry.quantity}</strong>
                    <button type="button" onClick={() => updateCartQty(entry.key, 1)}>
                      <Plus size={14} />
                    </button>
                  </div>
                </div>
              ))}
            </div>

            <div className="guest-sheet-actions">
              <div>
                <small>ຍອດລວມຮອບນີ້</small>
                <div style={{ fontSize: "1.15rem", fontWeight: 800 }}>{formatLAK(cartTotal)}</div>
              </div>
              <button
                type="button"
                className="guest-primary-btn"
                disabled={submitting}
                onClick={handleSubmitOrder}
              >
                <Send size={16} /> {submitting ? "ກຳລັງສົ່ງ..." : "ຢືນຢັນສັ່ງອາຫານ"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Ordered Items & Live Kitchen Status Modal */}
      {billModalOpen && orderStatus?.has_active_order && (
        <div className="guest-modal-backdrop" onClick={() => setBillModalOpen(false)}>
          <div className="guest-sheet" onClick={(e) => e.stopPropagation()}>
            <div className="guest-sheet-header">
              <div>
                <h3>ອໍເດີໂຕະ {menuData.table_number}</h3>
                <small style={{ color: "#6b7280" }}>ເລກບິນ: {orderStatus.order_number}</small>
              </div>
              <button type="button" className="icon-button" onClick={() => setBillModalOpen(false)}>
                <X size={20} />
              </button>
            </div>

            <div className="guest-cart-items">
              {orderStatus.items.map((it) => {
                const st = kitchenStatusLabel(it.kitchen_status);
                return (
                  <div key={it.id} className="guest-cart-row">
                    <div>
                      <strong>
                        {it.name_lo} × {it.quantity}
                      </strong>
                      {it.notes && (
                        <small style={{ display: "block", color: "#6b7280" }}>{it.notes}</small>
                      )}
                      <span
                        style={{
                          display: "inline-flex",
                          alignItems: "center",
                          gap: 4,
                          fontSize: "0.78rem",
                          color: st.color,
                          fontWeight: 600,
                          marginTop: 2,
                        }}
                      >
                        {it.kitchen_status === "preparing" ? <ChefHat size={13} /> : <Clock size={13} />}
                        {st.text}
                      </span>
                    </div>
                    <strong>{formatLAK(it.line_subtotal)}</strong>
                  </div>
                );
              })}
            </div>

            <div style={{ borderTop: "1px solid #e5e7eb", paddingTop: "0.75rem", marginTop: "0.5rem" }}>
              <div style={{ display: "flex", justifyContent: "space-between", fontWeight: 800, fontSize: "1.1rem" }}>
                <span>ຍອດລວມທັງໝົດ</span>
                <span>{formatLAK(orderStatus.grand_total)}</span>
              </div>
              <p style={{ margin: "0.4rem 0 0", fontSize: "0.8rem", color: "#6b7280" }}>
                * ເມື່ອຮັບປະທານອາຫານແລ້ວ ສາມາດແຈ້ງພະນັກງານເພື່ອຊຳລະເງິນໄດ້ເລີຍ
              </p>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}