import { FormEvent, useEffect, useMemo, useState } from "react";
import {
  Check,
  ChevronDown,
  CircleDollarSign,
  ImagePlus,
  LoaderCircle,
  Pencil,
  Plus,
  Search,
  SlidersHorizontal,
  Trash2,
  Utensils,
  X,
} from "lucide-react";
import { API_URL, api } from "./api";

type Category = {
  id: string;
  name_lo: string;
  name_en: string;
  description_lo: string | null;
  description_en: string | null;
  sort_order: number;
  is_active: boolean;
};

type Branch = { id: string; name: string; code: string };
type MenuContext = { can_manage_menu: boolean; can_manage_catalog: boolean; branch_scoped: boolean };
type BranchOverride = { branch_id: string; price_override: string | null; is_available: boolean | null };
type ModifierOption = {
  id: string;
  group_id: string;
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
  description_en: string | null;
  image_url: string | null;
  price: string;
  is_available: boolean;
  branch_overrides: BranchOverride[];
  modifier_groups: ModifierGroup[];
  effective_price: string;
  effective_available: boolean;
};
type ItemDraft = {
  category_id: string;
  name_lo: string;
  name_en: string;
  description_lo: string;
  description_en: string;
  price: string;
  is_available: boolean;
  modifier_group_ids: string[];
};
type CategoryDraft = {
  name_lo: string;
  name_en: string;
  description_lo: string;
  description_en: string;
  sort_order: string;
  is_active: boolean;
};
type GroupDraft = {
  name_lo: string;
  name_en: string;
  min_selection: string;
  max_selection: string;
  is_active: boolean;
};
type OptionDraft = { name_lo: string; name_en: string; price_delta: string; is_available: boolean };
type Tab = "items" | "categories" | "modifiers";
type Modal = "category" | "item" | "branch" | "group" | "option" | null;

const emptyItem: ItemDraft = {
  category_id: "",
  name_lo: "",
  name_en: "",
  description_lo: "",
  description_en: "",
  price: "",
  is_available: true,
  modifier_group_ids: [],
};
const emptyCategory: CategoryDraft = {
  name_lo: "",
  name_en: "",
  description_lo: "",
  description_en: "",
  sort_order: "0",
  is_active: true,
};
const emptyGroup: GroupDraft = {
  name_lo: "",
  name_en: "",
  min_selection: "0",
  max_selection: "1",
  is_active: true,
};
const emptyOption: OptionDraft = { name_lo: "", name_en: "", price_delta: "0", is_available: true };

function messageOf(error: unknown) {
  return error instanceof Error ? error.message : "ມີຂໍ້ຜິດພາດ";
}

function formatPrice(value: string | number) {
  return `${new Intl.NumberFormat("lo-LA", { maximumFractionDigits: 2 }).format(Number(value))} ₭`;
}

function imageSource(path: string | null) {
  if (!path) return undefined;
  return path.startsWith("/") ? `${API_URL}${path}` : path;
}

