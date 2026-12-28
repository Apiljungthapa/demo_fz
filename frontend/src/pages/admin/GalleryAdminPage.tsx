import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { ConfirmDialog, ErrorNote, Field, Loading } from "../../components/ui";
import { api, errorMessage, mediaUrl } from "../../lib/api";
import { useTitle } from "../../lib/hooks";
import { useToast } from "../../lib/toast";
import type { GalleryCategory, GalleryPhoto } from "../../lib/types";
import { ADMIN } from "../../config/admin";

const CATEGORIES: { value: GalleryCategory; label: string; hint: string }[] = [
  { value: "hotel", label: "The hotel", hint: "Shown under “Around the house” on the home page" },
  { value: "restaurant", label: "Restaurant", hint: "The first one is shown on the home and restaurant pages" },
  { value: "rooms", label: "Rooms (general)", hint: "Photos for one room belong on that room’s page" },
];

export default function GalleryAdminPage() {
  useTitle("Gallery");
  const toast = useToast();
  const queryClient = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [category, setCategory] = useState<GalleryCategory>("hotel");
  const [caption, setCaption] = useState("");
  const [filter, setFilter] = useState<GalleryCategory | "all">("all");
  const [toDelete, setToDelete] = useState<GalleryPhoto | null>(null);

  const photos = useQuery({
    queryKey: ["admin", "gallery"],
    queryFn: () => api<GalleryPhoto[]>("/api/admin/gallery"),
  });

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["admin", "gallery"] });
    queryClient.invalidateQueries({ queryKey: ["photos"] });
  };

  const upload = useMutation({
    mutationFn: (files: File[]) => {
      const form = new FormData();
      files.forEach((f) => form.append("files", f));
      form.append("category", category);
      form.append("caption", caption.trim());
      return api<GalleryPhoto[]>("/api/admin/gallery", { method: "POST", form });
    },
    onSuccess: (added) => {
      refresh();
      setCaption("");
      toast.success(added.length === 1 ? "Photo added." : `${added.length} photos added.`);
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  const patch = useMutation({
    mutationFn: ({ id, body }: { id: number; body: Partial<Pick<GalleryPhoto, "caption" | "category">> }) =>
      api<GalleryPhoto>(`/api/admin/gallery/${id}`, { method: "PATCH", body }),
    onSuccess: () => {
      refresh();
      toast.success("Saved.");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  const reorder = useMutation({
    mutationFn: (ids: number[]) => api<GalleryPhoto[]>("/api/admin/gallery/order", { method: "PUT", body: { photo_ids: ids } }),
    onSuccess: refresh,
    onError: (err) => toast.error(errorMessage(err)),
  });

  const remove = useMutation({
    mutationFn: (p: GalleryPhoto) => api<void>(`/api/admin/gallery/${p.id}`, { method: "DELETE" }),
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

  const all = photos.data ?? [];
  const list = all.filter((p) => filter === "all" || p.category === filter);

  function move(photo: GalleryPhoto, delta: number) {
    const ids = all.map((p) => p.id);
    const from = ids.indexOf(photo.id);
    // Move past the neighbour that is visible in the current filter.
    const visible = list.map((p) => p.id);
    const neighbour = visible[visible.indexOf(photo.id) + delta];
    if (neighbour === undefined) return;
    const to = ids.indexOf(neighbour);
    ids.splice(from, 1);
    ids.splice(to, 0, photo.id);
    reorder.mutate(ids);
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Gallery</h1>
          <p>
            Photos of the hotel and restaurant. Photos of a room are added on <Link to={ADMIN + "/rooms"}>that room’s page</Link> and also appear in the
            gallery.
          </p>
        </div>
      </div>

      <section className="panel">
        <div className="panel-head">
          <h2>Add photos</h2>
        </div>
        <div className="form-grid" style={{ alignItems: "end" }}>
          <Field label="Where they belong" hint={CATEGORIES.find((c) => c.value === category)?.hint}>
            {(p) => (
              <select {...p} value={category} onChange={(e) => setCategory(e.target.value as GalleryCategory)}>
                {CATEGORIES.map((c) => (
                  <option key={c.value} value={c.value}>
                    {c.label}
                  </option>
                ))}
              </select>
            )}
          </Field>
          <Field label="Caption" optional hint="For example: Front of the hotel">
            {(p) => <input {...p} value={caption} onChange={(e) => setCaption(e.target.value)} maxLength={120} />}
          </Field>
          <div>
            <button type="button" className="btn btn-dark btn-block" onClick={() => input.current?.click()} disabled={upload.isPending}>
              {upload.isPending ? "Uploading…" : "Choose photos"}
            </button>
            <input
              ref={input}
              type="file"
              accept="image/jpeg,image/png,image/webp"
              multiple
              hidden
              onChange={(e) => {
                const files = Array.from(e.target.files ?? []);
                e.target.value = "";
                if (files.length > 10) toast.error("Upload at most 10 photos at a time.");
                else if (files.length) upload.mutate(files);
              }}
            />
          </div>
        </div>
        <p className="hint" style={{ marginTop: 12 }}>
          JPG, PNG or WebP, up to 8 MB each, up to 10 at a time.
        </p>
      </section>

      <section className="panel">
        <div className="panel-head">
          <h2>Photos ({all.length})</h2>
          <div className="tabs" role="group" aria-label="Show">
            {[{ value: "all", label: "All" }, ...CATEGORIES].map((c) => (
              <button key={c.value} type="button" aria-pressed={filter === c.value} onClick={() => setFilter(c.value as GalleryCategory | "all")}>
                {c.label}
              </button>
            ))}
          </div>
        </div>
        {photos.isPending && <Loading />}
        {photos.isError && <ErrorNote message={errorMessage(photos.error)} onRetry={() => photos.refetch()} />}
        {photos.data && list.length === 0 && <p className="muted">No photos here yet.</p>}
        <ul className="photo-admin-grid">
          {list.map((p, i) => (
            <li key={p.id} className="photo-admin">
              <div className="img">
                <img src={mediaUrl(p.thumb_url)} alt={p.caption} loading="lazy" />
              </div>
              <div className="controls">
                <CaptionInput photo={p} onSave={(value) => patch.mutate({ id: p.id, body: { caption: value } })} />
                <select
                  aria-label="Where it belongs"
                  value={p.category}
                  onChange={(e) => patch.mutate({ id: p.id, body: { category: e.target.value as GalleryCategory } })}
                >
                  {CATEGORIES.map((c) => (
                    <option key={c.value} value={c.value}>
                      {c.label}
                    </option>
                  ))}
                </select>
                <div className="row">
                  <button type="button" className="btn btn-outline btn-sm" aria-label="Move earlier" disabled={i === 0 || reorder.isPending} onClick={() => move(p, -1)}>
                    ←
                  </button>
                  <button
                    type="button"
                    className="btn btn-outline btn-sm"
                    aria-label="Move later"
                    disabled={i === list.length - 1 || reorder.isPending}
                    onClick={() => move(p, 1)}
                  >
                    →
                  </button>
                  <button type="button" className="btn btn-danger btn-sm" onClick={() => setToDelete(p)}>
                    Delete
                  </button>
                </div>
              </div>
            </li>
          ))}
        </ul>
      </section>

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
    </>
  );
}

function CaptionInput({ photo, onSave }: { photo: GalleryPhoto; onSave: (value: string) => void }) {
  const [value, setValue] = useState(photo.caption);
  useEffect(() => setValue(photo.caption), [photo.caption]);
  return (
    <input
      aria-label="Caption"
      placeholder="Caption"
      value={value}
      maxLength={120}
      onChange={(e) => setValue(e.target.value)}
      onBlur={() => value.trim() !== photo.caption && onSave(value.trim())}
    />
  );
}
