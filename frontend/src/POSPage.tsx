import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  Banknote,
  Bell,
  Check,
  ChevronDown,
  Clock3,
  CreditCard,
  Minus,
  Pencil,
  Plus,
  Printer,
  QrCode,
  Search,
  Send,
  ShoppingBag,
  Trash2,
  Utensils,
  X,
} from "lucide-react";
import { API_URL, api } from "./api";

type Branch = {
  id: string;
  name: string;
  code: string;
  tax_rate: string;
  service_charge_rate: string;
};
type Category = { id: string; name_lo: string; name_en: string; is_active: boolean; sort_order: number };
type ModifierOption = {
  id: string;
  name_lo: string;
  name_en: string;
  price_delta: string;
  is_available: boolean;
};
type ModifierGroup = {
  id: string;
  name_lo: string;
  name_en: string;
  min_selection: number;
  max_selection: number;
  is_active: boolean;
  options: ModifierOption[];
};
type MenuItem = {
  id: string;
  category_id: string;
  name_lo: string;
  name_en: string;
  description_lo: string | null;
  image_url: string | null;
  effective_price: string;
  effective_available: boolean;
  modifier_groups: ModifierGroup[];
};
type TableSession = {
  id: string;
  party_size: number;
  customer_name: string | null;
  active_order: { order_number: string; status: string; grand_total: string } | null;
};
type DiningTable = {
  id: string;
  table_number: string;
  capacity: number;
  status: "available" | "occupied" | "reserved" | "cleaning";
  area: { name_lo: string; name_en: string; floor_name_lo: string; floor_name_en: string };
  active_session: TableSession | null;
};
type OrderModifier = {
  modifier_option_id: string | null;
  name_lo_snapshot: string;
  name_en_snapshot: string;
  unit_price: string;
  quantity: number;
};
type OrderLine = {
  id: string;
  menu_item_id: string;
  replaces_item_id: string | null;
  name_lo_snapshot: string;
  name_en_snapshot: string;
  unit_price: string;
  quantity: number;
  notes: string | null;
  line_subtotal: string;
  item_discount_amount: string;
  is_active: boolean;
  modifiers: OrderModifier[];
};
type StatusHistory = {
  from_status: string | null;
  to_status: string;
  reason: string | null;
  created_at: string;
};
type Order = {
  id: string;
  branch_id: string;
  table_session_id: string | null;
  order_number: string;
  order_type: "dine_in" | "takeaway" | "delivery";
  status: string;
  payment_status: string;
  is_held: boolean;
  customer_name: string | null;
  customer_phone: string | null;
  pickup_notes: string | null;
  delivery_address: string | null;
  delivery_instructions: string | null;
  subtotal: string;
  item_discount_total: string;
  order_discount: string;
  service_charge: string;
  tax_amount: string;
  delivery_fee: string;
  grand_total: string;
  items: OrderLine[];
  status_history: StatusHistory[];
};
type KitchenNotification = {
  id: string;
  branch_id: string;
  order_id: string | null;
  kind: string;
  message: string;
  created_at: string;
};
type CartLine = {
  key: string;
  menu_item_id: string;
  quantity: number;
  modifier_options: { modifier_option_id: string; quantity: number }[];
  notes: string;
  item_discount_amount: string;
  order_item_id?: string;
  unit_price_snapshot?: string;
  name_lo_snapshot?: string;
  modifier_snapshots?: OrderModifier[];
};
type PaymentMethod = "CASH" | "QR_TRANSFER" | "CARD";
type OrderPaymentOut = {
  id: string;
  order_id: string;
  order_number: string;
  payment_method: PaymentMethod;
  amount_due: string;
  amount_received: string;
  change_amount: string;
  reference_no: string | null;
  paid_at: string;
};
type OrderBillOut = {
  id: string;
  bill_number: string;
  status: string;
  subtotal: string;
  total: string;
};
type ModalState =
  | { kind: "modifier"; item: MenuItem; lineKey: string | null }
  | { kind: "orders" }
  | { kind: "details"; order: Order }
  | { kind: "cancel"; order: Order }
  | { kind: "clear" }
  | { kind: "pay"; order: Order }
  | { kind: "receipt"; order: Order; payment: OrderPaymentOut; tableLabel: string }
  | null;

const ORDER_TYPE_LABEL: Record<Order["order_type"], string> = {
  dine_in: "ກິນຢູ່ຮ້ານ",
  takeaway: "ຮັບກັບບ້ານ",
  delivery: "ຈັດສົ່ງ",
};
const STATUS_LABEL: Record<string, string> = {
  draft: "ຮ່າງ",
  confirmed: "ຢືນຢັນແລ້ວ",
  sent_to_kitchen: "ສົ່ງເຂົ້າຄົວ",
  preparing: "ກຳລັງປຸງ",
  ready: "ພ້ອມແລ້ວ",
  served: "ເສີບແລ້ວ",
  completed: "ສຳເລັດ",
  cancelled: "ຍົກເລີກ",
};
const NEXT_STATUS: Record<string, string> = {
  draft: "confirmed",
  sent_to_kitchen: "preparing",
  preparing: "ready",
  ready: "served",
  served: "completed",
};
const emptyBranch: Branch = {
  id: "",
  name: "",
  code: "",
  tax_rate: "0",
  service_charge_rate: "0",
};

function messageOf(error: unknown) {
  return error instanceof Error ? error.message : "ມີຂໍ້ຜິດພາດ";
}

function parseCents(value: string | number | undefined): bigint {
  const raw = String(value ?? "0").trim().replace(/,/g, "");
  const match = /^(-?)(\d+)(?:\.(\d*))?$/.exec(raw);
  if (!match) return 0n;
  const fraction = (match[3] ?? "").padEnd(2, "0").slice(0, 2);
  const amount = BigInt(match[2]) * 100n + BigInt(fraction || "0");
  return match[1] === "-" ? -amount : amount;
}

function calculatePercent(amountCents: bigint, rate: string) {
  const rateBasisPoints = parseCents(rate);
  const product = amountCents * rateBasisPoints;
  return (product + (product >= 0n ? 5000n : -5000n)) / 10000n;
}

function formatCents(cents: bigint) {
  const sign = cents < 0n ? "-" : "";
  const absolute = cents < 0n ? -cents : cents;
  const whole = (absolute / 100n).toString();
  const grouped = new Intl.NumberFormat("lo-LA").format(Number(whole));
  return `${sign}${grouped}.${(absolute % 100n).toString().padStart(2, "0")} ₭`;
}

function imageSource(path: string | null) {
  if (!path) return undefined;
  return path.startsWith("/") ? `${API_URL}${path}` : path;
}

function formatTime(value: string) {
  return new Intl.DateTimeFormat("lo-LA", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Asia/Vientiane",
  }).format(new Date(value));
}

