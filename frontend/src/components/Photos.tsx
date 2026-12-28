import { useEffect, useRef, useState } from "react";
import { mediaUrl } from "../lib/api";
import { usePrefersReducedMotion } from "../lib/hooks";
import type { PublicPhoto } from "../lib/types";

/** The "Take a look inside" slideshow from the mockup. Moves on every 5 seconds unless paused. */
export function Carousel({ photos }: { photos: PublicPhoto[] }) {
  const [index, setIndex] = useState(0);
  const reduced = usePrefersReducedMotion();
  const [playing, setPlaying] = useState(!reduced);
  const n = photos.length;

  useEffect(() => {
    if (!playing || n < 2) return;
    const id = window.setInterval(() => setIndex((i) => (i + 1) % n), 5000);
    return () => window.clearInterval(id);
  }, [playing, n]);

  if (n === 0) return null;
  const current = photos[Math.min(index, n - 1)];

  return (
    <div aria-roledescription="carousel" aria-label="Photos of ForthPOS Demo Hotel">
      <div className="carousel-frame">
        <img src={mediaUrl(current.url)} alt={current.caption} width={current.width} height={current.height} />
        {n > 1 && (
          <>
            <button type="button" className="carousel-arrow prev" aria-label="Previous photo" onClick={() => setIndex((index + n - 1) % n)}>
              ‹
            </button>
            <button type="button" className="carousel-arrow next" aria-label="Next photo" onClick={() => setIndex((index + 1) % n)}>
              ›
            </button>
          </>
        )}
      </div>
      <div className="carousel-foot">
        <p aria-live={playing ? "off" : "polite"} style={{ fontSize: 18, fontWeight: 700 }}>
          {current.caption}
          <span className="muted" style={{ fontWeight: 400 }}>
            {"  "}
            {index + 1} of {n}
          </span>
        </p>
        {n > 1 && (
          <div className="row" style={{ gap: "4px 12px" }}>
            <div className="carousel-dots">
              {photos.map((p, i) => (
                <button
                  key={p.key}
                  type="button"
                  aria-label={`Show photo ${i + 1}: ${p.caption}`}
                  aria-pressed={i === index}
                  onClick={() => setIndex(i)}
                >
                  <span />
                </button>
              ))}
            </div>
            <button type="button" className="btn btn-outline btn-sm" onClick={() => setPlaying((p) => !p)} aria-label={playing ? "Pause slideshow" : "Play slideshow"}>
              {playing ? "Pause" : "Play"}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

/** Full-size photo viewer for the gallery. Arrow keys move, Esc closes. */
export function Lightbox({
  photos,
  index,
  onIndex,
  onClose,
}: {
  photos: PublicPhoto[];
  index: number | null;
  onIndex: (i: number) => void;
  onClose: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const open = index !== null && photos.length > 0;

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  const n = photos.length;
  const i = index ?? 0;
  const photo = photos[i];

  return (
    <dialog
      ref={ref}
      className="lightbox"
      aria-label="Photo viewer"
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onKeyDown={(e) => {
        if (e.key === "ArrowRight") onIndex((i + 1) % n);
        if (e.key === "ArrowLeft") onIndex((i + n - 1) % n);
      }}
      onClick={(e) => {
        if (e.target === ref.current) onClose();
      }}
    >
      {photo && (
        <>
          <div className="frame">
            <img src={mediaUrl(photo.url)} alt={photo.caption} />
            {n > 1 && (
              <>
                <button type="button" className="carousel-arrow prev" aria-label="Previous photo" onClick={() => onIndex((i + n - 1) % n)}>
                  ‹
                </button>
                <button type="button" className="carousel-arrow next" aria-label="Next photo" onClick={() => onIndex((i + 1) % n)}>
                  ›
                </button>
              </>
            )}
          </div>
          <div className="foot">
            <p>
              <strong>{photo.caption}</strong>
              <span style={{ color: "rgba(255, 255, 255, 0.7)" }}>
                {"  "}
                {i + 1} of {n}
              </span>
            </p>
            <button type="button" className="btn btn-light btn-sm" onClick={onClose} autoFocus>
              Close
            </button>
          </div>
        </>
      )}
    </dialog>
  );
}