export default function MenuPage() {
  const [tab, setTab] = useState<Tab>("items");
  const [categories, setCategories] = useState<Category[]>([]);
  const [items, setItems] = useState<MenuItem[]>([]);
  const [groups, setGroups] = useState<ModifierGroup[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [access, setAccess] = useState<MenuContext>({
    can_manage_menu: false,
    can_manage_catalog: false,
    branch_scoped: false,
  });
  const [branchId, setBranchId] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [modal, setModal] = useState<Modal>(null);
  const [categoryEditing, setCategoryEditing] = useState<Category | null>(null);
  const [itemEditing, setItemEditing] = useState<MenuItem | null>(null);
  const [groupEditing, setGroupEditing] = useState<ModifierGroup | null>(null);
  const [optionEditing, setOptionEditing] = useState<ModifierOption | null>(null);
  const [optionGroupId, setOptionGroupId] = useState("");
  const [branchItem, setBranchItem] = useState<MenuItem | null>(null);
  const [categoryDraft, setCategoryDraft] = useState<CategoryDraft>(emptyCategory);
  const [itemDraft, setItemDraft] = useState<ItemDraft>(emptyItem);
  const [groupDraft, setGroupDraft] = useState<GroupDraft>(emptyGroup);
  const [optionDraft, setOptionDraft] = useState<OptionDraft>(emptyOption);
  const [imageFile, setImageFile] = useState<File | null>(null);
  const [branchPrice, setBranchPrice] = useState("");
  const [customBranchPrice, setCustomBranchPrice] = useState(false);
  const [branchAvailability, setBranchAvailability] = useState("inherit");

  async function load() {
    setLoading(true);
    setError("");
    try {
      const query = new URLSearchParams();
      if (branchId) query.set("branch_id", branchId);
      if (categoryFilter) query.set("category_id", categoryFilter);
      if (search.trim()) query.set("search", search.trim());
      const suffix = query.size ? `?${query.toString()}` : "";
      const [nextCategories, nextItems, nextGroups, nextBranches, nextAccess] = await Promise.all([
        api<Category[]>("/api/menu/categories"),
        api<MenuItem[]>(`/api/menu/items${suffix}`),
        api<ModifierGroup[]>("/api/menu/modifier-groups"),
        api<Branch[]>("/api/menu/branches"),
        api<MenuContext>("/api/menu/context"),
      ]);
      setCategories(nextCategories);
      setItems(nextItems);
      setGroups(nextGroups);
      setBranches(nextBranches);
      setAccess(nextAccess);
    } catch (loadError) {
      setError(messageOf(loadError));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, [branchId, categoryFilter, search]);

  const itemCountByCategory = useMemo(() => {
    const counts = new Map<string, number>();
    for (const item of items) counts.set(item.category_id, (counts.get(item.category_id) ?? 0) + 1);
    return counts;
  }, [items]);

  function showError(reason: unknown) {
    setNotice("");
    setError(messageOf(reason));
  }

  async function saveCategory(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    try {
      const body = {
        ...categoryDraft,
        sort_order: Number(categoryDraft.sort_order),
        description_lo: categoryDraft.description_lo || null,
        description_en: categoryDraft.description_en || null,
      };
      if (categoryEditing) {
        await api(`/api/menu/categories/${categoryEditing.id}`, { method: "PATCH", body: JSON.stringify(body) });
      } else {
        await api("/api/menu/categories", { method: "POST", body: JSON.stringify(body) });
      }
      setModal(null);
      setNotice("ບັນທຶກໝວດໝູ່ແລ້ວ");
      await load();
    } catch (saveError) {
      showError(saveError);
    }
  }

  async function deleteCategory(category: Category) {
    if (!window.confirm(`ລຶບໝວດໝູ່ ${category.name_lo} ?`)) return;
    setError("");
    try {
      await api<void>(`/api/menu/categories/${category.id}`, { method: "DELETE" });
      setNotice("ລຶບໝວດໝູ່ແລ້ວ");
      await load();
    } catch (deleteError) {
      showError(deleteError);
    }
  }

  async function saveItem(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    try {
      const body = {
        ...itemDraft,
        price: itemDraft.price,
        description_lo: itemDraft.description_lo || null,
        description_en: itemDraft.description_en || null,
      };
      const saved = itemEditing
        ? await api<MenuItem>(`/api/menu/items/${itemEditing.id}`, { method: "PATCH", body: JSON.stringify(body) })
        : await api<MenuItem>("/api/menu/items", { method: "POST", body: JSON.stringify(body) });
      setItemEditing(saved);
      if (imageFile) {
        const formData = new FormData();
        formData.append("image", imageFile);
        await api<MenuItem>(`/api/menu/items/${saved.id}/image`, { method: "POST", body: formData });
      }
      setModal(null);
      setImageFile(null);
      setNotice("ບັນທຶກລາຍການອາຫານແລ້ວ");
      await load();
    } catch (saveError) {
      showError(saveError);
    }
  }

  async function deleteItem(item: MenuItem) {
    if (!window.confirm(`ລຶບ ${item.name_lo} ?`)) return;
    setError("");
    try {
      await api<void>(`/api/menu/items/${item.id}`, { method: "DELETE" });
      setNotice("ລຶບລາຍການອາຫານແລ້ວ");
      await load();
    } catch (deleteError) {
      showError(deleteError);
    }
  }

  async function saveBranchOverride(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!branchItem || !branchId) return;
    setError("");
    try {
      const body: { price_override?: string | null; is_available?: boolean | null } = {};
      const currentOverride = branchItem.branch_overrides.find((entry) => entry.branch_id === branchId);
      if (customBranchPrice || currentOverride) body.price_override = customBranchPrice ? branchPrice : null;
      if (branchAvailability !== "inherit" || currentOverride) {
        body.is_available = branchAvailability === "inherit" ? null : branchAvailability === "available";
      }
      if (!Object.keys(body).length) {
        await api<void>(`/api/menu/items/${branchItem.id}/branches/${branchId}`, { method: "DELETE" });
      } else {
        await api(`/api/menu/items/${branchItem.id}/branches/${branchId}`, {
          method: "PUT",
          body: JSON.stringify(body),
        });
      }
      setModal(null);
      setNotice("ອັບເດດເມນູສາຂາແລ້ວ");
      await load();
    } catch (saveError) {
      showError(saveError);
    }
  }

  async function saveGroup(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    try {
      const body = {
        ...groupDraft,
        min_selection: Number(groupDraft.min_selection),
        max_selection: Number(groupDraft.max_selection),
      };
      if (groupEditing) {
        await api(`/api/menu/modifier-groups/${groupEditing.id}`, { method: "PATCH", body: JSON.stringify(body) });
      } else {
        await api("/api/menu/modifier-groups", { method: "POST", body: JSON.stringify(body) });
      }
      setModal(null);
      setNotice("ບັນທຶກກຸ່ມເພີ່ມເຕີມແລ້ວ");
      await load();
    } catch (saveError) {
      showError(saveError);
    }
  }

  async function deleteGroup(group: ModifierGroup) {
    if (!window.confirm(`ລຶບກຸ່ມ ${group.name_lo} ?`)) return;
    setError("");
    try {
      await api<void>(`/api/menu/modifier-groups/${group.id}`, { method: "DELETE" });
      setNotice("ລຶບກຸ່ມເພີ່ມເຕີມແລ້ວ");
      await load();
    } catch (deleteError) {
      showError(deleteError);
    }
  }

  async function saveOption(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    try {
      const body = { ...optionDraft, price_delta: optionDraft.price_delta };
      const path = `/api/menu/modifier-groups/${optionGroupId}/options`;
      if (optionEditing) {
        await api(`${path}/${optionEditing.id}`, { method: "PATCH", body: JSON.stringify(body) });
      } else {
        await api(path, { method: "POST", body: JSON.stringify(body) });
      }
      setModal(null);
      setNotice("ບັນທຶກຕົວເລືອກແລ້ວ");
      await load();
    } catch (saveError) {
      showError(saveError);
    }
  }

  async function deleteOption(group: ModifierGroup, option: ModifierOption) {
    if (!window.confirm(`ລຶບຕົວເລືອກ ${option.name_lo} ?`)) return;
    setError("");
    try {
      await api<void>(`/api/menu/modifier-groups/${group.id}/options/${option.id}`, { method: "DELETE" });
      setNotice("ລຶບຕົວເລືອກແລ້ວ");
      await load();
    } catch (deleteError) {
      showError(deleteError);
    }
  }

  function openCategory(category?: Category) {
    setCategoryEditing(category ?? null);
    setCategoryDraft(category ? {
      name_lo: category.name_lo,
      name_en: category.name_en,
      description_lo: category.description_lo ?? "",
      description_en: category.description_en ?? "",
      sort_order: String(category.sort_order),
      is_active: category.is_active,
    } : emptyCategory);
    setModal("category");
  }

  function openItem(item?: MenuItem) {
    setItemEditing(item ?? null);
    setImageFile(null);
    setItemDraft(item ? {
      category_id: item.category_id,
      name_lo: item.name_lo,
      name_en: item.name_en,
      description_lo: item.description_lo ?? "",
      description_en: item.description_en ?? "",
      price: item.price,
      is_available: item.is_available,
      modifier_group_ids: item.modifier_groups.map((group) => group.id),
    } : { ...emptyItem, category_id: categories.find((category) => category.is_active)?.id ?? "" });
    setModal("item");
  }

  function openBranchEditor(item: MenuItem) {
    const override = item.branch_overrides.find((entry) => entry.branch_id === branchId);
    setBranchItem(item);
    setCustomBranchPrice(override?.price_override != null);
    setBranchPrice(override?.price_override ?? item.price);
    setBranchAvailability(override?.is_available == null ? "inherit" : override.is_available ? "available" : "unavailable");
    setModal("branch");
  }

  function openGroupEditor(group?: ModifierGroup) {
    setGroupEditing(group ?? null);
    setGroupDraft(group ? {
      name_lo: group.name_lo,
      name_en: group.name_en,
      min_selection: String(group.min_selection),
      max_selection: String(group.max_selection),
      is_active: group.is_active,
    } : emptyGroup);
    setModal("group");
  }

  function openOptionEditor(group: ModifierGroup, option?: ModifierOption) {
    setOptionGroupId(group.id);
    setOptionEditing(option ?? null);
    setOptionDraft(option ? {
      name_lo: option.name_lo,
      name_en: option.name_en,
      price_delta: option.price_delta,
      is_available: option.is_available,
    } : emptyOption);
    setModal("option");
  }

  return (
    <main className="content menu-page">
      <section className="menu-heading">
        <div>
          <div className="eyebrow">ຈັດການລາຍການຂາຍ</div>
          <h2>ເມນູຮ້ານອາຫານ</h2>
          <p>ຈັດລະບຽບໝວດໝູ່, ລາຍການອາຫານ, ລາຄາ ແລະ ຕົວເລືອກ</p>
        </div>
        <label className="menu-branch-select">
          <span>ລາຄາສາຂາ</span>
          <span className="select-wrap"><ChevronDown size={16} /><select value={branchId} onChange={(event) => setBranchId(event.target.value)}>
            <option value="">ທຸກສາຂາ · ລາຄາຫຼັກ</option>
            {branches.map((branch) => <option value={branch.id} key={branch.id}>{branch.name} · {branch.code}</option>)}
          </select></span>
        </label>
      </section>

      <div className="menu-toolbar">
        <div className="menu-tabs" role="tablist">
          <button className={tab === "items" ? "selected" : ""} onClick={() => setTab("items")}><Utensils size={17} />ລາຍການອາຫານ</button>
          <button className={tab === "categories" ? "selected" : ""} onClick={() => setTab("categories")}>ໝວດໝູ່</button>
          <button className={tab === "modifiers" ? "selected" : ""} onClick={() => setTab("modifiers")}><SlidersHorizontal size={17} />ຕົວເລືອກ / ເພີ່ມພິເສດ</button>
        </div>
        {tab === "items" && <div className="menu-search"><Search size={17} /><input placeholder="ຄົ້ນຫາເມນູ..." value={search} onChange={(event) => setSearch(event.target.value)} /></div>}
        {tab === "items" && access.can_manage_catalog && <button className="primary-button" disabled={!categories.some((category) => category.is_active)} onClick={() => openItem()}><Plus size={18} />ເພີ່ມລາຍການ</button>}
        {tab === "categories" && access.can_manage_catalog && <button className="primary-button" onClick={() => openCategory()}><Plus size={18} />ເພີ່ມໝວດໝູ່</button>}
        {tab === "modifiers" && access.can_manage_catalog && <button className="primary-button" onClick={() => openGroupEditor()}><Plus size={18} />ເພີ່ມກຸ່ມ</button>}
      </div>

      {(error || notice) && <div className={error ? "menu-alert error-alert" : "menu-alert success-alert"}>
        <span>{error || notice}</span><button aria-label="ປິດ" onClick={() => { setError(""); setNotice(""); }}><X size={17} /></button>
      </div>}

      {tab === "items" && <div className="menu-filter-row">
        <button className={!categoryFilter ? "category-chip active" : "category-chip"} onClick={() => setCategoryFilter("")}>ທຸກໝວດໝູ່</button>
        {categories.map((category) => <button key={category.id} className={categoryFilter === category.id ? "category-chip active" : "category-chip"} onClick={() => setCategoryFilter(category.id)}>{category.name_lo}</button>)}
      </div>}

      {loading ? <div className="menu-loading"><LoaderCircle className="spin" size={27} />ກຳລັງໂຫຼດ...</div> : <>
        {tab === "items" && <section className="menu-item-grid">
          {items.map((item) => {
            const category = categories.find((entry) => entry.id === item.category_id);
            return <article className="menu-item-card" key={item.id}>
              <div className="menu-item-image">
                {item.image_url ? <img src={imageSource(item.image_url)} alt={item.name_lo} /> : <div className="image-empty"><ImagePlus size={28} /><span>ບໍ່ມີຮູບ</span></div>}
                <span className={item.effective_available ? "availability available" : "availability unavailable"}>{item.effective_available ? "ພ້ອມຂາຍ" : "ບໍ່ມີຂາຍ"}</span>
              </div>
              <div className="menu-item-info">
                <div className="menu-item-category">{category?.name_lo ?? "ບໍ່ມີໝວດໝູ່"}</div>
                <h3>{item.name_lo}</h3>
                <p className="item-english">{item.name_en}</p>
                {item.description_lo && <p className="item-description">{item.description_lo}</p>}
                <div className="menu-item-bottom">
                  <strong>{formatPrice(item.effective_price ?? item.price)}</strong>
                  {branchId && access.can_manage_menu && <button className="icon-button branch-price-button" title="ປັບລາຄາສາຂາ" onClick={() => openBranchEditor(item)}><CircleDollarSign size={17} /></button>}
                  {access.can_manage_catalog && <>
                    <button className="icon-button" title="ແກ້ໄຂ" onClick={() => openItem(item)}><Pencil size={17} /></button>
                    <button className="icon-button danger-icon" title="ລຶບ" onClick={() => void deleteItem(item)}><Trash2 size={17} /></button>
                  </>}
                </div>
                {item.modifier_groups.length > 0 && <div className="item-modifiers">{item.modifier_groups.map((group) => <span key={group.id}>{group.name_lo}</span>)}</div>}
              </div>
            </article>;
          })}
          {!items.length && <EmptyState title={search || categoryFilter ? "ບໍ່ພົບລາຍການ" : "ຍັງບໍ່ມີລາຍການອາຫານ"} detail="ເພີ່ມເມນູທຳອິດເພື່ອຈັດການລາຄາ ແລະ ຄວາມພ້ອມຂາຍ" />}
        </section>}

        {tab === "categories" && <section className="menu-table">
          <div className="menu-table-head"><span>ໝວດໝູ່ / ຊື່</span><span>ລາຍການ</span><span>ສະຖານະ</span><span>ຈັດການ</span></div>
          {categories.map((category) => <div className="menu-table-row" key={category.id}>
            <div><strong>{category.name_lo}</strong><small>{category.name_en}</small></div>
            <span className="category-count">{itemCountByCategory.get(category.id) ?? 0} ລາຍການ</span>
            <span className={category.is_active ? "status-text active-text" : "status-text"}>{category.is_active ? "ໃຊ້ງານ" : "ປິດໃຊ້"}</span>
            <div className="table-actions">{access.can_manage_catalog && <><button className="icon-button" title="ແກ້ໄຂ" onClick={() => openCategory(category)}><Pencil size={17} /></button><button className="icon-button danger-icon" title="ລຶບ" onClick={() => void deleteCategory(category)}><Trash2 size={17} /></button></>}</div>
          </div>)}
          {!categories.length && <EmptyState title="ຍັງບໍ່ມີໝວດໝູ່" detail="ສ້າງໝວດໝູ່ເຊັ່ນ ອາຫານຫຼັກ ຫຼື ເຄື່ອງດື່ມ" />}
        </section>}

        {tab === "modifiers" && <section className="modifier-grid">
          {groups.map((group) => <article className="modifier-card" key={group.id}>
            <header><div><h3>{group.name_lo}</h3><span>{group.name_en} · ເລືອກ {group.min_selection}–{group.max_selection}</span></div>
              <div className="table-actions">{access.can_manage_catalog && <><button className="icon-button" title="ແກ້ໄຂກຸ່ມ" onClick={() => openGroupEditor(group)}><Pencil size={17} /></button><button className="icon-button danger-icon" title="ລຶບກຸ່ມ" onClick={() => void deleteGroup(group)}><Trash2 size={17} /></button></>}</div>
            </header>
            <div className="modifier-options">
              {group.options.map((option) => <div className="modifier-option" key={option.id}>
                <div><strong>{option.name_lo}</strong><small>{option.name_en}</small></div><b>+{formatPrice(option.price_delta)}</b>
                {access.can_manage_catalog && <>
                  <button className="icon-button" title="ແກ້ໄຂຕົວເລືອກ" onClick={() => openOptionEditor(group, option)}><Pencil size={15} /></button>
                  <button className="icon-button danger-icon" title="ລຶບຕົວເລືອກ" onClick={() => void deleteOption(group, option)}><Trash2 size={15} /></button>
                </>}
              </div>)}
              {!group.options.length && <p className="no-options">ຍັງບໍ່ມີຕົວເລືອກໃນກຸ່ມນີ້</p>}
            </div>
            {access.can_manage_catalog && <button className="add-option-button" onClick={() => openOptionEditor(group)}><Plus size={16} />ເພີ່ມຕົວເລືອກ</button>}
          </article>)}
          {!groups.length && <EmptyState title="ຍັງບໍ່ມີກຸ່ມຕົວເລືອກ" detail="ສ້າງກຸ່ມເຊັ່ນ ຂະໜາດ, ເພີ່ມຊີດ ຫຼື ລະດັບເຜັດ" />}
        </section>}
      </>}

      {modal && <div className="menu-modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) setModal(null); }}>
        <section className="menu-modal" role="dialog" aria-modal="true">
          <header><div><h2>{modalTitle(modal, categoryEditing, itemEditing, groupEditing, optionEditing)}</h2><p>ກະລຸນາປ້ອນຂໍ້ມູນພາສາລາວ ແລະ ພາສາອັງກິດ</p></div><button className="icon-button" onClick={() => setModal(null)} aria-label="ປິດ"><X size={20} /></button></header>
          {modal === "category" && <form onSubmit={saveCategory} className="menu-form">
            <div className="form-grid">
              <TextField label="ຊື່ໝວດໝູ່ (ລາວ)" value={categoryDraft.name_lo} onChange={(value) => setCategoryDraft({ ...categoryDraft, name_lo: value })} required />
              <TextField label="Category name (English)" value={categoryDraft.name_en} onChange={(value) => setCategoryDraft({ ...categoryDraft, name_en: value })} required />
              <TextField label="ລຳດັບສະແດງ" value={categoryDraft.sort_order} onChange={(value) => setCategoryDraft({ ...categoryDraft, sort_order: value })} type="number" min="0" required />
              <label className="toggle-field"><input type="checkbox" checked={categoryDraft.is_active} onChange={(event) => setCategoryDraft({ ...categoryDraft, is_active: event.target.checked })} /><span>ເປີດໃຊ້ໝວດໝູ່</span></label>
              <TextAreaField label="ລາຍລະອຽດ (ລາວ)" value={categoryDraft.description_lo} onChange={(value) => setCategoryDraft({ ...categoryDraft, description_lo: value })} />
              <TextAreaField label="Description (English)" value={categoryDraft.description_en} onChange={(value) => setCategoryDraft({ ...categoryDraft, description_en: value })} />
            </div><FormActions close={() => setModal(null)} />
          </form>}

          {modal === "item" && <form onSubmit={saveItem} className="menu-form">
            <div className="form-grid">
              <TextField label="ຊື່ລາຍການ (ລາວ)" value={itemDraft.name_lo} onChange={(value) => setItemDraft({ ...itemDraft, name_lo: value })} required />
              <TextField label="Item name (English)" value={itemDraft.name_en} onChange={(value) => setItemDraft({ ...itemDraft, name_en: value })} required />
              <label className="form-field"><span>ໝວດໝູ່</span><select value={itemDraft.category_id} onChange={(event) => setItemDraft({ ...itemDraft, category_id: event.target.value })} required>
                <option value="">ເລືອກໝວດໝູ່</option>{categories.filter((category) => category.is_active).map((category) => <option key={category.id} value={category.id}>{category.name_lo} · {category.name_en}</option>)}
              </select></label>
              <TextField label="ລາຄາຂາຍ (ກີບ)" value={itemDraft.price} onChange={(value) => setItemDraft({ ...itemDraft, price: value })} type="number" min="0" step="0.01" required />
              <TextAreaField label="ລາຍລະອຽດ (ລາວ)" value={itemDraft.description_lo} onChange={(value) => setItemDraft({ ...itemDraft, description_lo: value })} />
              <TextAreaField label="Description (English)" value={itemDraft.description_en} onChange={(value) => setItemDraft({ ...itemDraft, description_en: value })} />
              <label className="form-field image-upload-field"><span>ຮູບອາຫານ (JPEG, PNG, WebP · ບໍ່ເກີນ 5 MB)</span><input type="file" accept="image/jpeg,image/png,image/webp" onChange={(event) => setImageFile(event.target.files?.[0] ?? null)} />{itemEditing?.image_url && <img src={imageSource(itemEditing.image_url)} alt="" />}</label>
              <label className="toggle-field"><input type="checkbox" checked={itemDraft.is_available} onChange={(event) => setItemDraft({ ...itemDraft, is_available: event.target.checked })} /><span>ພ້ອມຂາຍ</span></label>
            </div>
            {groups.length > 0 && <fieldset className="modifier-picker"><legend>ກຸ່ມຕົວເລືອກ / ເພີ່ມພິເສດ</legend>
              <div className="modifier-picker-grid">{groups.filter((group) => group.is_active).map((group) => <label key={group.id}><input type="checkbox" checked={itemDraft.modifier_group_ids.includes(group.id)} onChange={(event) => setItemDraft({ ...itemDraft, modifier_group_ids: event.target.checked ? [...itemDraft.modifier_group_ids, group.id] : itemDraft.modifier_group_ids.filter((id) => id !== group.id) })} /><span>{group.name_lo}<small>{group.name_en}</small></span></label>)}</div>
            </fieldset>}
            <FormActions close={() => setModal(null)} />
          </form>}

          {modal === "branch" && branchItem && <form onSubmit={saveBranchOverride} className="menu-form">
            <div className="branch-edit-context"><strong>{branchItem.name_lo}</strong><span>ລາຄາຫຼັກ {formatPrice(branchItem.price)}</span></div>
            <label className="toggle-field"><input type="checkbox" checked={customBranchPrice} onChange={(event) => setCustomBranchPrice(event.target.checked)} /><span>ກຳນົດລາຄາສະເພາະສາຂາ</span></label>
            {customBranchPrice && <TextField label="ລາຄາຂາຍສາຂາ (ກີບ)" value={branchPrice} onChange={setBranchPrice} type="number" min="0" step="0.01" required />}
            <label className="form-field"><span>ຄວາມພ້ອມຂາຍສາຂາ</span><select value={branchAvailability} onChange={(event) => setBranchAvailability(event.target.value)}><option value="inherit">ໃຊ້ຕາມຄ່າຫຼັກ ({branchItem.is_available ? "ພ້ອມຂາຍ" : "ບໍ່ພ້ອມຂາຍ"})</option><option value="available">ພ້ອມຂາຍ</option><option value="unavailable">ບໍ່ພ້ອມຂາຍ</option></select></label>
            <FormActions close={() => setModal(null)} />
          </form>}

          {modal === "group" && <form onSubmit={saveGroup} className="menu-form">
            <div className="form-grid">
              <TextField label="ຊື່ກຸ່ມ (ລາວ)" value={groupDraft.name_lo} onChange={(value) => setGroupDraft({ ...groupDraft, name_lo: value })} required />
              <TextField label="Group name (English)" value={groupDraft.name_en} onChange={(value) => setGroupDraft({ ...groupDraft, name_en: value })} required />
              <TextField label="ຈຳນວນທີ່ເລືອກຂັ້ນຕ່ຳ" value={groupDraft.min_selection} onChange={(value) => setGroupDraft({ ...groupDraft, min_selection: value })} type="number" min="0" max={groupDraft.max_selection} required />
              <TextField label="ຈຳນວນທີ່ເລືອກສູງສຸດ" value={groupDraft.max_selection} onChange={(value) => setGroupDraft({ ...groupDraft, max_selection: value })} type="number" min="1" max="50" required />
              <label className="toggle-field"><input type="checkbox" checked={groupDraft.is_active} onChange={(event) => setGroupDraft({ ...groupDraft, is_active: event.target.checked })} /><span>ເປີດໃຊ້ກຸ່ມ</span></label>
            </div><FormActions close={() => setModal(null)} />
          </form>}

          {modal === "option" && <form onSubmit={saveOption} className="menu-form">
            <div className="form-grid">
              <TextField label="ຊື່ຕົວເລືອກ (ລາວ)" value={optionDraft.name_lo} onChange={(value) => setOptionDraft({ ...optionDraft, name_lo: value })} required />
              <TextField label="Option name (English)" value={optionDraft.name_en} onChange={(value) => setOptionDraft({ ...optionDraft, name_en: value })} required />
              <TextField label="ລາຄາເພີ່ມ (ກີບ)" value={optionDraft.price_delta} onChange={(value) => setOptionDraft({ ...optionDraft, price_delta: value })} type="number" min="0" step="0.01" required />
              <label className="toggle-field"><input type="checkbox" checked={optionDraft.is_available} onChange={(event) => setOptionDraft({ ...optionDraft, is_available: event.target.checked })} /><span>ພ້ອມໃຫ້ເລືອກ</span></label>
            </div><FormActions close={() => setModal(null)} />
          </form>}
        </section>
      </div>}
    </main>
  );
}

function modalTitle(
  modal: Modal,
  category: Category | null,
  item: MenuItem | null,
  group: ModifierGroup | null,
  option: ModifierOption | null,
) {
  if (modal === "category") return category ? "ແກ້ໄຂໝວດໝູ່" : "ເພີ່ມໝວດໝູ່";
  if (modal === "item") return item ? "ແກ້ໄຂລາຍການອາຫານ" : "ເພີ່ມລາຍການອາຫານ";
  if (modal === "branch") return "ລາຄາ ແລະ ຄວາມພ້ອມສາຂາ";
  if (modal === "group") return group ? "ແກ້ໄຂກຸ່ມຕົວເລືອກ" : "ເພີ່ມກຸ່ມຕົວເລືອກ";
  return option ? "ແກ້ໄຂຕົວເລືອກ" : "ເພີ່ມຕົວເລືອກ";
}

function TextField({
  label,
  value,
  onChange,
  type = "text",
  ...inputProps
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  type?: string;
  required?: boolean;
  min?: string;
  max?: string;
  step?: string;
}) {
  return <label className="form-field"><span>{label}</span><input type={type} value={value} onChange={(event) => onChange(event.target.value)} {...inputProps} /></label>;
}

function TextAreaField({ label, value, onChange }: { label: string; value: string; onChange: (value: string) => void }) {
  return <label className="form-field"><span>{label}</span><textarea rows={3} value={value} onChange={(event) => onChange(event.target.value)} /></label>;
}

function FormActions({ close }: { close: () => void }) {
  return <div className="modal-actions"><button type="button" className="secondary-button" onClick={close}>ຍົກເລີກ</button><button type="submit" className="primary-button"><Check size={17} />ບັນທຶກ</button></div>;
}

function EmptyState({ title, detail }: { title: string; detail: string }) {
  return <div className="menu-empty-state"><div><Utensils size={23} /></div><strong>{title}</strong><span>{detail}</span></div>;
}
