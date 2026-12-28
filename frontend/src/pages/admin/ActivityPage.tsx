import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { RemoveLogsDialog, isRemovable, useCanRemoveLogs } from "../../components/RemoveLogs";
import { Empty, ErrorNote, Field, Loading, Pagination } from "../../components/ui";
import { api, errorMessage } from "../../lib/api";
import { formatDateTime } from "../../lib/dates";
import { useDebounced, useTitle } from "../../lib/hooks";
import type { AuditEntry, Page } from "../../lib/types";

const KINDS = [
  { value: "", label: "Everything" },
  { value: "auth", label: "Logins" },
  { value: "booking", label: "Bookings" },
  { value: "room", label: "Room types" },
  { value: "price", label: "Prices" },
  { value: "gallery", label: "Gallery" },
  { value: "menu", label: "Menu" },
  { value: "staff", label: "Staff accounts" },
  { value: "audit", label: "Removed log entries" },
];

const ROLE_LABEL: Record<AuditEntry["actor_role"], string> = { admin: "Admin", staff: "Staff", guest: "Guest", system: "System" };

/** The few fields that were sent with a change, as short text. */
function detailsText(details: AuditEntry["details"]): string {
  if (!details) return "";
  return Object.entries(details)
    .filter(([, value]) => value !== "" && value !== null)
    .map(([key, value]) => `${key.replace(/_/g, " ")}: ${typeof value === "object" ? JSON.stringify(value) : String(value)}`)
    .join(" · ");
}

export default function ActivityPage() {
  useTitle("Activity");
  const [kind, setKind] = useState("");
  const [search, setSearch] = useState("");
  const q = useDebounced(search);
  const [page, setPage] = useState(1);

  const canRemove = useCanRemoveLogs();
  const [ticked, setTicked] = useState<number[]>([]);
  const [removing, setRemoving] = useState<number[] | null>(null);

  useEffect(() => setPage(1), [kind, q]);
  useEffect(() => setTicked([]), [kind, q, page]);

  const log = useQuery({
    queryKey: ["admin", "audit", kind, q, page],
    queryFn: () => api<Page<AuditEntry>>("/api/admin/audit", { query: { kind: kind || undefined, q: q || undefined, page, page_size: 50 } }),
    placeholderData: keepPreviousData,
  });
  const removable = canRemove ? (log.data?.items ?? []).filter((e) => isRemovable(e.action)).map((e) => e.id) : [];
  const chosen = ticked.filter((id) => removable.includes(id)); // what is no longer on the screen is never removed
  const allChosen = removable.length > 0 && chosen.length === removable.length;

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Activity</h1>
          <p>Who did what, and when. Every login, failed login and change made by admins and staff is recorded here.{canRemove ? " You can remove entries about bookings; all others stay." : ""}</p>
        </div>
      </div>

      <section className="panel">
        <div className="filters-row" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 220px), 1fr))", gap: 16 }}>
          <Field label="Show">
            {(p) => (
              <select {...p} value={kind} onChange={(e) => setKind(e.target.value)}>
                {KINDS.map((k) => (
                  <option key={k.value} value={k.value}>
                    {k.label}
                  </option>
                ))}
              </select>
            )}
          </Field>
          <Field label="Search" hint="A name, an email, a booking reference or an address">
            {(p) => <input {...p} type="search" value={search} onChange={(e) => setSearch(e.target.value)} />}
          </Field>
        </div>
      </section>

      {log.isPending && <Loading label="Loading activity…" />}
      {log.isError && <ErrorNote message={errorMessage(log.error)} onRetry={() => log.refetch()} />}
      {log.data && log.data.items.length === 0 && <Empty title="Nothing here yet">Changes will appear as soon as someone makes one.</Empty>}

      {log.data && log.data.items.length > 0 && (
        <section className="panel" style={{ padding: 0 }}>
          {removable.length > 0 && (
            <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 16, padding: "14px 20px" }}>
              <label style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <input type="checkbox" checked={allChosen} onChange={() => setTicked(allChosen ? [] : removable)} />
                Select all booking entries on this page
              </label>
              <button type="button" className="btn btn-danger btn-sm" disabled={!chosen.length} onClick={() => setRemoving(chosen)}>
                Remove selected{chosen.length ? ` (${chosen.length})` : ""}
              </button>
            </div>
          )}
          <div className="table-wrap">
            <table className="table table-stack">
              <thead>
                <tr>
                  <th scope="col">When</th>
                  <th scope="col">Who</th>
                  <th scope="col">What happened</th>
                  <th scope="col">Address</th>
                </tr>
              </thead>
              <tbody>
                {log.data.items.map((e) => (
                  <tr key={e.id}>
                    <td data-label="When" className="small" style={{ whiteSpace: "nowrap" }}>
                      {removable.includes(e.id) && (
                        <input
                          type="checkbox"
                          style={{ marginRight: 8, verticalAlign: "middle" }}
                          aria-label={`Select: ${e.summary}`}
                          checked={ticked.includes(e.id)}
                          onChange={() => setTicked((all) => (all.includes(e.id) ? all.filter((x) => x !== e.id) : [...all, e.id]))}
                        />
                      )}
                      {formatDateTime(e.created_at)}
                    </td>
                    <td data-label="Who">
                      <div className="strong">{e.actor_name || e.actor_email || ROLE_LABEL[e.actor_role]}</div>
                      <div className="muted small" style={{ overflowWrap: "anywhere" }}>
                        {ROLE_LABEL[e.actor_role]}
                        {e.actor_email && e.actor_name ? ` · ${e.actor_email}` : ""}
                      </div>
                    </td>
                    <td data-label="What happened">
                      <div>{e.summary}</div>
                      {detailsText(e.details) && (
                        <div className="muted small" style={{ overflowWrap: "anywhere" }}>
                          {detailsText(e.details)}
                        </div>
                      )}
                    </td>
                    <td data-label="Address" className="small num">
                      {e.ip || "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div style={{ padding: "0 20px 20px" }}>
            <Pagination page={log.data.page} pages={log.data.pages} total={log.data.total} pageSize={log.data.page_size} onPage={setPage} />
          </div>
        </section>
      )}
      <RemoveLogsDialog ids={removing} onClose={() => setRemoving(null)} onRemoved={() => setTicked([])} />
    </>
  );
}
