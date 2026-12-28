import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type DragEvent, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { ConfirmDialog, ErrorNote, Field, Loading, NoPhoto } from "../../components/ui";
import { site } from "../../config/site";
import { ApiError, api, errorMessage, mediaUrl } from "../../lib/api";
import { KIND_LABEL } from "../../lib/format";
import { useTitle } from "../../lib/hooks";
import { useToast } from "../../lib/toast";
import type { AdminRoom, RoomImage, RoomInput, RoomKind } from "../../lib/types";
import { ADMIN } from "../../config/admin";

const KINDS: RoomKind[] = ["single", "double", "twin", "family", "suite", "other"];

const EMPTY: RoomInput = {
  name: "",
  kind: "double",
  summary: "",
  description: "",
  price_per_night: 0,
  capacity: 2,
  beds: "",
  size_sqm: null,
  amenities: [],
  quantity: 1,
  is_active: true,
  sort_order: 0,
};

type FormState = Omit<RoomInput, "price_per_night" | "capacity" | "quantity" | "size_sqm" | "sort_order"> & {
  price_per_night: string;
  capacity: string;
  quantity: string;
  size_sqm: string;
  sort_order: string;
};

function toForm(r: RoomInput): FormState {
  return {
    ...r,
    price_per_night: r.price_per_night ? String(r.price_per_night) : "",
    capacity: String(r.capacity),
    quantity: String(r.quantity),
    size_sqm: r.size_sqm ? String(r.size_sqm) : "",
    sort_order: String(r.sort_order),
  };
}

type Errors = Partial<Record<keyof RoomInput, string>>;

function check(f: FormState): Errors {
  const e: Errors = {};
  if (f.name.trim().length < 2) e.name = "Give the room a name.";
  const price = Number(f.price_per_night);
  if (!f.price_per_night || Number.isNaN(price) || price <= 0) e.price_per_night = "Enter the price for one night.";
  const cap = Number(f.capacity);
  if (!Number.isInteger(cap) || cap < 1 || cap > 20) e.capacity = "Between 1 and 20.";
  const qty = Number(f.quantity);
  if (!Number.isInteger(qty) || qty < 1 || qty > 500) e.quantity = "Between 1 and 500.";
  if (f.size_sqm && (!Number.isInteger(Number(f.size_sqm)) || Number(f.size_sqm) < 1)) e.size_sqm = "Whole square metres, or leave empty.";
  return e;
}

