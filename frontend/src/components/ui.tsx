import { useEffect, useId, useRef, type ReactNode } from "react";
import { mediaUrl } from "../lib/api";
import { STATUS_LABEL } from "../lib/format";
import type { BookingStatus, RoomImage, RoomKind } from "../lib/types";

/* ----- Form field: label, control, hint and error wired together for screen readers ----- */

interface FieldProps {
  label: ReactNode;
  error?: string;
  hint?: ReactNode;
  optional?: boolean;
  required?: boolean;
  className?: string;
  children: (props: { id: string; "aria-invalid"?: boolean; "aria-describedby"?: string; "aria-required"?: boolean }) => ReactNode;
}

export function Field({ label, error, hint, optional, required, className, children }: FieldProps) {
  const id = useId();
  const hintId = hint ? `${id}-hint` : undefined;
  const errorId = error ? `${id}-error` : undefined;
  const describedBy = [hintId, errorId].filter(Boolean).join(" ") || undefined;
  return (
    <div className={`field ${className ?? ""}`}>
      <label htmlFor={id}>
        {label}
        {required && !optional && (
          <span className="req" title="Required">
            {" "}
            *<span className="visually-hidden"> (required)</span>
          </span>
        )}
        {optional && <span className="optional"> (optional)</span>}
      </label>
      {hint && (
        <span id={hintId} className="hint">
          {hint}
        </span>
      )}
      {children({ id, "aria-invalid": error ? true : undefined, "aria-describedby": describedBy, "aria-required": required && !optional ? true : undefined })}
      {error && (
        <span id={errorId} className="field-error">
          {error}
        </span>
      )}
    </div>
  );
}

/* ----- States ----- */

export function Loading({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="loading" role="status">
      {label}
    </div>
  );
}

export function ErrorNote({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="notice notice-error row" role="alert">
      <span>{message}</span>
      {onRetry && (
        <button type="button" className="btn btn-outline btn-sm" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <p className="h4">{title}</p>
      {children && <div className="muted" style={{ marginTop: 8 }}>{children}</div>}
    </div>
  );
}

/* ----- Room picture: the cover photo, or a placeholder until photos are added ----- */

/** Placeholder for a room that has no photos yet. */
export function NoPhoto({ label = "Photos coming soon" }: { label?: string }) {
  return (
    <div className="no-photo">
      <svg viewBox="0 0 24 24" width="40" height="40" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M3 19V6" />
        <path d="M3 15h18v4" />
        <path d="M21 15v-2.5A2.5 2.5 0 0 0 18.5 10H11v5" />
        <circle cx="7" cy="12" r="2" />
      </svg>
      <span>{label}</span>
    </div>
  );
}

export function RoomVisual({
  images,
  name,
  thumb = false,
  className = "room-visual",
}: {
  images: RoomImage[];
  /** Kept for callers; the placeholder is the same for every kind. */
  kind?: RoomKind;
  name: string;
  thumb?: boolean;
  className?: string;
}) {
  const cover = images[0];
  return (
    <div className={className}>
      {cover ? (
        <img
          src={mediaUrl(thumb ? cover.thumb_url : cover.url)}
          alt={cover.alt_text || name}
          width={cover.width}
          height={cover.height}
          loading="lazy"
          decoding="async"
        />
      ) : (
        <NoPhoto />
      )}
    </div>
  );
}

export function StatusBadge({ status }: { status: BookingStatus }) {
  return <span className={`badge status-${status}`}>{STATUS_LABEL[status]}</span>;
}

/* ----- Confirm dialog (native <dialog>, so focus and Esc work out of the box) ----- */

interface ConfirmProps {
  open: boolean;
  title: string;
  children?: ReactNode;
  confirmLabel: string;
  danger?: boolean;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

export function ConfirmDialog({ open, title, children, confirmLabel, danger, busy, onConfirm, onCancel }: ConfirmProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onCancel={(e) => {
        e.preventDefault();
        onCancel();
      }}
    >
      <div className="dialog-body">
        <h2 id={titleId} className="h4">
          {title}
        </h2>
        {children && <div className="muted">{children}</div>}
        <div className="dialog-actions">
          <button type="button" className="btn btn-outline" onClick={onCancel} disabled={busy}>
            Go back
          </button>
          <button type="button" className={`btn ${danger ? "btn-danger" : "btn-dark"}`} onClick={onConfirm} disabled={busy}>
            {busy ? "Working…" : confirmLabel}
          </button>
        </div>
      </div>
    </dialog>
  );
}

/* ----- Pagination ----- */

export function Pagination({
  page,
  pages,
  total,
  pageSize,
  onPage,
}: {
  page: number;
  pages: number;
  total: number;
  pageSize: number;
  onPage: (page: number) => void;
}) {
  if (total === 0) return null;
  const from = (page - 1) * pageSize + 1;
  const to = Math.min(total, page * pageSize);
  const numbers = Array.from(new Set([1, page - 1, page, page + 1, pages]))
    .filter((n) => n >= 1 && n <= pages)
    .sort((a, b) => a - b);
  return (
    <nav className="pager" aria-label="Pages">
      <span className="muted">
        Showing {from}–{to} of {total}
      </span>
      {pages > 1 && (
        <div className="pages">
          <button type="button" className="btn btn-outline btn-sm" disabled={page <= 1} onClick={() => onPage(page - 1)}>
            Previous
          </button>
          {numbers.map((n, i) => (
            <span key={n} className="row" style={{ gap: 6 }}>
              {i > 0 && n - numbers[i - 1] > 1 && <span aria-hidden="true">…</span>}
              <button
                type="button"
                className="btn btn-outline btn-sm"
                aria-current={n === page ? "page" : undefined}
                onClick={() => onPage(n)}
              >
                {n}
              </button>
            </span>
          ))}
          <button type="button" className="btn btn-outline btn-sm" disabled={page >= pages} onClick={() => onPage(page + 1)}>
            Next
          </button>
        </div>
      )}
    </nav>
  );
}

/** A pop-up form (native <dialog>, so focus and Esc work out of the box). */
export function Modal({ open, title, onClose, children }: { open: boolean; title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);
  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      className="wide-dialog"
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
    >
      {open && (
        <div className="dialog-body">
          <h2 id={titleId} className="h4">
            {title}
          </h2>
          {children}
        </div>
      )}
    </dialog>
  );
}
