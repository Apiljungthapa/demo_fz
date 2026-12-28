import { useState } from "react";
import { useSearchParams } from "react-router";
import { Lightbox } from "../../components/Photos";
import { Empty, ErrorNote, Loading } from "../../components/ui";
import { mediaUrl } from "../../lib/api";
import { useTitle } from "../../lib/hooks";
import { usePhotos } from "../../lib/queries";

const TABS = [
  { value: "all", label: "All" },
  { value: "hotel", label: "The hotel" },
  { value: "rooms", label: "Rooms" },
  { value: "restaurant", label: "Restaurant" },
] as const;

type Tab = (typeof TABS)[number]["value"];

export default function GalleryPage() {
  useTitle("Gallery");
  const [params, setParams] = useSearchParams();
  const tab = (TABS.find((t) => t.value === params.get("show"))?.value ?? "all") as Tab;
  const photos = usePhotos("all");
  const [open, setOpen] = useState<number | null>(null);

  const list = (photos.data ?? []).filter((p) => tab === "all" || p.category === tab);

  return (
    <>
      <section className="dark">
        <div className="container page-hero">
          <h1 className="h1">Gallery</h1>
          <p className="lead">The rooms, the restaurant and the house.</p>
        </div>
      </section>
      <section className="container section" style={{ paddingTop: 40 }}>
        <div className="tabs" role="group" aria-label="Show photos of" style={{ marginBottom: 28 }}>
          {TABS.map((t) => (
            <button
              key={t.value}
              type="button"
              aria-pressed={tab === t.value}
              onClick={() => setParams(t.value === "all" ? {} : { show: t.value }, { replace: true })}
            >
              {t.label}
            </button>
          ))}
        </div>

        {photos.isPending && <Loading label="Loading photos…" />}
        {photos.isError && <ErrorNote message="We could not load the photos." onRetry={() => photos.refetch()} />}
        {photos.data && list.length === 0 && <Empty title="No photos here yet">Please check back soon.</Empty>}

        <ul className="photo-grid" style={{ listStyle: "none", padding: 0, margin: 0 }}>
          {list.map((p, i) => (
            <li key={p.key}>
              <button type="button" onClick={() => setOpen(i)} aria-label={`Open photo: ${p.caption || "photo"}`}>
                <img src={mediaUrl(p.thumb_url)} alt="" loading="lazy" width={p.width} height={p.height} />
                {p.caption && <span className="cap">{p.caption}</span>}
              </button>
            </li>
          ))}
        </ul>
        <Lightbox photos={list} index={open} onIndex={setOpen} onClose={() => setOpen(null)} />
      </section>
    </>
  );
}