export default function RoomEditPage() {
  const { id } = useParams();
  const isNew = !id || id === "new";
  const navigate = useNavigate();
  const toast = useToast();
  const queryClient = useQueryClient();

  const room = useQuery({
    queryKey: ["admin", "room", id],
    queryFn: () => api<AdminRoom>(`/api/admin/rooms/${id}`),
    enabled: !isNew,
  });
  useTitle(isNew ? "Add a room type" : room.data ? `Edit ${room.data.name}` : "Edit room type");

  const [form, setForm] = useState<FormState>(toForm(EMPTY));
  const [errors, setErrors] = useState<Errors>({});
  const [amenity, setAmenity] = useState("");
  const [dirty, setDirty] = useState(false);
  const [newPhotos, setNewPhotos] = useState<NewPhoto[]>([]);

  useEffect(() => {
    if (room.data) {
      setForm(toForm(room.data));
      setDirty(false);
    }
  }, [room.data]);

  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  function set<K extends keyof FormState>(key: K, value: FormState[K]) {
    setForm((f) => ({ ...f, [key]: value }));
    setDirty(true);
  }

  const save = useMutation({
    mutationFn: async (body: RoomInput) => {
      if (!isNew) return { saved: await api<AdminRoom>(`/api/admin/rooms/${id}`, { method: "PATCH", body }), photosFailed: null as string | null };
      const saved = await api<AdminRoom>("/api/admin/rooms", { method: "POST", body });
      if (!newPhotos.length) return { saved, photosFailed: null };
      // The room exists now. If the photos fail, keep the room and let the admin retry from its page.
      try {
        const upload = new FormData();
        newPhotos.forEach((p) => upload.append("files", p.file));
        saved.images = await api<RoomImage[]>(`/api/admin/rooms/${saved.id}/images`, { method: "POST", form: upload });
        return { saved, photosFailed: null };
      } catch (err) {
        return { saved, photosFailed: errorMessage(err) };
      }
    },
    onSuccess: ({ saved, photosFailed }) => {
      queryClient.invalidateQueries({ queryKey: ["admin", "rooms"] });
      queryClient.invalidateQueries({ queryKey: ["rooms"] });
      queryClient.invalidateQueries({ queryKey: ["photos"] });
      queryClient.setQueryData(["admin", "room", String(saved.id)], saved);
      setDirty(false);
      if (isNew) {
        newPhotos.forEach((p) => URL.revokeObjectURL(p.url));
        if (photosFailed) toast.error(`${saved.name} was added, but the photos were not saved: ${photosFailed} Add them here.`);
        else toast.success(newPhotos.length ? `${saved.name} was added with ${newPhotos.length === 1 ? "1 photo" : `${newPhotos.length} photos`}.` : `${saved.name} was added.`);
        // Back to the list, ready to add the next one. If the photos failed, open the new room so they can be added there.
        navigate(photosFailed ? `${ADMIN}/rooms/${saved.id}` : `${ADMIN}/rooms`, { replace: true });
      } else {
        toast.success("Changes saved.");
      }
    },
    onError: (err) => {
      if (err instanceof ApiError) setErrors(err.fieldErrors as Errors);
      toast.error(errorMessage(err));
    },
  });

  function addAmenity() {
    const value = amenity.trim();
    if (!value) return;
    if (!form.amenities.some((a) => a.toLowerCase() === value.toLowerCase())) set("amenities", [...form.amenities, value]);
    setAmenity("");
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    const found = check(form);
    setErrors(found);
    if (Object.keys(found).length) {
      toast.error("Please fix the highlighted fields.");
      return;
    }
    save.mutate({
      ...form,
      name: form.name.trim(),
      price_per_night: Number(form.price_per_night),
      capacity: Number(form.capacity),
      quantity: Number(form.quantity),
      size_sqm: form.size_sqm ? Number(form.size_sqm) : null,
      sort_order: Number(form.sort_order) || 0,
    });
  }

  if (!isNew && room.isPending) return <Loading label="Loading room type…" />;
  if (!isNew && room.isError) {
    return (
      <>
        <Link to={ADMIN + "/rooms"} className="back-link">
          ← All rooms
        </Link>
        <ErrorNote message={errorMessage(room.error)} onRetry={() => room.refetch()} />
      </>
    );
  }

  return (
    <>
      <Link to={ADMIN + "/rooms"} className="back-link">
        ← All rooms
      </Link>
      <div className="page-head">
        <div>
          <h1>{isNew ? "Add a room type" : room.data?.name}</h1>
          <p>{isNew ? "Fill in the details and choose photos, then save." : "Change the details, then save."}</p>
        </div>
        {!isNew && room.data?.is_active && (
          <a className="btn btn-outline" href={`/rooms/${room.data.slug}`} target="_blank" rel="noreferrer">
            See it on the website
          </a>
        )}
      </div>

      <form onSubmit={onSubmit} noValidate>
        <section className="panel">
          <div className="panel-head">
            <h2>About the room</h2>
          </div>
          <div className="form-grid">
            <Field required label="Room name" error={errors.name} hint="For example: Double room">
              {(p) => <input {...p} value={form.name} onChange={(e) => set("name", e.target.value)} maxLength={80} />}
            </Field>
            <Field label="Type of room" hint="Picks the drawing shown until you add photos.">
              {(p) => (
                <select {...p} value={form.kind} onChange={(e) => set("kind", e.target.value as RoomKind)}>
                  {KINDS.map((k) => (
                    <option key={k} value={k}>
                      {KIND_LABEL[k]}
                    </option>
                  ))}
                </select>
              )}
            </Field>
            <Field label="Short summary" optional error={errors.summary} hint={`Shown on room cards. ${200 - form.summary.length} characters left.`} className="span-all">
              {(p) => <input {...p} value={form.summary} onChange={(e) => set("summary", e.target.value)} maxLength={200} />}
            </Field>
            <Field label="Full description" optional error={errors.description} className="span-all">
              {(p) => <textarea {...p} value={form.description} onChange={(e) => set("description", e.target.value)} maxLength={4000} style={{ height: 150 }} />}
            </Field>
          </div>
        </section>

        <section className="panel">
          <div className="panel-head">
            <div>
              <h2>Price and size</h2>
              <p>
                Seasonal prices can be set on the <Link to={ADMIN + "/prices"}>Prices</Link> page.
              </p>
            </div>
          </div>
          <div className="form-grid">
            <Field required label="Price for one night" error={errors.price_per_night}>
              {(p) => (
                <div className="input-prefix">
                  <span>{site.currencyLabel}</span>
                  <input {...p} type="number" inputMode="decimal" min={0} step="1" value={form.price_per_night} onChange={(e) => set("price_per_night", e.target.value)} />
                </div>
              )}
            </Field>
            <Field required label="Sleeps up to" error={errors.capacity}>
              {(p) => <input {...p} type="number" min={1} max={20} value={form.capacity} onChange={(e) => set("capacity", e.target.value)} />}
            </Field>
            <Field required label="How many of these rooms" error={errors.quantity} hint="Guests can book until all are taken.">
              {(p) => <input {...p} type="number" min={1} max={500} value={form.quantity} onChange={(e) => set("quantity", e.target.value)} />}
            </Field>
            <Field label="Beds" optional error={errors.beds} hint="For example: 1 double bed">
              {(p) => <input {...p} value={form.beds} onChange={(e) => set("beds", e.target.value)} maxLength={120} />}
            </Field>
            <Field label="Size in m²" optional error={errors.size_sqm}>
              {(p) => <input {...p} type="number" min={1} value={form.size_sqm} onChange={(e) => set("size_sqm", e.target.value)} />}
            </Field>
          </div>
        </section>

        <section className="panel">
          <div className="panel-head">
            <div>
              <h2>In the room</h2>
              <p>Things guests get, like Wi-Fi or a private bathroom.</p>
            </div>
          </div>
          <div className="row" style={{ alignItems: "flex-end", marginBottom: 16 }}>
            <Field label="Add an item" className="grow" >
              {(p) => (
                <input
                  {...p}
                  value={amenity}
                  maxLength={60}
                  onChange={(e) => setAmenity(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      addAmenity();
                    }
                  }}
                  style={{ minWidth: 240 }}
                />
              )}
            </Field>
            <button type="button" className="btn btn-outline" onClick={addAmenity}>
              Add
            </button>
          </div>
          {form.amenities.length ? (
            <ul className="chips">
              {form.amenities.map((a) => (
                <li key={a} className="chip">
                  {a}
                  <button type="button" aria-label={`Remove ${a}`} onClick={() => set("amenities", form.amenities.filter((x) => x !== a))}>
                    ×
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted">Nothing added yet.</p>
          )}
        </section>

        {isNew && (
          <NewRoomPhotos
            photos={newPhotos}
            onChange={(next) => {
              setNewPhotos(next);
              setDirty(true);
            }}
          />
        )}

        <section className="panel">
          <div className="panel-head">
            <h2>On the website</h2>
          </div>
          <div className="form-grid">
            <label className="check">
              <input type="checkbox" checked={form.is_active} onChange={(e) => set("is_active", e.target.checked)} />
              Show this room on the website so guests can book it
            </label>
            <Field label="Position in lists" hint="Lower numbers come first.">
              {(p) => <input {...p} type="number" min={0} value={form.sort_order} onChange={(e) => set("sort_order", e.target.value)} />}
            </Field>
          </div>
        </section>

        <div className="save-bar">
          <span className="note">{dirty ? "You have unsaved changes." : isNew ? "" : "All changes saved."}</span>
          <Link to={ADMIN + "/rooms"} className="btn btn-outline">
            Cancel
          </Link>
          <button type="submit" className="btn btn-dark" disabled={save.isPending}>
            {save.isPending ? "Saving…" : isNew ? "Add room type" : "Save changes"}
          </button>
        </div>
      </form>

      {!isNew && room.data && <RoomPhotos room={room.data} />}
    </>
  );
}

/* ----- Photos chosen while adding a new room (uploaded when the room is saved) ----- */

interface NewPhoto {
  file: File;
  url: string;
}

const MAX_NEW_PHOTOS = 10;
const MAX_PHOTO_MB = 8;

function NewRoomPhotos({ photos, onChange }: { photos: NewPhoto[]; onChange: (photos: NewPhoto[]) => void }) {
  const toast = useToast();
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);

  function add(list: FileList | null) {
    if (!list?.length) return;
    const chosen = Array.from(list);
    const images = chosen.filter((f) => ["image/jpeg", "image/png", "image/webp"].includes(f.type));
    if (images.length < chosen.length) toast.error("Only JPG, PNG or WebP photos can be used.");
    const small = images.filter((f) => f.size <= MAX_PHOTO_MB * 1024 * 1024);
    if (small.length < images.length) toast.error(`Photos must be under ${MAX_PHOTO_MB} MB each.`);
    const room = MAX_NEW_PHOTOS - photos.length;
    if (small.length > room) toast.error(`Choose at most ${MAX_NEW_PHOTOS} photos here. You can add more after saving.`);
    const added = small.slice(0, Math.max(room, 0)).map((file) => ({ file, url: URL.createObjectURL(file) }));
    if (added.length) onChange([...photos, ...added]);
  }

  function remove(index: number) {
    URL.revokeObjectURL(photos[index].url);
    onChange(photos.filter((_, i) => i !== index));
  }

  function makeCover(index: number) {
    onChange([photos[index], ...photos.filter((_, i) => i !== index)]);
  }

  return (
    <section className="panel">
      <div className="panel-head">
        <div>
          <h2>Photos</h2>
          <p>The first photo is the cover on room cards. JPG, PNG or WebP, up to {MAX_PHOTO_MB} MB each. They are saved with the room.</p>
        </div>
      </div>
      <div
        className={`dropzone ${over ? "over" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setOver(false);
          add(e.dataTransfer.files);
        }}
      >
        <p className="strong">Drag photos here, or</p>
        <button type="button" className="btn btn-dark" onClick={() => input.current?.click()}>
          Choose photos
        </button>
        <input
          ref={input}
          type="file"
          accept="image/jpeg,image/png,image/webp"
          multiple
          hidden
          onChange={(e) => {
            add(e.target.files);
            e.target.value = "";
          }}
        />
      </div>
      {photos.length > 0 && (
        <ul className="photo-admin-grid" style={{ marginTop: 20 }}>
          {photos.map((photo, i) => (
            <li key={photo.url} className="photo-admin">
              <div className="img">
                <img src={photo.url} alt={photo.file.name} />
                {i === 0 && <span className="cover">Cover</span>}
              </div>
              <div className="controls">
                <p className="muted small" style={{ overflowWrap: "anywhere" }}>
                  {photo.file.name}
                </p>
                <div className="row">
                  {i > 0 && (
                    <button type="button" className="btn btn-outline btn-sm" onClick={() => makeCover(i)}>
                      Make cover
                    </button>
                  )}
                  <button type="button" className="btn btn-danger btn-sm" onClick={() => remove(i)}>
                    Remove
                  </button>
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/* ----- Photos ----- */

function RoomPhotos({ room }: { room: AdminRoom }) {
  const toast = useToast();
  const queryClient = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const [toDelete, setToDelete] = useState<RoomImage | null>(null);
  const images = room.images;

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["admin", "room", String(room.id)] });
    queryClient.invalidateQueries({ queryKey: ["admin", "rooms"] });
    queryClient.invalidateQueries({ queryKey: ["rooms"] });
    queryClient.invalidateQueries({ queryKey: ["room"] });
    queryClient.invalidateQueries({ queryKey: ["photos"] });
  };

  const upload = useMutation({
    mutationFn: (files: File[]) => {
      const form = new FormData();
      files.forEach((f) => form.append("files", f));
      return api<RoomImage[]>(`/api/admin/rooms/${room.id}/images`, { method: "POST", form });
    },
    onSuccess: (added) => {
      refresh();
      toast.success(added.length === 1 ? "Photo added." : `${added.length} photos added.`);
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  const reorder = useMutation({
    mutationFn: (ids: number[]) => api<RoomImage[]>(`/api/admin/rooms/${room.id}/images/order`, { method: "PUT", body: { image_ids: ids } }),
    onSuccess: refresh,
    onError: (err) => toast.error(errorMessage(err)),
  });

  const rename = useMutation({
    mutationFn: ({ image, alt }: { image: RoomImage; alt: string }) =>
      api<RoomImage>(`/api/admin/rooms/${room.id}/images/${image.id}`, { method: "PATCH", body: { alt_text: alt } }),
    onSuccess: () => {
      refresh();
      toast.success("Description saved.");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  const remove = useMutation({
    mutationFn: (image: RoomImage) => api<void>(`/api/admin/rooms/${room.id}/images/${image.id}`, { method: "DELETE" }),
    onSuccess: () => {
      refresh();
      toast.success("Photo deleted.");
      setToDelete(null);
    },
    onError: (err) => {
      toast.error(errorMessage(err));
      setToDelete(null);
    },
  });

  function send(list: FileList | null) {
    if (!list?.length) return;
    const files = Array.from(list).filter((f) => f.type.startsWith("image/"));
    if (!files.length) {
      toast.error("Choose JPG, PNG or WebP photos.");
      return;
    }
    if (files.length > 10) {
      toast.error("Upload at most 10 photos at a time.");
      return;
    }
    upload.mutate(files);
  }

  function move(index: number, to: number) {
    const ids = images.map((i) => i.id);
    const [moved] = ids.splice(index, 1);
    ids.splice(to, 0, moved);
    reorder.mutate(ids);
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setOver(false);
    send(e.dataTransfer.files);
  }

  return (
    <section className="panel" style={{ marginTop: 24 }}>
      <div className="panel-head">
        <div>
          <h2>Photos</h2>
          <p>The first photo is the cover on room cards. JPG, PNG or WebP, up to 8 MB each.</p>
        </div>
      </div>

      <div
        className={`dropzone ${over ? "over" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={onDrop}
      >
        <p className="strong">{upload.isPending ? "Uploading…" : "Drag photos here, or"}</p>
        <button type="button" className="btn btn-dark" onClick={() => input.current?.click()} disabled={upload.isPending}>
          Choose photos
        </button>
        <input
          ref={input}
          type="file"
          accept="image/jpeg,image/png,image/webp"
          multiple
          hidden
          onChange={(e) => {
            send(e.target.files);
            e.target.value = "";
          }}
        />
      </div>

      {images.length === 0 ? (
        <div className="row" style={{ marginTop: 20, alignItems: "center" }}>
          <div className="thumb" style={{ width: 120, height: 90 }}>
            <NoPhoto />
          </div>
          <p className="muted">No photos yet. Until you add one, the website shows “Photos coming soon”.</p>
        </div>
      ) : (
        <ul className="photo-admin-grid" style={{ marginTop: 20 }}>
          {images.map((img, i) => (
            <li key={img.id} className="photo-admin">
              <div className="img">
                <img src={mediaUrl(img.thumb_url)} alt={img.alt_text} loading="lazy" />
                {i === 0 && <span className="cover">Cover</span>}
              </div>
              <div className="controls">
                <AltText image={img} onSave={(alt) => rename.mutate({ image: img, alt })} />
                <div className="row">
                  {i > 0 && (
                    <button type="button" className="btn btn-outline btn-sm" onClick={() => move(i, 0)} disabled={reorder.isPending}>
                      Make cover
                    </button>
                  )}
                  <button type="button" className="btn btn-outline btn-sm" aria-label="Move earlier" onClick={() => move(i, i - 1)} disabled={i === 0 || reorder.isPending}>
                    ←
                  </button>
                  <button
                    type="button"
                    className="btn btn-outline btn-sm"
                    aria-label="Move later"
                    onClick={() => move(i, i + 1)}
                    disabled={i === images.length - 1 || reorder.isPending}
                  >
                    →
                  </button>
                  <button type="button" className="btn btn-danger btn-sm" onClick={() => setToDelete(img)}>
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

function AltText({ image, onSave }: { image: RoomImage; onSave: (alt: string) => void }) {
  const [value, setValue] = useState(image.alt_text);
  useEffect(() => setValue(image.alt_text), [image.alt_text]);
  return (
    <Field label="Description" hint="Read out to blind visitors.">
      {(p) => (
        <input
          {...p}
          value={value}
          maxLength={160}
          onChange={(e) => setValue(e.target.value)}
          onBlur={() => value.trim() !== image.alt_text && onSave(value.trim())}
        />
      )}
    </Field>
  );
}
