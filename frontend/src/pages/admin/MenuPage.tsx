import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { ConfirmDialog, Empty, ErrorNote, Field, Loading, Modal } from "../../components/ui";
import { site } from "../../config/site";
import { ApiError, api, errorMessage, mediaUrl } from "../../lib/api";
import { money } from "../../lib/format";
import { useTitle } from "../../lib/hooks";
import { useToast } from "../../lib/toast";
import type { DishStock, GalleryPhoto, MenuCategory, MenuItem } from "../../lib/types";
import { StockNote, StockUseEditor, sameStockUse, saveStockUse, stockUseOf, stockUseProblem, useDishStock, type StockUse } from "./DishStock";

export default function MenuPage() {
  useTitle("Restaurant menu");
  const toast = useToast();
  const queryClient = useQueryClient();
  const menu = useQuery({ queryKey: ["admin", "menu"], queryFn: () => api<MenuCategory[]>("/api/admin/menu") });
  const dishStock = useDishStock();

  const [section, setSection] = useState<{ category: MenuCategory | null } | null>(null);
  const [dish, setDish] = useState<{ item: MenuItem | null; categoryId: number } | null>(null);
  const [deleteSection, setDeleteSection] = useState<MenuCategory | null>(null);
  const [deleteDish, setDeleteDish] = useState<MenuItem | null>(null);

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["admin", "menu"] });
    queryClient.invalidateQueries({ queryKey: ["admin", "dish-stock"] });
    queryClient.invalidateQueries({ queryKey: ["menu"] });
  };
  const fail = (err: unknown) => toast.error(errorMessage(err));

  const reorderSections = useMutation({
    mutationFn: (ids: number[]) => api<MenuCategory[]>("/api/admin/menu/categories/order", { method: "PUT", body: { ids } }),
    onSuccess: refresh,
    onError: fail,
  });
  const reorderDishes = useMutation({
    mutationFn: ({ id, ids }: { id: number; ids: number[] }) =>
      api<MenuCategory>(`/api/admin/menu/categories/${id}/items/order`, { method: "PUT", body: { ids } }),
    onSuccess: refresh,
    onError: fail,
  });
  const toggle = useMutation({
    mutationFn: (item: MenuItem) => api<MenuItem>(`/api/admin/menu/items/${item.id}`, { method: "PATCH", body: { is_available: !item.is_available } }),
    onSuccess: (item) => {
      refresh();
      toast.success(item.is_available ? `${item.name} is on the menu again.` : `${item.name} is marked sold out.`);
    },
    onError: fail,
  });
  const removeSection = useMutation({
    mutationFn: (c: MenuCategory) => api<void>(`/api/admin/menu/categories/${c.id}`, { method: "DELETE" }),
    onSuccess: () => {
      refresh();
      toast.success("Section deleted.");
      setDeleteSection(null);
    },
    onError: (err) => {
      fail(err);
      setDeleteSection(null);
    },
  });
  const removeDish = useMutation({
    mutationFn: (i: MenuItem) => api<void>(`/api/admin/menu/items/${i.id}`, { method: "DELETE" }),
    onSuccess: () => {
      refresh();
      toast.success("Dish deleted.");
      setDeleteDish(null);
    },
    onError: (err) => {
      fail(err);
      setDeleteDish(null);
    },
  });

  function moveSection(list: MenuCategory[], index: number, to: number) {
    const ids = list.map((c) => c.id);
    const [moved] = ids.splice(index, 1);
    ids.splice(to, 0, moved);
    reorderSections.mutate(ids);
  }

  function moveDish(category: MenuCategory, index: number, to: number) {
    const ids = category.items.map((i) => i.id);
    const [moved] = ids.splice(index, 1);
    ids.splice(to, 0, moved);
    reorderDishes.mutate({ id: category.id, ids });
  }

  const categories = menu.data ?? [];

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Restaurant menu</h1>
          <p>
            Sections and dishes shown on the Restaurant page and sold at the till. Changes appear on the website straight away. Each dish can take
            from stock when it is sold (a Coke bottle, or the chicken and flour of a plate of momo).
          </p>
        </div>
        <button type="button" className="btn btn-dark" onClick={() => setSection({ category: null })}>
          Add a section
        </button>
      </div>

      <RestaurantPhotos />

      {menu.isPending && <Loading label="Loading the menu…" />}
      {menu.isError && <ErrorNote message={errorMessage(menu.error)} onRetry={() => menu.refetch()} />}
      {menu.data && categories.length === 0 && (
        <Empty title="The menu is empty">Add a section, like Breakfast, then add dishes to it.</Empty>
      )}

      {categories.map((category, ci) => (
        <section key={category.id} className="panel">
          <div className="panel-head">
            <div>
              <h2>{category.title}</h2>
              {category.note && <p>{category.note}</p>}
            </div>
            <div className="row">
              <button type="button" className="btn btn-outline btn-sm" aria-label="Move section up" disabled={ci === 0 || reorderSections.isPending} onClick={() => moveSection(categories, ci, ci - 1)}>
                ↑
              </button>
              <button type="button" className="btn btn-outline btn-sm" aria-label="Move section down" disabled={ci === categories.length - 1 || reorderSections.isPending} onClick={() => moveSection(categories, ci, ci + 1)}>
                ↓
              </button>
              <button type="button" className="btn btn-outline btn-sm" onClick={() => setSection({ category })}>
                Edit section
              </button>
              <button type="button" className="btn btn-danger btn-sm" onClick={() => setDeleteSection(category)}>
                Delete
              </button>
              <button type="button" className="btn btn-dark btn-sm" onClick={() => setDish({ item: null, categoryId: category.id })}>
                Add a dish
              </button>
            </div>
          </div>

          {category.items.length === 0 ? (
            <p className="muted">No dishes yet. Guests do not see a section until it has a dish.</p>
          ) : (
            <ul className="menu-admin-list">
              {category.items.map((item, i) => (
                <li key={item.id} className={item.is_available ? "" : "off"}>
                  {item.thumb_url ? <img src={mediaUrl(item.thumb_url)} alt="" /> : <span className="no-img" aria-hidden="true" />}
                  <div className="text">
                    <div className="strong">{item.name}</div>
                    {item.description && <div className="muted small">{item.description}</div>}
                    <StockNote dish={dishStock.byId.get(item.id)} />
                  </div>
                  <div className="strong num">{money(item.price)}</div>
                  <span className={`badge ${item.is_available ? "status-confirmed" : "status-cancelled"}`}>{item.is_available ? "On the menu" : "Sold out"}</span>
                  <div className="row actions">
                    <button type="button" className="btn btn-outline btn-sm" aria-label="Move dish up" disabled={i === 0 || reorderDishes.isPending} onClick={() => moveDish(category, i, i - 1)}>
                      ↑
                    </button>
                    <button type="button" className="btn btn-outline btn-sm" aria-label="Move dish down" disabled={i === category.items.length - 1 || reorderDishes.isPending} onClick={() => moveDish(category, i, i + 1)}>
                      ↓
                    </button>
                    <button type="button" className="btn btn-outline btn-sm" onClick={() => setDish({ item, categoryId: category.id })}>
                      Edit
                    </button>
                    <button type="button" className="btn btn-outline btn-sm" disabled={toggle.isPending} onClick={() => toggle.mutate(item)}>
                      {item.is_available ? "Sold out" : "Put back"}
                    </button>
                    <button type="button" className="btn btn-danger btn-sm" onClick={() => setDeleteDish(item)}>
                      Delete
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      ))}

      <SectionForm state={section} onClose={() => setSection(null)} onSaved={refresh} />
      <DishForm
        state={dish}
        categories={categories}
        stock={dish?.item ? dishStock.byId.get(dish.item.id) : undefined}
        stockReady={!dish?.item || dishStock.query.isSuccess}
        stockFailed={!!dish?.item && dishStock.query.isError ? errorMessage(dishStock.query.error) : null}
        onClose={() => setDish(null)}
        onSaved={refresh}
      />

      <ConfirmDialog
        open={!!deleteSection}
        title={`Delete “${deleteSection?.title ?? ""}”?`}
        confirmLabel="Delete section"
        danger
        busy={removeSection.isPending}
        onConfirm={() => deleteSection && removeSection.mutate(deleteSection)}
        onCancel={() => setDeleteSection(null)}
      >
        {deleteSection && deleteSection.items.length > 0
          ? `Its ${deleteSection.items.length} ${deleteSection.items.length === 1 ? "dish is" : "dishes are"} deleted too.`
          : "It is removed from the website straight away."}
      </ConfirmDialog>
      <ConfirmDialog
        open={!!deleteDish}
        title={`Delete “${deleteDish?.name ?? ""}”?`}
        confirmLabel="Delete dish"
        danger
        busy={removeDish.isPending}
        onConfirm={() => deleteDish && removeDish.mutate(deleteDish)}
        onCancel={() => setDeleteDish(null)}
      >
        It is removed from the website straight away. To hide it for a while, use “Sold out” instead.
      </ConfirmDialog>
    </>
  );
}

/* ----- Add / edit a section ----- */

function SectionForm({ state, onClose, onSaved }: { state: { category: MenuCategory | null } | null; onClose: () => void; onSaved: () => void }) {
  const toast = useToast();
  const category = state?.category ?? null;
  const [title, setTitle] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | undefined>();

  useEffect(() => {
    if (state) {
      setTitle(category?.title ?? "");
      setNote(category?.note ?? "");
      setError(undefined);
    }
  }, [state, category]);

  const save = useMutation({
    mutationFn: (body: { title: string; note: string }) =>
      category
        ? api<MenuCategory>(`/api/admin/menu/categories/${category.id}`, { method: "PATCH", body })
        : api<MenuCategory>("/api/admin/menu/categories", { method: "POST", body }),
    onSuccess: () => {
      onSaved();
      toast.success(category ? "Section saved." : "Section added. Now add some dishes.");
      onClose();
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!title.trim()) {
      setError("Give the section a name, like Breakfast.");
      return;
    }
    save.mutate({ title: title.trim(), note: note.trim() });
  }

  return (
    <Modal open={!!state} title={category ? "Edit section" : "Add a section"} onClose={onClose}>
      <form onSubmit={submit} noValidate className="stack">
        <Field required label="Section name" error={error} hint="For example: Breakfast">
          {(p) => <input {...p} value={title} maxLength={80} onChange={(e) => setTitle(e.target.value)} autoFocus />}
        </Field>
        <Field label="Note" optional hint="Shown under the name, like “Served every morning”.">
          {(p) => <input {...p} value={note} maxLength={200} onChange={(e) => setNote(e.target.value)} />}
        </Field>
        <div className="dialog-actions">
          <button type="button" className="btn btn-outline" onClick={onClose} disabled={save.isPending}>
            Cancel
          </button>
          <button type="submit" className="btn btn-dark" disabled={save.isPending}>
            {save.isPending ? "Saving…" : "Save"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

/* ----- Add / edit a dish ----- */

interface DishState {
  item: MenuItem | null;
  categoryId: number;
}

function DishForm({ state, categories, stock, stockReady, stockFailed, onClose, onSaved }: {
  state: DishState | null;
  categories: MenuCategory[];
  /** What the dish takes from stock now (editing), once loaded. */
  stock?: DishStock;
  stockReady: boolean;
  /** Why the dish's stock use could not be loaded (the rest of the dish can still be saved). */
  stockFailed: string | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const toast = useToast();
  const item = state?.item ?? null;
  const [stockUse, setStockUse] = useState<StockUse>({ track: false, lines: [] });
  const [stockStart, setStockStart] = useState<StockUse>({ track: false, lines: [] });
  const [stockShown, setStockShown] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const [form, setForm] = useState({ category_id: 0, name: "", description: "", price: "", is_available: true, name_ne: "" });
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [removePhoto, setRemovePhoto] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});

  useEffect(() => {
    if (!state) return;
    setForm({
      category_id: state.categoryId,
      name: item?.name ?? "",
      description: item?.description ?? "",
      price: item ? String(item.price) : "",
      is_available: item?.is_available ?? true,
      name_ne: item?.name_ne ?? "",
    });
    setFile(null);
    setPreview(null);
    setRemovePhoto(false);
    setErrors({});
    setStockShown(false);
    setStockUse({ track: false, lines: [] });
    setStockStart({ track: false, lines: [] });
  }, [state, item]);

  // The dish's stock use, once it has loaded (a new dish starts with none). Not reset by later refreshes while open.
  useEffect(() => {
    if (!state || stockShown || !stockReady) return;
    const start = stockUseOf(stock);
    setStockUse(start);
    setStockStart(start);
    setStockShown(true);
  }, [state, stock, stockReady, stockShown]);

  useEffect(() => {
    if (!file) return setPreview(null);
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  const save = useMutation({
    mutationFn: async () => {
      const body = {
        category_id: form.category_id,
        name: form.name.trim(),
        description: form.description.trim(),
        price: Number(form.price),
        is_available: form.is_available,
        name_ne: form.name_ne.trim(),
      };
      const saved = item
        ? await api<MenuItem>(`/api/admin/menu/items/${item.id}`, { method: "PATCH", body })
        : await api<MenuItem>("/api/admin/menu/items", { method: "POST", body });
      let photoError: string | null = null;
      let stockError: string | null = null;
      try {
        if (file) {
          const upload = new FormData();
          upload.append("file", file);
          await api<MenuItem>(`/api/admin/menu/items/${saved.id}/image`, { method: "POST", form: upload });
        } else if (removePhoto && item?.image_url) {
          await api<MenuItem>(`/api/admin/menu/items/${saved.id}/image`, { method: "DELETE" });
        }
      } catch (err) {
        photoError = errorMessage(err);
      }
      if (stockShown && !sameStockUse(stockUse, stockStart)) {
        try {
          await saveStockUse(saved.id, stockUse);
        } catch (err) {
          stockError = errorMessage(err);
        }
      }
      return { saved, photoError, stockError };
    },
    onSuccess: ({ saved, photoError, stockError }) => {
      onSaved();
      if (photoError) toast.error(`${saved.name} was saved, but the photo was not: ${photoError}`);
      if (stockError) toast.error(`${saved.name} was saved, but what it takes from stock was not: ${stockError}`);
      if (!photoError && !stockError) toast.success(item ? "Dish saved." : `${saved.name} was added.`);
      onClose();
    },
    onError: (err) => {
      if (err instanceof ApiError) setErrors(err.fieldErrors);
      toast.error(errorMessage(err));
    },
  });

  function submit(e: FormEvent) {
    e.preventDefault();
    const found: Record<string, string> = {};
    if (!form.name.trim()) found.name = "Give the dish a name.";
    const price = Number(form.price);
    if (form.price === "" || Number.isNaN(price) || price < 0) found.price = "Enter the price.";
    const stockProblem = stockUseProblem(stockUse);
    if (stockProblem) found.stock = stockProblem;
    setErrors(found);
    if (Object.keys(found).length) return;
    save.mutate();
  }

  function choose(list: FileList | null) {
    const chosen = list?.[0];
    if (!chosen) return;
    if (!["image/jpeg", "image/png", "image/webp"].includes(chosen.type)) return toast.error("Choose a JPG, PNG or WebP photo.");
    if (chosen.size > 8 * 1024 * 1024) return toast.error("The photo must be under 8 MB.");
    setFile(chosen);
    setRemovePhoto(false);
  }

  const shown = preview ?? (!removePhoto && item?.thumb_url ? mediaUrl(item.thumb_url) : null);
  const set = <K extends keyof typeof form>(key: K, value: (typeof form)[K]) => setForm((f) => ({ ...f, [key]: value }));

  return (
    <Modal open={!!state} title={item ? "Edit dish" : "Add a dish"} onClose={onClose}>
      <form onSubmit={submit} noValidate className="stack">
        <Field required label="Section">
          {(p) => (
            <select {...p} value={form.category_id} onChange={(e) => set("category_id", Number(e.target.value))}>
              {categories.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.title}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field required label="Dish name" error={errors.name}>
          {(p) => <input {...p} value={form.name} maxLength={100} onChange={(e) => set("name", e.target.value)} autoFocus />}
        </Field>
        <Field label="Nepali name" optional error={errors.name_ne}>
          {(p) => <input {...p} value={form.name_ne} maxLength={100} onChange={(e) => set("name_ne", e.target.value)} />}
        </Field>
        <Field label="Description" optional error={errors.description}>
          {(p) => <input {...p} value={form.description} maxLength={200} onChange={(e) => set("description", e.target.value)} />}
        </Field>
        <Field required label="Price" error={errors.price}>
          {(p) => (
            <div className="input-prefix">
              <span>{site.currencyLabel}</span>
              <input {...p} type="number" inputMode="decimal" min={0} step="1" value={form.price} onChange={(e) => set("price", e.target.value)} />
            </div>
          )}
        </Field>
        <label className="check">
          <input type="checkbox" checked={form.is_available} onChange={(e) => set("is_available", e.target.checked)} />
          On the menu (untick when it is sold out)
        </label>

        <div>
          <p className="strong" style={{ marginBottom: 8 }}>
            Photo <span className="muted">(optional)</span>
          </p>
          <div className="row" style={{ alignItems: "center" }}>
            {shown ? <img className="dish-preview" src={shown} alt="" /> : <span className="dish-preview empty" aria-hidden="true" />}
            <div className="stack" style={{ gap: 8 }}>
              <button type="button" className="btn btn-outline btn-sm" onClick={() => fileInput.current?.click()}>
                {shown ? "Change photo" : "Choose a photo"}
              </button>
              {shown && (
                <button
                  type="button"
                  className="btn btn-outline btn-sm"
                  onClick={() => {
                    setFile(null);
                    setRemovePhoto(true);
                  }}
                >
                  Remove photo
                </button>
              )}
            </div>
            <input
              ref={fileInput}
              type="file"
              accept="image/jpeg,image/png,image/webp"
              hidden
              onChange={(e) => {
                choose(e.target.files);
                e.target.value = "";
              }}
            />
          </div>
        </div>

        {stockShown ? (
          <StockUseEditor value={stockUse} onChange={setStockUse} dishName={form.name} price={Number(form.price) || 0} error={errors.stock} />
        ) : stockFailed ? (
          <p className="field-error">
            Could not load what this dish takes from stock ({stockFailed}). Saving now keeps it as it is; open the dish again to change it.
          </p>
        ) : (
          <p className="muted small">Loading what this dish takes from stock…</p>
        )}

        <div className="dialog-actions">
          <button type="button" className="btn btn-outline" onClick={onClose} disabled={save.isPending}>
            Cancel
          </button>
          <button type="submit" className="btn btn-dark" disabled={save.isPending}>
            {save.isPending ? "Saving…" : item ? "Save dish" : "Add dish"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

/* ----- Photos of the restaurant (shown at the top of the Restaurant page) ----- */

function RestaurantPhotos() {
  const toast = useToast();
  const queryClient = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [toDelete, setToDelete] = useState<GalleryPhoto | null>(null);
  const all = useQuery({ queryKey: ["admin", "gallery"], queryFn: () => api<GalleryPhoto[]>("/api/admin/gallery") });
  const mine = (all.data ?? []).filter((p) => p.category === "restaurant");

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["admin", "gallery"] });
    queryClient.invalidateQueries({ queryKey: ["photos"] });
  };
  const fail = (err: unknown) => toast.error(errorMessage(err));

  const upload = useMutation({
    mutationFn: (files: File[]) => {
      const form = new FormData();
      files.forEach((f) => form.append("files", f));
      form.append("category", "restaurant");
      form.append("caption", "");
      return api<GalleryPhoto[]>("/api/admin/gallery", { method: "POST", form });
    },
    onSuccess: (added) => {
      refresh();
      toast.success(added.length === 1 ? "Photo added." : `${added.length} photos added.`);
    },
    onError: fail,
  });
  const makeFirst = useMutation({
    mutationFn: (photo: GalleryPhoto) => {
      const ids = [photo.id, ...(all.data ?? []).filter((p) => p.id !== photo.id).map((p) => p.id)];
      return api<GalleryPhoto[]>("/api/admin/gallery/order", { method: "PUT", body: { photo_ids: ids } });
    },
    onSuccess: refresh,
    onError: fail,
  });
  const remove = useMutation({
    mutationFn: (p: GalleryPhoto) => api<void>(`/api/admin/gallery/${p.id}`, { method: "DELETE" }),
    onSuccess: () => {
      refresh();
      toast.success("Photo deleted.");
      setToDelete(null);
    },
    onError: (err) => {
      fail(err);
      setToDelete(null);
    },
  });

  function choose(list: FileList | null) {
    const files = Array.from(list ?? []);
    if (!files.length) return;
    const ok = files.filter((f) => ["image/jpeg", "image/png", "image/webp"].includes(f.type) && f.size <= 8 * 1024 * 1024);
    if (ok.length < files.length) toast.error("Only JPG, PNG or WebP photos under 8 MB can be used.");
    if (ok.length) upload.mutate(ok.slice(0, 10));
  }

  return (
    <section className="panel">
      <div className="panel-head">
        <div>
          <h2>Restaurant photos</h2>
          <p>Shown at the top of the Restaurant page. The first photo is the large one. JPG, PNG or WebP, up to 8 MB each.</p>
        </div>
        <button type="button" className="btn btn-dark btn-sm" disabled={upload.isPending} onClick={() => input.current?.click()}>
          {upload.isPending ? "Uploading…" : "Add photos"}
        </button>
        <input
          ref={input}
          type="file"
          accept="image/jpeg,image/png,image/webp"
          multiple
          hidden
          onChange={(e) => {
            choose(e.target.files);
            e.target.value = "";
          }}
        />
      </div>
      {all.isPending && <Loading label="Loading photos…" />}
      {all.isError && <ErrorNote message={errorMessage(all.error)} onRetry={() => all.refetch()} />}
      {all.data && mine.length === 0 && <p className="muted">No photos yet. Choose “Add photos” to add some.</p>}
      {mine.length > 0 && (
        <ul className="photo-admin-grid">
          {mine.map((photo, i) => (
            <li key={photo.id} className="photo-admin">
              <div className="img">
                <img src={mediaUrl(photo.thumb_url)} alt={photo.caption || "Restaurant"} />
                {i === 0 && <span className="cover">First</span>}
              </div>
              <div className="controls">
                <div className="row">
                  {i > 0 && (
                    <button type="button" className="btn btn-outline btn-sm" disabled={makeFirst.isPending} onClick={() => makeFirst.mutate(photo)}>
                      Make first
                    </button>
                  )}
                  <button type="button" className="btn btn-danger btn-sm" onClick={() => setToDelete(photo)}>
                    Delete
                  </button>
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
      <ConfirmDialog
        open={!!toDelete}
        title="Delete this photo?"
        confirmLabel="Delete photo"
        danger
        busy={remove.isPending}
        onConfirm={() => toDelete && remove.mutate(toDelete)}
        onCancel={() => setToDelete(null)}
      >
        It is removed from the website straight away.
      </ConfirmDialog>
    </section>
  );
}