export default function POSPage() {
  const [branches, setBranches] = useState<Branch[]>([]);
  const [branchId, setBranchId] = useState("");
  const [categories, setCategories] = useState<Category[]>([]);
  const [items, setItems] = useState<MenuItem[]>([]);
  const [tables, setTables] = useState<DiningTable[]>([]);
  const [orders, setOrders] = useState<Order[]>([]);
  const [kitchenNotifications, setKitchenNotifications] = useState<KitchenNotification[]>([]);
  const [selectedCategory, setSelectedCategory] = useState("");
  const [search, setSearch] = useState("");
  const [orderType, setOrderType] = useState<Order["order_type"]>("dine_in");
  const [tableId, setTableId] = useState("");
  const [partySize, setPartySize] = useState("2");
  const [customerName, setCustomerName] = useState("");
  const [customerPhone, setCustomerPhone] = useState("");
  const [pickupNotes, setPickupNotes] = useState("");
  const [deliveryAddress, setDeliveryAddress] = useState("");
  const [deliveryInstructions, setDeliveryInstructions] = useState("");
  const [deliveryFee, setDeliveryFee] = useState("0");
  const [orderDiscount, setOrderDiscount] = useState("0");
  const [cart, setCart] = useState<CartLine[]>([]);
  const [currentOrder, setCurrentOrder] = useState<Order | null>(null);
  const [modal, setModal] = useState<ModalState>(null);
  const [modifierSelections, setModifierSelections] = useState<
    { modifier_option_id: string; quantity: number }[]
  >([]);
  const [modifierNotes, setModifierNotes] = useState("");
  const [modifierDiscount, setModifierDiscount] = useState("0");
  const [cancelReason, setCancelReason] = useState("");
  const [clearReason, setClearReason] = useState("");
  const [paymentMethod, setPaymentMethod] = useState<PaymentMethod>("CASH");
  const [amountReceived, setAmountReceived] = useState("");
  const [paymentReference, setPaymentReference] = useState("");
  const [fundsVerified, setFundsVerified] = useState(false);
  const [closeTableSession, setCloseTableSession] = useState(true);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const idempotencyKey = useRef("");

  const branch = branches.find((entry) => entry.id === branchId) ?? emptyBranch;
  const selectedTable = tables.find((table) => table.id === tableId) ?? null;

  async function loadOrders(id: string) {
    const result = await api<Order[]>(
      `/api/orders?branch_id=${encodeURIComponent(id)}&include_closed=false&include_held=true`,
    );
    setOrders(result);
  }

  async function loadBranchData(id: string) {
    if (!id) return;
    setLoading(true);
    setError("");
    try {
      const [nextItems, nextTables, nextOrders] = await Promise.all([
        api<MenuItem[]>(`/api/menu/items?branch_id=${encodeURIComponent(id)}`),
        api<DiningTable[]>(`/api/tables?branch_id=${encodeURIComponent(id)}&include_inactive=false`),
        api<Order[]>(`/api/orders?branch_id=${encodeURIComponent(id)}&include_closed=false&include_held=true`),
      ]);
      setItems(nextItems);
      setTables(nextTables);
      setOrders(nextOrders);
      setTableId((current) => current || nextTables.find((table) => table.status === "available")?.id || "");
    } catch (loadError) {
      setError(messageOf(loadError));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let active = true;
    async function initialize() {
      setLoading(true);
      try {
        const [nextBranches, nextCategories] = await Promise.all([
          api<Branch[]>("/api/orders/branches"),
          api<Category[]>("/api/menu/categories"),
        ]);
        if (!active) return;
        setBranches(nextBranches);
        setCategories(nextCategories.filter((category) => category.is_active));
        if (nextBranches.length > 0) setBranchId(nextBranches[0].id);
      } catch (loadError) {
        if (active) setError(messageOf(loadError));
      } finally {
        if (active) setLoading(false);
      }
    }
    void initialize();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    void loadBranchData(branchId);
  }, [branchId]);

  useEffect(() => {
    if (!branchId) return;
    let active = true;
    const refresh = async () => {
      try {
        const result = await api<KitchenNotification[]>(
          `/api/kitchen/notifications?branch_id=${encodeURIComponent(branchId)}&unread_only=true`,
        );
        if (active) setKitchenNotifications(result);
      } catch (notificationError) {
        if (active) setError(messageOf(notificationError));
      }
    };
    void refresh();
    const timer = setInterval(() => void refresh(), 30000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [branchId]);

  async function markKitchenNotificationRead(notification: KitchenNotification) {
    try {
      await api<KitchenNotification>(`/api/kitchen/notifications/${notification.id}/read`, {
        method: "POST",
      });
      setKitchenNotifications((current) => current.filter((entry) => entry.id !== notification.id));
    } catch (notificationError) {
      setError(messageOf(notificationError));
    }
  }

  const filteredItems = useMemo(() => {
    const term = search.trim().toLocaleLowerCase();
    return items.filter((item) => {
      if (selectedCategory && item.category_id !== selectedCategory) return false;
      if (!term) return true;
      return `${item.name_lo} ${item.name_en} ${item.description_lo ?? ""}`
        .toLocaleLowerCase()
        .includes(term);
    });
  }, [items, search, selectedCategory]);

  const totals = useMemo(() => {
    const subtotal = cart.reduce((sum, line) => {
      const item = items.find((entry) => entry.id === line.menu_item_id);
      if (!item) return sum;
      const modifiers = line.modifier_options.reduce((modifierSum, option) => {
        const modifier = item.modifier_groups
          .flatMap((group) => group.options)
          .find((entry) => entry.id === option.modifier_option_id);
        const snapshot = line.modifier_snapshots?.find(
          (entry) => entry.modifier_option_id === option.modifier_option_id,
        );
        const price = snapshot?.unit_price ?? modifier?.price_delta;
        return modifier || snapshot
          ? modifierSum + parseCents(price) * BigInt(option.quantity)
          : modifierSum;
      }, 0n);
      return sum + (parseCents(line.unit_price_snapshot ?? item.effective_price) + modifiers) * BigInt(line.quantity);
    }, 0n);
    const itemDiscount = cart.reduce((sum, line) => sum + parseCents(line.item_discount_amount), 0n);
    const discounted = subtotal - itemDiscount - parseCents(orderDiscount);
    const serviceCharge = calculatePercent(discounted > 0n ? discounted : 0n, branch.service_charge_rate);
    const tax = calculatePercent(
      (discounted > 0n ? discounted : 0n) + serviceCharge,
      branch.tax_rate,
    );
    const fee = orderType === "delivery" ? parseCents(deliveryFee) : 0n;
    return {
      subtotal,
      itemDiscount,
      serviceCharge,
      tax,
      fee,
      grandTotal: (discounted > 0n ? discounted : 0n) + serviceCharge + tax + fee,
    };
  }, [branch.service_charge_rate, branch.tax_rate, cart, deliveryFee, items, orderDiscount, orderType]);

  function resetCurrentOrder() {
    setCurrentOrder(null);
    setCart([]);
    setOrderType("dine_in");
    setCustomerName("");
    setCustomerPhone("");
    setPickupNotes("");
    setDeliveryAddress("");
    setDeliveryInstructions("");
    setDeliveryFee("0");
    setOrderDiscount("0");
    setPartySize("2");
    setTableId(tables.find((table) => table.status === "available")?.id ?? "");
    idempotencyKey.current = "";
    setNotice("");
  }

  function addToCart(item: MenuItem) {
    if (!item.effective_available) return;
    const groups = item.modifier_groups.filter((group) => group.is_active);
    if (groups.length > 0) {
      setModifierSelections([]);
      setModifierNotes("");
      setModifierDiscount("0");
      setModal({ kind: "modifier", item, lineKey: null });
      return;
    }
    setCart((lines) => [
      ...lines,
      {
        key: crypto.randomUUID(),
        menu_item_id: item.id,
        quantity: 1,
        modifier_options: [],
        notes: "",
        item_discount_amount: "0",
      },
    ]);
  }

  function editCartLine(line: CartLine) {
    const item = items.find((entry) => entry.id === line.menu_item_id);
    if (!item) {
      setError("ເມນູນີ້ບໍ່ພົບໃນສາຂາປັດຈຸບັນ");
      return;
    }
    setModifierSelections(line.modifier_options.map((option) => ({ ...option })));
    setModifierNotes(line.notes);
    setModifierDiscount(line.item_discount_amount);
    setModal({ kind: "modifier", item, lineKey: line.key });
  }

  function saveModifierModal(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (modal?.kind !== "modifier") return;
    const missing = modal.item.modifier_groups.find((group) => {
      if (!group.is_active) return false;
      const count = modifierSelections.filter((entry) =>
        group.options.some((option) => option.id === entry.modifier_option_id),
      ).length;
      return count < group.min_selection || count > group.max_selection;
    });
    if (missing) {
      setError(`ເລືອກ ${missing.name_lo} ລະຫວ່າງ ${missing.min_selection} ຫາ ${missing.max_selection} ລາຍການ`);
      return;
    }
    setError("");
    if (modal.lineKey) {
      setCart((lines) =>
        lines.map((line) =>
          line.key === modal.lineKey
            ? {
                ...line,
                modifier_options: modifierSelections,
                notes: modifierNotes.trim(),
                item_discount_amount: modifierDiscount || "0",
              }
            : line,
        ),
      );
    } else {
      setCart((lines) => [
        ...lines,
        {
          key: crypto.randomUUID(),
          menu_item_id: modal.item.id,
          quantity: 1,
          modifier_options: modifierSelections,
          notes: modifierNotes.trim(),
          item_discount_amount: modifierDiscount || "0",
        },
      ]);
    }
    setModal(null);
  }

  function changeModifier(optionId: string, checked: boolean, group: ModifierGroup) {
    setModifierSelections((selected) => {
      if (!checked) return selected.filter((entry) => entry.modifier_option_id !== optionId);
      const selectedInGroup = selected.filter((entry) =>
        group.options.some((option) => option.id === entry.modifier_option_id),
      );
      if (selectedInGroup.length >= group.max_selection) return selected;
      return [...selected, { modifier_option_id: optionId, quantity: 1 }];
    });
  }

  function setLineQuantity(key: string, delta: number) {
    setCart((lines) =>
      lines
        .map((line) =>
          line.key === key ? { ...line, quantity: Math.max(1, line.quantity + delta) } : line,
        ),
    );
  }

  function setOrderFromResponse(order: Order) {
    const activeLines = order.items.filter((line) => line.is_active);
    const usedIds = new Set<string>();
    const nextCart = cart.map((line) => {
      let match = line.order_item_id
        ? activeLines.find(
            (entry) => entry.id === line.order_item_id || entry.replaces_item_id === line.order_item_id,
          )
        : undefined;
      if (!match) {
        match = activeLines.find(
          (entry) => entry.menu_item_id === line.menu_item_id && !usedIds.has(entry.id),
        );
      }
      if (match) usedIds.add(match.id);
      return {
        ...line,
        order_item_id: match?.id,
        unit_price_snapshot: match?.unit_price,
        name_lo_snapshot: match?.name_lo_snapshot,
        modifier_snapshots: match?.modifiers,
      };
    });
    setCart(nextCart);
    setCurrentOrder(order);
    setOrderDiscount(order.order_discount);
    setDeliveryFee(order.delivery_fee);
    setCustomerName(order.customer_name ?? "");
    setCustomerPhone(order.customer_phone ?? "");
    setPickupNotes(order.pickup_notes ?? "");
    setDeliveryAddress(order.delivery_address ?? "");
    setDeliveryInstructions(order.delivery_instructions ?? "");
    setOrderType(order.order_type);
    const attachedTable = tables.find((table) => table.active_session?.id === order.table_session_id);
    if (attachedTable) {
      setTableId(attachedTable.id);
      setPartySize(String(attachedTable.active_session?.party_size ?? 2));
    }
  }

  function buildPayload() {
    if (!branchId) throw new Error("ເລືອກສາຂາກ່ອນ");
    if (cart.length === 0) throw new Error("ເພີ່ມລາຍການອາຫານກ່ອນ");
    if (orderType === "dine_in" && !selectedTable) throw new Error("ເລືອກໂຕະກ່ອນ");
    if (orderType === "delivery" && (!customerName.trim() || !customerPhone.trim() || !deliveryAddress.trim())) {
      throw new Error("ກະລຸນາປ້ອນຊື່, ເບີໂທ ແລະທີ່ຢູ່ຈັດສົ່ງ");
    }
    const payload: Record<string, unknown> = {
      branch_id: branchId,
      order_type: orderType,
      items: cart.map((line) => ({
        ...(line.order_item_id ? { order_item_id: line.order_item_id } : {}),
        menu_item_id: line.menu_item_id,
        quantity: line.quantity,
        modifier_options: line.modifier_options,
        notes: line.notes || null,
        item_discount_amount: line.item_discount_amount || "0",
      })),
      order_discount: orderDiscount || "0",
    };
    if (orderType === "dine_in" && selectedTable) {
      payload.table_id = selectedTable.id;
      if (selectedTable.active_session && selectedTable.status === "occupied") {
        payload.table_session_id = selectedTable.active_session.id;
      } else {
        payload.party_size = Number(partySize);
      }
    } else if (orderType === "takeaway") {
      payload.customer_name = customerName.trim() || null;
      payload.customer_phone = customerPhone.trim() || null;
      payload.pickup_notes = pickupNotes.trim() || null;
    } else if (orderType === "delivery") {
      payload.customer_name = customerName.trim();
      payload.customer_phone = customerPhone.trim();
      payload.delivery_address = deliveryAddress.trim();
      payload.delivery_instructions = deliveryInstructions.trim() || null;
      payload.delivery_fee = deliveryFee || "0";
    }
    return payload;
  }

  async function saveOrder(): Promise<Order> {
    setError("");
    const payload = buildPayload();
    if (currentOrder && currentOrder.status !== "completed" && currentOrder.status !== "cancelled") {
      const updated = await api<Order>(`/api/orders/${currentOrder.id}`, {
        method: "PUT",
        body: JSON.stringify({ ...payload, edit_reason: "Updated from POS" }),
      });
      setOrderFromResponse(updated);
      return updated;
    }
    if (!idempotencyKey.current) idempotencyKey.current = crypto.randomUUID();
    const created = await api<Order>("/api/orders", {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey.current },
      body: JSON.stringify(payload),
    });
    setOrderFromResponse(created);
    return created;
  }

  async function handleSave() {
    setSaving(true);
    setNotice("");
    try {
      const saved = await saveOrder();
      setNotice(`ບັນທຶກອໍເດີ ${saved.order_number} ແລ້ວ`);
      await loadBranchData(branchId);
    } catch (saveError) {
      setError(messageOf(saveError));
    } finally {
      setSaving(false);
    }
  }

  async function handleHold() {
    setSaving(true);
    setNotice("");
    try {
      const saved = await saveOrder();
      const held = await api<Order>(`/api/orders/${saved.id}/hold`, {
        method: "POST",
        body: JSON.stringify({ reason: "Held from POS" }),
      });
      setCurrentOrder(held);
      setNotice(`ພັກອໍເດີ ${held.order_number} ແລ້ວ`);
      resetCurrentOrder();
      await loadBranchData(branchId);
    } catch (saveError) {
      setError(messageOf(saveError));
    } finally {
      setSaving(false);
    }
  }

  async function handleSendToKitchen() {
    setSaving(true);
    setNotice("");
    try {
      const saved = await saveOrder();
      await api<unknown>(`/api/orders/${saved.id}/send-to-kitchen`, {
        method: "POST",
      });
      const updated = await api<Order>(`/api/orders/${saved.id}`);
      setCurrentOrder(updated);
      setNotice(`ສົ່ງອໍເດີ ${saved.order_number} ເຂົ້າຄົວແລ້ວ`);
      await loadBranchData(branchId);
    } catch (saveError) {
      setError(messageOf(saveError));
    } finally {
      setSaving(false);
    }
  }

  async function openOrder(order: Order) {
    setError("");
    try {
      let selected = order;
      if (order.is_held) {
        selected = await api<Order>(`/api/orders/${order.id}/resume`, { method: "POST" });
      } else {
        selected = await api<Order>(`/api/orders/${order.id}`);
      }
      const activeLines = selected.items.filter((line) => line.is_active);
      setCurrentOrder(selected);
      setCart(
        activeLines.map((line) => ({
          key: crypto.randomUUID(),
          order_item_id: line.id,
          menu_item_id: line.menu_item_id,
          quantity: line.quantity,
          unit_price_snapshot: line.unit_price,
          name_lo_snapshot: line.name_lo_snapshot,
          modifier_snapshots: line.modifiers,
          modifier_options: line.modifiers.flatMap((modifier) =>
            modifier.modifier_option_id
              ? [{ modifier_option_id: modifier.modifier_option_id, quantity: modifier.quantity }]
              : [],
          ),
          notes: line.notes ?? "",
          item_discount_amount: line.item_discount_amount,
        })),
      );
      setOrderDiscount(selected.order_discount);
      setDeliveryFee(selected.delivery_fee);
      setCustomerName(selected.customer_name ?? "");
      setCustomerPhone(selected.customer_phone ?? "");
      setPickupNotes(selected.pickup_notes ?? "");
      setDeliveryAddress(selected.delivery_address ?? "");
      setDeliveryInstructions(selected.delivery_instructions ?? "");
      setOrderType(selected.order_type);
      const attachedTable = tables.find((table) => table.active_session?.id === selected.table_session_id);
      if (attachedTable) {
        setTableId(attachedTable.id);
        setPartySize(String(attachedTable.active_session?.party_size ?? 2));
      }
      setModal(null);
      await loadOrders(branchId);
      setNotice(`ເປີດອໍເດີ ${selected.order_number} ແລ້ວ`);
    } catch (openError) {
      setError(messageOf(openError));
    }
  }

  async function cancelOrder() {
    if (modal?.kind !== "cancel") return;
    setSaving(true);
    try {
      await api<Order>(`/api/orders/${modal.order.id}/cancel`, {
        method: "POST",
        body: JSON.stringify({ reason: cancelReason }),
      });
      if (currentOrder?.id === modal.order.id) resetCurrentOrder();
      setModal(null);
      setCancelReason("");
      setNotice(`ຍົກເລີກອໍເດີ ${modal.order.order_number} ແລ້ວ`);
      await loadBranchData(branchId);
    } catch (cancelError) {
      setError(messageOf(cancelError));
    } finally {
      setSaving(false);
    }
  }

  async function advanceOrder(order: Order) {
    const nextStatus = NEXT_STATUS[order.status];
    if (!nextStatus) return;
    setSaving(true);
    try {
      const updated = await api<Order>(`/api/orders/${order.id}/status`, {
        method: "POST",
        body: JSON.stringify({ status: nextStatus }),
      });
      setModal({ kind: "details", order: updated });
      if (currentOrder?.id === order.id) setCurrentOrder(updated);
      await loadOrders(branchId);
    } catch (statusError) {
      setError(messageOf(statusError));
    } finally {
      setSaving(false);
    }
  }

  async function clearOrder() {
    if (currentOrder) {
      setSaving(true);
      try {
        await api<Order>(`/api/orders/${currentOrder.id}/cancel`, {
          method: "POST",
          body: JSON.stringify({ reason: clearReason }),
        });
      } catch (clearError) {
        setError(messageOf(clearError));
        setSaving(false);
        return;
      }
      setSaving(false);
    }
    resetCurrentOrder();
    setModal(null);
    setClearReason("");
    setNotice("ລ້າງອໍເດີແລ້ວ");
    await loadBranchData(branchId);
  }

  function openPaymentModal(targetOrder?: Order) {
    const orderToPay = targetOrder ?? currentOrder;
    if (!orderToPay) return;
    setError("");
    setPaymentMethod("CASH");
    setAmountReceived(String(orderToPay.grand_total).replace(/,/g, ""));
    setPaymentReference("");
    setFundsVerified(false);
    setCloseTableSession(orderToPay.order_type === "dine_in");
    setModal({ kind: "pay", order: orderToPay });
  }

  async function splitCurrentOrder() {
    if (!currentOrder) return;
    const activeLines = currentOrder.items.filter((line) => line.is_active);
    if (activeLines.length < 2) {
      setError("ຕ້ອງມີຢ່າງໜ້ອຍ 2 ລາຍການເພື່ອແບ່ງບິນ");
      return;
    }
    const firstBill = activeLines
      .filter((_, index) => index % 2 === 0)
      .map((line) => ({ order_item_id: line.id, quantity: line.quantity }));
    const secondBill = activeLines
      .filter((_, index) => index % 2 === 1)
      .map((line) => ({ order_item_id: line.id, quantity: line.quantity }));
    if (!firstBill.length || !secondBill.length) return;

    setSaving(true);
    setError("");
    try {
      await api<{ order_id: string; bills: { id: string; bill_number: string; total: string }[] }>(
        `/api/pos/orders/${currentOrder.id}/bills/split`,
        {
          method: "POST",
          body: JSON.stringify({ bills: [firstBill, secondBill] }),
        },
      );
      setNotice("ແບ່ງບິນສຳເລັດແລ້ວ");
      await loadBranchData(branchId);
    } catch (splitError) {
      setError(messageOf(splitError));
    } finally {
      setSaving(false);
    }
  }

  async function mergeCurrentBills() {
    if (!currentOrder) return;
    setSaving(true);
    setError("");
    try {
      const bills = await api<OrderBillOut[]>(`/api/pos/orders/${currentOrder.id}/bills`);
      const openBills = bills.filter((bill) => bill.status === "open");
      if (openBills.length < 2) {
        setError("ຍັງບໍ່ມີຫຼາຍກວ່າ 1 ບິນທີ່ສາມາດລວມໄດ້");
        return;
      }
      await api(`/api/pos/orders/${currentOrder.id}/bills/merge`, {
        method: "POST",
        body: JSON.stringify({
          target_bill_id: openBills[0].id,
          source_bill_ids: openBills.slice(1).map((bill) => bill.id),
        }),
      });
      setNotice("ລວມບິນສຳເລັດແລ້ວ");
    } catch (mergeError) {
      setError(messageOf(mergeError));
    } finally {
      setSaving(false);
    }
  }

  async function submitPayment(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (modal?.kind !== "pay") return;
    const dueCents = parseCents(modal.order.grand_total);
    const receivedCents =
      paymentMethod === "CASH" ? parseCents(amountReceived) : dueCents;

    if (paymentMethod !== "CASH" && (!fundsVerified || !paymentReference.trim())) {
      setError("ກະລຸນາກວດສອບຍອດເງິນຈາກທະນາຄານ/ເຄື່ອງຮັບບັດ, ປ້ອນເລກອ້າງອີງ ແລະຢືນຢັນກ່ອນ");
      return;
    }
    if (paymentMethod === "CASH" && receivedCents < dueCents) {
      setError("ຈຳນວນເງິນທີ່ຮັບມາໜ້ອຍກວ່າຍອດທີ່ຕ້ອງຊຳລະ");
      return;
    }

    setSaving(true);
    setError("");
    try {
      let payment: OrderPaymentOut;
      if (paymentMethod === "CASH") {
        payment = await api<OrderPaymentOut>(`/api/orders/${modal.order.id}/pay`, {
          method: "POST",
          body: JSON.stringify({
            payment_method: paymentMethod,
            amount_received: (Number(receivedCents) / 100).toFixed(2),
            reference_no: null,
            close_table_session:
              modal.order.order_type === "dine_in" ? closeTableSession : false,
          }),
        });
      } else {
        const intentKey = `pos-${modal.order.id}-${crypto.randomUUID()}`;
        const intent = await api<{ id: string; status: string; payment_method: PaymentMethod }>(
          `/api/pos/orders/${modal.order.id}/payment-intents`,
          {
            method: "POST",
            headers: { "Idempotency-Key": intentKey },
            body: JSON.stringify({
              payment_method: paymentMethod,
              amount_due: String(modal.order.grand_total).replace(/,/g, ""),
              reference_no: paymentReference.trim() || null,
            }),
          },
        );
        payment = await api<OrderPaymentOut>(
          `/api/pos/orders/${modal.order.id}/payment-intents/${intent.id}/confirm`,
          {
            method: "POST",
            body: JSON.stringify({
              reference_no: paymentReference.trim(),
              funds_verified: true,
              close_table_session:
                modal.order.order_type === "dine_in" ? closeTableSession : false,
            }),
          },
        );
      }

      const paidOrder = await api<Order>(`/api/orders/${modal.order.id}`);
      const attachedTable = tables.find(
        (table) => table.active_session?.id === modal.order.table_session_id,
      );
      const tableLabel = attachedTable ? `ໂຕະ ${attachedTable.table_number}` : "";

      if (currentOrder?.id === modal.order.id) {
        resetCurrentOrder();
      }
      setModal({
        kind: "receipt",
        order: paidOrder,
        payment,
        tableLabel,
      });
      setNotice(`ຊຳລະເງິນອໍເດີ ${paidOrder.order_number} ສຳເລັດແລ້ວ`);
      await loadBranchData(branchId);
    } catch (payError) {
      setError(messageOf(payError));
    } finally {
      setSaving(false);
    }
  }

  function toggleOrderType(nextType: Order["order_type"]) {
    setOrderType(nextType);
    setError("");
    if (nextType === "delivery") setTableId("");
    if (nextType === "dine_in") {
      setTableId(tables.find((table) => table.status === "available")?.id ?? "");
    }
  }

  const availableTables = tables.filter(
    (table) => table.status === "available" || table.status === "occupied",
  );
  const usableOrders = orders.filter((order) => order.status !== "cancelled" && order.status !== "completed");
  const orderCanBeEdited =
    !currentOrder ||
    (["draft", "confirmed", "sent_to_kitchen", "preparing"].includes(currentOrder.status) &&
      !currentOrder.is_held);
  const detailsNextStatus = modal?.kind === "details" ? NEXT_STATUS[modal.order.status] : undefined;

  return (
    <main className="pos-page">
      <div className="pos-heading">
        <div>
          <span className="eyebrow">ລະບົບຂາຍໜ້າຮ້ານ</span>
          <h2>ຮັບອໍເດີ</h2>
        </div>
        <div className="pos-top-controls">
          <label className="pos-select-field">
            ສາຂາ
            <span className="pos-select-wrap">
              <select value={branchId} onChange={(event) => setBranchId(event.target.value)} disabled={Boolean(currentOrder) || cart.length > 0}>
                {branches.map((entry) => (
                  <option value={entry.id} key={entry.id}>{entry.name} ({entry.code})</option>
                ))}
              </select>
              <ChevronDown size={16} />
            </span>
          </label>
          <button className="secondary-button" onClick={() => setModal({ kind: "orders" })} disabled={!branchId}>
            <Clock3 size={17} /> ອໍເດີຄ້າງ <span className="pos-order-count">{usableOrders.length}</span>
          </button>
        </div>
      </div>

      {error && (
        <div className="menu-alert error-alert" role="alert">
          <span><AlertCircle size={16} /> {error}</span>
          <button onClick={() => setError("")} aria-label="ປິດ"><X size={17} /></button>
        </div>
      )}
      {notice && (
        <div className="menu-alert success-alert" role="status">
          <span><Check size={16} /> {notice}</span>
          <button onClick={() => setNotice("")} aria-label="ປິດ"><X size={17} /></button>
        </div>
      )}
      {kitchenNotifications.length > 0 && (
        <section className="pos-kitchen-notifications" aria-live="polite">
          <div className="pos-kitchen-notification-heading">
            <Bell size={18} />
            <strong>ແຈ້ງເຕືອນຈາກຄົວ</strong>
            <span>{kitchenNotifications.length}</span>
          </div>
          {kitchenNotifications.slice(0, 4).map((notification) => (
            <div className={`pos-kitchen-notification ${notification.kind}`} key={notification.id}>
              <span>{notification.message}</span>
              <button onClick={() => void markKitchenNotificationRead(notification)} aria-label="ອ່ານແລ້ວ">
                <Check size={16} />
              </button>
            </div>
          ))}
        </section>
      )}

      <div className="pos-workspace">
        <section className="pos-menu-panel">
          <div className="pos-order-selectors">
            <div className="pos-type-buttons" role="group" aria-label="ປະເພດອໍເດີ">
              {(["dine_in", "takeaway", "delivery"] as const).map((type) => (
                <button
                  type="button"
                  className={orderType === type ? "selected" : ""}
                  key={type}
                  onClick={() => toggleOrderType(type)}
                  disabled={Boolean(currentOrder) || !orderCanBeEdited || saving}
                >
                  {ORDER_TYPE_LABEL[type]}
                </button>
              ))}
            </div>
            {orderType === "dine_in" && (
              <div className="pos-table-fields">
                <label className="pos-select-field">
                  ເລືອກໂຕະ
                  <span className="pos-select-wrap">
                    <select
                      value={tableId}
                      onChange={(event) => setTableId(event.target.value)}
                      disabled={Boolean(currentOrder) || !orderCanBeEdited || saving}
                    >
                      <option value="">ເລືອກໂຕະທີ່ວ່າງ...</option>
                      {availableTables.map((table) => (
                        <option value={table.id} key={table.id}>
                          {table.status === "occupied" ? "● " : ""}ໂຕະ {table.table_number} · {table.area.name_lo}
                          {table.status === "occupied" ? " (ເພີ່ມອໍເດີ)" : ""}
                        </option>
                      ))}
                    </select>
                    <ChevronDown size={16} />
                  </span>
                </label>
                {selectedTable?.status === "occupied" && selectedTable.active_session ? (
                  <div className="pos-session-hint">
                    <Utensils size={16} />
                    <span>
                      ໂຕະ {selectedTable.table_number} · ລູກຄ້າ {selectedTable.active_session.party_size} ຄົນ
                      {selectedTable.active_session.active_order &&
                        ` · ${selectedTable.active_session.active_order.order_number} · ${formatCents(
                          parseCents(selectedTable.active_session.active_order.grand_total),
                        )}`}
                    </span>
                  </div>
                ) : (
                  <label className="pos-compact-field">
                    ຈຳນວນລູກຄ້າ
                    <input
                      type="number"
                      min="1"
                      max={selectedTable?.capacity ?? 50}
                      value={partySize}
                      onChange={(event) => setPartySize(event.target.value)}
                      disabled={Boolean(currentOrder) || !orderCanBeEdited || saving}
                    />
                  </label>
                )}
              </div>
            )}
            {orderType !== "dine_in" && (
              <div className="pos-customer-fields">
                <label className="pos-compact-field">
                  ຊື່ລູກຄ້າ {orderType === "delivery" && <b>*</b>}
                  <input value={customerName} onChange={(event) => setCustomerName(event.target.value)} disabled={!orderCanBeEdited || saving} />
                </label>
                <label className="pos-compact-field">
                  ເບີໂທ {orderType === "delivery" && <b>*</b>}
                  <input value={customerPhone} onChange={(event) => setCustomerPhone(event.target.value)} disabled={!orderCanBeEdited || saving} inputMode="tel" />
                </label>
                {orderType === "delivery" ? (
                  <>
                    <label className="pos-compact-field pos-wide-field">
                      ທີ່ຢູ່ຈັດສົ່ງ <b>*</b>
                      <input value={deliveryAddress} onChange={(event) => setDeliveryAddress(event.target.value)} disabled={!orderCanBeEdited || saving} />
                    </label>
                    <label className="pos-compact-field">
                      ຄ່າຈັດສົ່ງ (₭)
                      <input type="number" min="0" step="0.01" value={deliveryFee} onChange={(event) => setDeliveryFee(event.target.value)} disabled={!orderCanBeEdited || saving} />
                    </label>
                    <label className="pos-compact-field">
                      ຄຳແນະນຳ
                      <input value={deliveryInstructions} onChange={(event) => setDeliveryInstructions(event.target.value)} disabled={!orderCanBeEdited || saving} />
                    </label>
                  </>
                ) : (
                  <label className="pos-compact-field pos-wide-field">
                    ໝາຍເຫດຮັບອາຫານ
                    <input value={pickupNotes} onChange={(event) => setPickupNotes(event.target.value)} disabled={!orderCanBeEdited || saving} />
                  </label>
                )}
              </div>
            )}
          </div>

          <div className="pos-catalog-toolbar">
            <div>
              <h3>ເມນູອາຫານ</h3>
              <span>{filteredItems.length} ລາຍການ</span>
            </div>
            <label className="pos-search">
              <Search size={17} />
              <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="ຄົ້ນຫາເມນູ..." />
            </label>
          </div>
          <div className="pos-category-bar">
            <button className={!selectedCategory ? "active" : ""} onClick={() => setSelectedCategory("")}>ທັງໝົດ</button>
            {categories.map((category) => (
              <button
                className={selectedCategory === category.id ? "active" : ""}
                onClick={() => setSelectedCategory(category.id)}
                key={category.id}
              >
                {category.name_lo}
              </button>
            ))}
          </div>
          {loading ? (
            <div className="pos-loading">ກຳລັງໂຫຼດ...</div>
          ) : (
            <div className="pos-item-grid">
              {filteredItems.map((item) => (
                <button
                  type="button"
                  className={`pos-item-card ${item.effective_available ? "" : "unavailable"}`}
                  key={item.id}
                  onClick={() => addToCart(item)}
                  disabled={!item.effective_available || !orderCanBeEdited || saving}
                >
                  {item.image_url ? (
                    <img src={imageSource(item.image_url)} alt="" />
                  ) : (
                    <span className="pos-item-placeholder"><ShoppingBag size={25} /></span>
                  )}
                  {!item.effective_available && <span className="pos-unavailable-badge">ໝົດ</span>}
                  <span className="pos-item-copy">
                    <strong>{item.name_lo}</strong>
                    <small>{item.name_en}</small>
                    <b>{formatCents(parseCents(item.effective_price))}</b>
                  </span>
                  {item.effective_available && <span className="pos-add-mark"><Plus size={17} /></span>}
                </button>
              ))}
              {!filteredItems.length && <div className="pos-empty-menu">ບໍ່ພົບເມນູ</div>}
            </div>
          )}
        </section>

        <aside className="pos-cart-panel">
          <header className="pos-cart-header">
            <div>
              <span className="eyebrow">{currentOrder ? currentOrder.order_number : "ອໍເດີໃໝ່"}</span>
              <h3>ລາຍການອໍເດີ</h3>
            </div>
            {currentOrder && (
              <span className={`pos-status-badge ${currentOrder.is_held ? "held" : ""}`}>
                {currentOrder.is_held ? "ພັກໄວ້" : STATUS_LABEL[currentOrder.status] ?? currentOrder.status}
              </span>
            )}
          </header>
          {orderType === "dine_in" && selectedTable && (
            <div className="pos-table-summary">
              <Utensils size={17} />
              <span>ໂຕະ {selectedTable.table_number} · ນັ່ງໄດ້ {selectedTable.capacity} ຄົນ</span>
            </div>
          )}
          <div className="pos-cart-lines">
            {cart.map((line) => {
              const item = items.find((entry) => entry.id === line.menu_item_id);
              const extras = line.modifier_options.reduce((sum, option) => {
                const modifier = item?.modifier_groups.flatMap((group) => group.options).find((entry) => entry.id === option.modifier_option_id);
                const snapshot = line.modifier_snapshots?.find(
                  (entry) => entry.modifier_option_id === option.modifier_option_id,
                );
                const price = snapshot?.unit_price ?? modifier?.price_delta;
                return modifier || snapshot ? sum + parseCents(price) * BigInt(option.quantity) : sum;
              }, 0n);
              const lineTotal = ((item ? parseCents(line.unit_price_snapshot ?? item.effective_price) : 0n) + extras) * BigInt(line.quantity);
              return (
                <article className="pos-cart-line" key={line.key}>
                  <div className="pos-cart-line-main">
                    <div className="pos-cart-line-name">
                      <strong>{line.name_lo_snapshot ?? item?.name_lo ?? "ເມນູ"}</strong>
                      <small>{formatCents(lineTotal)}</small>
                    </div>
                    <div className="pos-line-actions">
                      <button className="icon-button" onClick={() => editCartLine(line)} aria-label="ແກ້ໄຂລາຍການ" disabled={!orderCanBeEdited || saving}>
                        <Pencil size={16} />
                      </button>
                      <button
                        className="icon-button danger-icon"
                        onClick={() => setCart((lines) => lines.filter((entry) => entry.key !== line.key))}
                        aria-label="ລຶບລາຍການ"
                        disabled={!orderCanBeEdited || saving}
                      >
                        <Trash2 size={16} />
                      </button>
                    </div>
                  </div>
                  {line.modifier_options.map((option) => {
                    const selected = item?.modifier_groups.flatMap((group) => group.options).find((entry) => entry.id === option.modifier_option_id);
                    const snapshot = line.modifier_snapshots?.find((entry) => entry.modifier_option_id === option.modifier_option_id);
                    return selected || snapshot ? <div className="pos-cart-extra" key={option.modifier_option_id}>+ {snapshot?.name_lo_snapshot ?? selected?.name_lo} × {option.quantity}</div> : null;
                  })}
                  {line.notes && <div className="pos-cart-note">ໝາຍເຫດ: {line.notes}</div>}
                  {parseCents(line.item_discount_amount) > 0n && (
                    <div className="pos-cart-extra">ສ່ວນຫຼຸດ: −{formatCents(parseCents(line.item_discount_amount))}</div>
                  )}
                  <div className="pos-quantity-control">
                    <button onClick={() => setLineQuantity(line.key, -1)} aria-label="ຫຼຸດຈຳນວນ" disabled={!orderCanBeEdited || saving}><Minus size={15} /></button>
                    <strong>{line.quantity}</strong>
                    <button onClick={() => setLineQuantity(line.key, 1)} aria-label="ເພີ່ມຈຳນວນ" disabled={!orderCanBeEdited || saving}><Plus size={15} /></button>
                    <span>{item ? formatCents(parseCents(line.unit_price_snapshot ?? item.effective_price) + extras) : ""} / ລາຍການ</span>
                  </div>
                </article>
              );
            })}
            {!cart.length && <div className="pos-cart-empty"><ShoppingBag size={30} /><span>ເລືອກອາຫານຈາກເມນູເພື່ອເລີ່ມ</span></div>}
          </div>
          <div className="pos-totals">
            <div><span>ລວມລາຍການ</span><strong>{formatCents(totals.subtotal)}</strong></div>
            <label className="pos-discount-field"><span>ສ່ວນຫຼຸດອໍເດີ (₭)</span><input type="number" min="0" step="0.01" value={orderDiscount} onChange={(event) => setOrderDiscount(event.target.value)} disabled={!orderCanBeEdited || saving} /></label>
            {totals.itemDiscount > 0n && <div><span>ສ່ວນຫຼຸດລາຍການ</span><strong>−{formatCents(totals.itemDiscount)}</strong></div>}
            {parseCents(branch.service_charge_rate) > 0n && <div><span>ຄ່າບໍລິການ ({branch.service_charge_rate}%)</span><strong>{formatCents(totals.serviceCharge)}</strong></div>}
            {parseCents(branch.tax_rate) > 0n && <div><span>ພາສີ ({branch.tax_rate}%)</span><strong>{formatCents(totals.tax)}</strong></div>}
            {orderType === "delivery" && <div><span>ຄ່າຈັດສົ່ງ</span><strong>{formatCents(totals.fee)}</strong></div>}
            <div className="pos-grand-total"><span>ຍອດລວມ</span><strong>{formatCents(totals.grandTotal)}</strong></div>
          </div>
          <div className="pos-action-grid">
            <button className="secondary-button" onClick={() => setModal({ kind: "clear" })} disabled={!cart.length || saving}>
              <Trash2 size={16} /> ລ້າງ
            </button>
            <button className="secondary-button" onClick={handleHold} disabled={!cart.length || saving || !orderCanBeEdited || Boolean(currentOrder && currentOrder.status !== "draft")}>
              <Clock3 size={16} /> ພັກອໍເດີ
            </button>
            <button className="secondary-button" onClick={handleSave} disabled={!cart.length || saving || !orderCanBeEdited}>
              <Check size={16} /> ບັນທຶກ
            </button>
            {currentOrder && (
              <>
                <button className="secondary-button" onClick={() => void splitCurrentOrder()} disabled={saving || currentOrder.status === "completed" || currentOrder.status === "cancelled"}>
                  ແບ່ງບິນ
                </button>
                <button className="secondary-button" onClick={() => void mergeCurrentBills()} disabled={saving || currentOrder.status === "completed" || currentOrder.status === "cancelled"}>
                  ລວມບິນ
                </button>
              </>
            )}
            <button className="primary-button pos-send-button" onClick={handleSendToKitchen} disabled={!cart.length || saving || !orderCanBeEdited}>
              <Send size={17} /> {saving ? "ກຳລັງບັນທຶກ..." : "ສົ່ງເຂົ້າຄົວ"}
            </button>
            {currentOrder &&
              currentOrder.payment_status !== "paid" &&
              !["cancelled"].includes(currentOrder.status) && (
                <button
                  type="button"
                  className="primary-button pos-pay-button"
                  onClick={() => openPaymentModal(currentOrder)}
                  disabled={saving}
                >
                  <Banknote size={18} /> ຊຳລະເງິນ ({formatCents(parseCents(currentOrder.grand_total))})
                </button>
              )}
          </div>
        </aside>
      </div>

      {modal?.kind === "modifier" && (
        <div className="menu-modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && setModal(null)}>
          <form className="menu-modal pos-modifier-modal" onSubmit={saveModifierModal}>
            <header>
              <div><h2>{modal.item.name_lo}</h2><p>{modal.item.name_en} · {formatCents(parseCents(modal.item.effective_price))}</p></div>
              <button type="button" className="icon-button" onClick={() => setModal(null)} aria-label="ປິດ"><X size={18} /></button>
            </header>
            <div className="pos-modifier-content">
              {modal.item.modifier_groups.filter((group) => group.is_active).map((group) => (
                <fieldset className="pos-modifier-group" key={group.id}>
                  <legend>{group.name_lo}<small>ເລືອກ {group.min_selection}–{group.max_selection} ລາຍການ</small></legend>
                  {group.options.filter((option) => option.is_available).map((option) => {
                    const selected = modifierSelections.find((entry) => entry.modifier_option_id === option.id);
                    return (
                      <label key={option.id}>
                        <input
                          type="checkbox"
                          checked={Boolean(selected)}
                          onChange={(event) => changeModifier(option.id, event.target.checked, group)}
                        />
                        <span>{option.name_lo}<small>{option.name_en}</small></span>
                        <b>{formatCents(parseCents(option.price_delta))}</b>
                        {selected && (
                          <span className="pos-modifier-quantity">
                            <button type="button" onClick={() => setModifierSelections((list) => list.map((entry) => entry.modifier_option_id === option.id ? { ...entry, quantity: Math.max(1, entry.quantity - 1) } : entry))}>−</button>
                            {selected.quantity}
                            <button type="button" onClick={() => setModifierSelections((list) => list.map((entry) => entry.modifier_option_id === option.id ? { ...entry, quantity: Math.min(20, entry.quantity + 1) } : entry))}>+</button>
                          </span>
                        )}
                      </label>
                    );
                  })}
                </fieldset>
              ))}
              <label className="form-field">ໝາຍເຫດພິເສດ<textarea rows={3} value={modifierNotes} onChange={(event) => setModifierNotes(event.target.value)} placeholder="ຕົວຢ່າງ: ບໍ່ເຜັດ" /></label>
              <label className="form-field">ສ່ວນຫຼຸດລາຍການ (₭)<input type="number" min="0" step="0.01" value={modifierDiscount} onChange={(event) => setModifierDiscount(event.target.value)} /></label>
            </div>
            <div className="modal-actions">
              <button type="button" className="secondary-button" onClick={() => setModal(null)}>ກັບຄືນ</button>
              <button type="submit" className="primary-button"><Check size={16} /> ເພີ່ມໃສ່ອໍເດີ</button>
            </div>
          </form>
        </div>
      )}

      {modal?.kind === "orders" && (
        <div className="menu-modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && setModal(null)}>
          <section className="menu-modal pos-orders-modal">
            <header>
              <div><h2>ອໍເດີຄ້າງ</h2><p>ເປີດອໍເດີຮ່າງ, ພັກໄວ້ ຫຼືກວດເບິ່ງລາຍລະອຽດ</p></div>
              <button type="button" className="icon-button" onClick={() => setModal(null)} aria-label="ປິດ"><X size={18} /></button>
            </header>
            <div className="pos-order-list">
              {!orders.length && <div className="pos-cart-empty">ບໍ່ມີອໍເດີຄ້າງ</div>}
              {orders.map((order) => (
                <article className="pos-order-row" key={order.id}>
                  <button className="pos-order-open" onClick={() => void openOrder(order)}>
                    <strong>{order.order_number}<small>{ORDER_TYPE_LABEL[order.order_type]} · {order.customer_name || STATUS_LABEL[order.status]}</small></strong>
                    <span className={`pos-status-badge ${order.is_held ? "held" : ""}`}>{order.is_held ? "ພັກໄວ້" : STATUS_LABEL[order.status] ?? order.status}</span>
                    <b>{formatCents(parseCents(order.grand_total))}</b>
                  </button>
                  <div className="pos-order-row-actions">
                    <button className="secondary-button" onClick={() => setModal({ kind: "details", order })}>ລາຍລະອຽດ</button>
                    <button className="icon-button danger-icon" onClick={() => { setCancelReason(""); setModal({ kind: "cancel", order }); }} aria-label="ຍົກເລີກ"><X size={16} /></button>
                  </div>
                </article>
              ))}
            </div>
          </section>
        </div>
      )}

      {modal?.kind === "details" && (
        <div className="menu-modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && setModal(null)}>
          <section className="menu-modal pos-details-modal">
            <header>
              <div><h2>{modal.order.order_number}</h2><p>{ORDER_TYPE_LABEL[modal.order.order_type]} · {STATUS_LABEL[modal.order.status] ?? modal.order.status}</p></div>
              <button className="icon-button" onClick={() => setModal(null)} aria-label="ປິດ"><X size={18} /></button>
            </header>
            <div className="pos-details-content">
              <div className="pos-details-lines">
                {modal.order.items.filter((line) => line.is_active).map((line) => (
                  <div key={line.id}><span>{line.quantity} × {line.name_lo_snapshot}</span><strong>{formatCents(parseCents(line.line_subtotal))}</strong></div>
                ))}
              </div>
              <div className="pos-details-total"><span>ຍອດລວມ</span><strong>{formatCents(parseCents(modal.order.grand_total))}</strong></div>
              <p>ສະຖານະຊຳລະ: <b>{modal.order.payment_status === "unpaid" ? "ຍັງບໍ່ຊຳລະ" : modal.order.payment_status}</b></p>
              <h3>ປະຫວັດສະຖານະ</h3>
              <ol className="pos-history-list">
                {modal.order.status_history.map((entry, index) => (
                  <li key={`${entry.created_at}-${index}`}>
                    <span>{STATUS_LABEL[entry.to_status] ?? entry.to_status}</span>
                    <time>{formatTime(entry.created_at)}</time>
                    {entry.reason && <small>{entry.reason}</small>}
                  </li>
                ))}
              </ol>
            </div>
            <div className="modal-actions">
              <button className="secondary-button" onClick={() => setModal({ kind: "orders" })}>ປິດ</button>
              {!["completed", "cancelled"].includes(modal.order.status) && (
                <button
                  className="secondary-button"
                  onClick={() => { setCancelReason(""); setModal({ kind: "cancel", order: modal.order }); }}
                >
                  ຍົກເລີກອໍເດີ
                </button>
              )}
              {detailsNextStatus && (
                <button className="secondary-button" onClick={() => void advanceOrder(modal.order)} disabled={saving}>
                  {STATUS_LABEL[detailsNextStatus]}
                </button>
              )}
              {modal.order.payment_status !== "paid" &&
                !["cancelled"].includes(modal.order.status) && (
                  <button
                    type="button"
                    className="primary-button pos-pay-inline-button"
                    onClick={() => openPaymentModal(modal.order)}
                    disabled={saving}
                  >
                    <Banknote size={16} /> ຊຳລະເງິນ
                  </button>
                )}
              <button className="primary-button" onClick={() => void openOrder(modal.order)}>ເປີດ / ດຳເນີນຕໍ່</button>
            </div>
          </section>
        </div>
      )}

      {modal?.kind === "cancel" && (
        <div className="menu-modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && setModal(null)}>
          <form className="menu-modal pos-confirm-modal" onSubmit={(event) => { event.preventDefault(); void cancelOrder(); }}>
            <header><div><h2>ຍົກເລີກ {modal.order.order_number}</h2><p>ການຍົກເລີກຈະຖືກບັນທຶກໃນປະຫວັດ.</p></div><button type="button" className="icon-button" onClick={() => setModal(null)}><X size={18} /></button></header>
            <div className="pos-confirm-content"><label className="form-field">ເຫດຜົນການຍົກເລີກ<input required minLength={1} maxLength={500} value={cancelReason} onChange={(event) => setCancelReason(event.target.value)} /></label></div>
            <div className="modal-actions"><button type="button" className="secondary-button" onClick={() => setModal(null)}>ກັບຄືນ</button><button type="submit" className="primary-button" disabled={saving}>ຢືນຢັນຍົກເລີກ</button></div>
          </form>
        </div>
      )}

      {modal?.kind === "clear" && (
        <div className="menu-modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && setModal(null)}>
          <form className="menu-modal pos-confirm-modal" onSubmit={(event) => { event.preventDefault(); void clearOrder(); }}>
            <header><div><h2>ລ້າງອໍເດີບໍ?</h2><p>{currentOrder ? "ອໍເດີທີ່ບັນທຶກແລ້ວຈະຖືກຍົກເລີກ ແລະບັນທຶກເຫດຜົນ." : "ລາຍການໃນກະຕ່າຈະຖືກລຶບ."}</p></div><button type="button" className="icon-button" onClick={() => setModal(null)}><X size={18} /></button></header>
            {currentOrder && <div className="pos-confirm-content"><label className="form-field">ເຫດຜົນ<input required minLength={1} maxLength={500} value={clearReason} onChange={(event) => setClearReason(event.target.value)} placeholder="ຕົວຢ່າງ: ລູກຄ້າປ່ຽນໃຈ" /></label></div>}
            <div className="modal-actions"><button type="button" className="secondary-button" onClick={() => setModal(null)}>ກັບຄືນ</button><button type="submit" className="primary-button" disabled={saving}>ລ້າງອໍເດີ</button></div>
          </form>
        </div>
      )}

      {modal?.kind === "pay" && (() => {
        const dueCents = parseCents(modal.order.grand_total);
        const receivedCents =
          paymentMethod === "CASH" ? parseCents(amountReceived) : dueCents;
        const changeCents = receivedCents - dueCents;
        const quickCashAmounts = [5000000n, 10000000n, 20000000n, 50000000n];

        return (
          <div className="menu-modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && setModal(null)}>
            <form className="menu-modal pos-payment-modal" onSubmit={submitPayment}>
              <header>
                <div>
                  <h2>ຊຳລະເງິນ · {modal.order.order_number}</h2>
                  <p>{ORDER_TYPE_LABEL[modal.order.order_type]} · ກວດສອບຍອດ ແລະ ວິທີຊຳລະ</p>
                </div>
                <button type="button" className="icon-button" onClick={() => setModal(null)} aria-label="ປິດ">
                  <X size={18} />
                </button>
              </header>

              <div className="pos-payment-content">
                <div className="pos-payment-due-box">
                  <span>ຍອດທີ່ຕ້ອງຊຳລະ</span>
                  <strong>{formatCents(dueCents)}</strong>
                </div>

                <div className="pos-payment-methods" role="group" aria-label="ວິທີຊຳລະເງິນ">
                  <button
                    type="button"
                    className={paymentMethod === "CASH" ? "selected" : ""}
                    onClick={() => {
                      setPaymentMethod("CASH");
                        setFundsVerified(false);
                      setAmountReceived(String(modal.order.grand_total).replace(/,/g, ""));
                    }}
                  >
                    <Banknote size={18} /> ເງິນສົດ
                  </button>
                  <button
                    type="button"
                    className={paymentMethod === "QR_TRANSFER" ? "selected" : ""}
                    onClick={() => {
                      setPaymentMethod("QR_TRANSFER");
                        setFundsVerified(false);
                      setAmountReceived(String(modal.order.grand_total).replace(/,/g, ""));
                    }}
                  >
                    <QrCode size={18} /> ໂອນ / QR
                  </button>
                  <button
                    type="button"
                    className={paymentMethod === "CARD" ? "selected" : ""}
                    onClick={() => {
                      setPaymentMethod("CARD");
                        setFundsVerified(false);
                      setAmountReceived(String(modal.order.grand_total).replace(/,/g, ""));
                    }}
                  >
                    <CreditCard size={18} /> ບັດ
                  </button>
                </div>

                {paymentMethod === "CASH" ? (
                  <>
                    <label className="form-field">
                      ຈຳນວນເງິນທີ່ຮັບມາ (₭)
                      <input
                        type="text"
                        inputMode="decimal"
                        required
                        value={amountReceived}
                        onChange={(event) => setAmountReceived(event.target.value)}
                      />
                    </label>
                    <div className="pos-quick-cash">
                      <button
                        type="button"
                        className="secondary-button"
                        onClick={() => setAmountReceived(String(modal.order.grand_total).replace(/,/g, ""))}
                      >
                        ພໍດີຍອດ
                      </button>
                      {quickCashAmounts.map((cents) => (
                        <button
                          type="button"
                          className="secondary-button"
                          key={cents.toString()}
                          onClick={() => setAmountReceived((Number(cents) / 100).toFixed(2))}
                        >
                          {formatCents(cents)}
                        </button>
                      ))}
                    </div>
                    <div className={`pos-change-box ${changeCents < 0n ? "insufficient" : ""}`}>
                      <span>{changeCents < 0n ? "ຍັງຂາດ" : "ເງິນທອນ"}</span>
                      <strong>{formatCents(changeCents < 0n ? -changeCents : changeCents)}</strong>
                    </div>
                  </>
                ) : (
                  <>
                    <p role="note">ກວດຍອດເຂົ້າບັນຊີທະນາຄານ ຫຼື ຜົນເຄື່ອງຮັບບັດກ່ອນ. ຮູບ Slip ຢ່າງດຽວບໍ່ແມ່ນຫຼັກຖານພຽງພໍ.</p>
                    <label className="form-field">
                      ເລກອ້າງອີງທຸລະກຳ (Ref / Slip) *
                      <input required maxLength={100} value={paymentReference}
                        onChange={(event) => { setPaymentReference(event.target.value); setFundsVerified(false); }}
                        placeholder="ຕົວຢ່າງ: BCEL-123456" />
                    </label>
                    <label className="pos-close-table-check">
                      <input type="checkbox" required checked={fundsVerified}
                        onChange={(event) => setFundsVerified(event.target.checked)} />
                      <span>ຂ້ອຍກວດແລ້ວວ່າຮ້ານໄດ້ຮັບເງິນຈິງ *</span>
                    </label>
                  </>
                )}

                {modal.order.order_type === "dine_in" && (
                  <label className="pos-close-table-check">
                    <input
                      type="checkbox"
                      checked={closeTableSession}
                      onChange={(event) => setCloseTableSession(event.target.checked)}
                    />
                    <span>ປິດໂຕະທັນທີຫຼັງຊຳລະເງິນ (ປ່ຽນໂຕະເປັນ &quot;ກຳລັງທຳຄວາມສະອາດ&quot;)</span>
                  </label>
                )}
              </div>

              <div className="modal-actions">
                <button type="button" className="secondary-button" onClick={() => setModal(null)}>
                  ຍົກເລີກ
                </button>
                <button
                  type="submit"
                  className="primary-button pos-pay-inline-button"
                  disabled={saving || (paymentMethod === "CASH" ? changeCents < 0n : !fundsVerified || !paymentReference.trim())}
                >
                  <Check size={16} /> {saving ? "ກຳລັງບັນທຶກ..." : "ຢືນຢັນຊຳລະເງິນ"}
                </button>
              </div>
            </form>
          </div>
        );
      })()}

      {modal?.kind === "receipt" && (
        <div className="menu-modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && setModal(null)}>
          <section className="menu-modal pos-receipt-modal">
            <header className="no-print">
              <div>
                <h2>ຊຳລະເງິນສຳເລັດ</h2>
                <p>ໃບບິນຮັບເງິນສຳລັບເຄື່ອງພິມຄວາມຮ້ອນ 80mm</p>
              </div>
              <button type="button" className="icon-button" onClick={() => setModal(null)} aria-label="ປິດ">
                <X size={18} />
              </button>
            </header>

            <div className="pos-receipt-scroll">
              <div className="receipt-80mm" id="printable-receipt">
                <div className="receipt-center">
                  <strong>{branch.name || "ຮ້ານອາຫານ"}</strong>
                  <div>ໃບບິນຮັບເງິນ / RECEIPT</div>
                </div>
                <hr />
                <div className="receipt-meta">
                  <div><span>ເລກບິນ:</span><span>{modal.order.order_number}</span></div>
                  <div><span>ວັນທີ:</span><span>{new Date(modal.payment.paid_at).toLocaleString("lo-LA")}</span></div>
                  <div><span>ປະເພດ:</span><span>{ORDER_TYPE_LABEL[modal.order.order_type]} {modal.tableLabel && `(${modal.tableLabel})`}</span></div>
                </div>
                <hr />
                <div className="receipt-items">
                  {modal.order.items.filter((line) => line.is_active).map((line) => (
                    <div className="receipt-item-row" key={line.id}>
                      <div className="receipt-item-title">
                        <span>{line.quantity}x {line.name_lo_snapshot}</span>
                        <span>{formatCents(parseCents(line.line_subtotal))}</span>
                      </div>
                      {line.modifiers.map((mod, idx) => (
                        <div className="receipt-item-mod" key={idx}>
                          + {mod.name_lo_snapshot} × {mod.quantity}
                        </div>
                      ))}
                    </div>
                  ))}
                </div>
                <hr />
                <div className="receipt-totals">
                  <div><span>ລວມລາຍການ:</span><span>{formatCents(parseCents(modal.order.subtotal))}</span></div>
                  {parseCents(modal.order.order_discount) > 0n && (
                    <div><span>ສ່ວນຫຼຸດ:</span><span>−{formatCents(parseCents(modal.order.order_discount))}</span></div>
                  )}
                  {parseCents(modal.order.service_charge) > 0n && (
                    <div><span>ຄ່າບໍລິການ:</span><span>{formatCents(parseCents(modal.order.service_charge))}</span></div>
                  )}
                  {parseCents(modal.order.tax_amount) > 0n && (
                    <div><span>ພາສີ:</span><span>{formatCents(parseCents(modal.order.tax_amount))}</span></div>
                  )}
                  {parseCents(modal.order.delivery_fee) > 0n && (
                    <div><span>ຄ່າຈັດສົ່ງ:</span><span>{formatCents(parseCents(modal.order.delivery_fee))}</span></div>
                  )}
                  <div className="receipt-grand">
                    <strong>ຍອດລວມທັງໝົດ:</strong>
                    <strong>{formatCents(parseCents(modal.order.grand_total))}</strong>
                  </div>
                </div>
                <hr />
                <div className="receipt-totals">
                  <div>
                    <span>ຊຳລະໂດຍ:</span>
                    <span>
                      {modal.payment.payment_method === "CASH"
                        ? "ເງິນສົດ"
                        : modal.payment.payment_method === "QR_TRANSFER"
                          ? "ໂອນ / QR"
                          : "ບັດ"}
                    </span>
                  </div>
                  <div><span>ຮັບເງິນມາ:</span><span>{formatCents(parseCents(modal.payment.amount_received))}</span></div>
                  <div><span>ເງິນທອນ:</span><span>{formatCents(parseCents(modal.payment.change_amount))}</span></div>
                  {modal.payment.reference_no && (
                    <div><span>Ref:</span><span>{modal.payment.reference_no}</span></div>
                  )}
                </div>
                <hr />
                <div className="receipt-center receipt-footer">
                  <div>ຂອບໃຈທີ່ໃຊ້ບໍລິການ</div>
                  <div>Thank you!</div>
                </div>
              </div>
            </div>

            <div className="modal-actions no-print">
              <button type="button" className="secondary-button" onClick={() => setModal(null)}>
                ປິດໜ້າຕ່າງ
              </button>
              <button type="button" className="primary-button" onClick={() => window.print()}>
                <Printer size={16} /> ພິມໃບບິນ
              </button>
            </div>
          </section>
        </div>
      )}
    </main>
  );
}