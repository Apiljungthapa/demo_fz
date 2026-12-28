import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { ConfirmDialog, ErrorNote, Field, Loading, Pagination, RoomVisual } from "../../components/ui";
import { api, errorMessage } from "../../lib/api";
import { KIND_LABEL, money } from "../../lib/format";
import { useDebounced, useTitle } from "../../lib/hooks";
import { useToast } from "../../lib/toast";
import type { AdminRoom, Page } from "../../lib/types";
import { ADMIN } from "../../config/admin";

const SORTS = [
  { value: "sort_order:asc", label: "Website order" },
  { value: "name:asc", label: "Name: A to Z" },
  { value: "price:asc", label: "Price: low to high" },
  { value: "price:desc", label: "Price: high to low" },
  { value: "capacity:desc", label: "Sleeps: most first" },
  { value: "created_at:desc", label: "Newest first" },
];

export default function AdminRoomsPage() {
  useTitle("Room types");
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const toast = useToast();
  const queryClient = useQueryClient();

  const [search, setSearch] = useState(params.get("q") ?? "");
  const q = useDebounced(search.trim());
  const state = params.get("state") ?? "all";
  const sortValue = params.get("sort") ?? "sort_order:asc";
  const page = Math.max(1, Number(params.get("page")) || 1);
  const [sort, order] = sortValue.split(":");
  const [toDelete, setToDelete] = useState<AdminRoom | null>(null);

  function update(changes: Record<string, string | null>) {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(changes)) {
      if (v) next.set(k, v);
      else next.delete(k);
    }
    if (!("page" in changes)) next.delete("page");
    setParams(next, { replace: true });
  }

  const rooms = useQuery({
    queryKey: ["admin", "rooms", { q, state, sort, order, page }],
    queryFn: () => api<Page<AdminRoom>>("/api/admin/rooms", { query: { q, state, sort, order, page, page_size: 25 } }),
    placeholderData: keepPreviousData,
  });

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: ["admin", "rooms"] });
    queryClient.invalidateQueries({ queryKey: ["rooms"] });
  };

  const toggle = useMutation({
    mutationFn: (room: AdminRoom) => api<AdminRoom>(`/api/admin/rooms/${room.id}`, { method: "PATCH", body: { is_active: !room.is_active } }),
    onSuccess: (room) => {
      refresh();
      toast.success(room.is_active ? `${room.name} is on the website again.` : `${room.name} is hidden from the website.`);
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  const remove = useMutation({
    mutationFn: (room: AdminRoom) => api<void>(`/api/admin/rooms/${room.id}`, { method: "DELETE" }),
    onSuccess: (_, room) => {
      refresh();
      toast.success(`${room.name} was deleted.`);
      setToDelete(null);
    },
    onError: (err) => {
      toast.error(errorMessage(err));
      setToDelete(null);
    },
  });

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Room types</h1>
          <p>Add room types (like Single, Double or Suite), set how many of each you have, change details and photos, or hide one from the website. Numbered rooms such as 101 are set up in Settings.</p>
        </div>
        <Link to={ADMIN + "/rooms/new"} className="btn btn-dark">
          Add a room type
        </Link>
      </div>

      <div className="panel" style={{ marginBottom: 16 }}>
        <div className="toolbar" style={{ marginBottom: 0 }}>
          <Field label="Search" className="grow">
            {(p) => <input {...p} type="search" placeholder="Room type name, description or beds" value={search} onChange={(e) => {
              setSearch(e.target.value);
              if (page !== 1) update({ page: null });
            }} />}
          </Field>
          <Field label="Show">
            {(p) => (
              <select {...p} value={state} onChange={(e) => update({ state: e.target.value === "all" ? null : e.target.value })}>
                <option value="all">All room types</option>
                <option value="active">On the website</option>
                <option value="hidden">Hidden</option>
              </select>
            )}
          </Field>
          <Field label="Sort by">
            {(p) => (
              <select {...p} value={sortValue} onChange={(e) => update({ sort: e.target.value === "sort_order:asc" ? null : e.target.value })}>
                {SORTS.map((s) => (
                  <option key={s.value} value={s.value}>
                    {s.label}
                  </option>
                ))}
              </select>
            )}
          </Field>
        </div>
      </div>

      <section className="panel panel-flush">
        {rooms.isPending && <Loading label="Loading room types…" />}
        {rooms.isError && (
          <div style={{ padding: 24 }}>
            <ErrorNote message={errorMessage(rooms.error)} onRetry={() => rooms.refetch()} />
          </div>
        )}
        {rooms.data && rooms.data.items.length === 0 && (
          <div style={{ padding: 24 }}>
            <div className="empty">
              <p className="h4">{q || state !== "all" ? "No room types match" : "No room types yet"}</p>
              <p className="muted" style={{ margin: "8px 0 16px" }}>
                {q || state !== "all" ? "Try another search." : "Add your first room type so guests can book it."}
              </p>
              <Link to={ADMIN + "/rooms/new"} className="btn btn-dark">
                Add a room type
              </Link>
            </div>
          </div>
        )}
        {rooms.data && rooms.data.items.length > 0 && (
          <div className="table-wrap" style={{ opacity: rooms.isFetching ? 0.6 : 1 }}>
            <table className="table table-stack">
              <thead>
                <tr>
                  <th scope="col">Photo</th>
                  <th scope="col">Room type</th>
                  <th scope="col" className="right">
                    Price a night
                  </th>
                  <th scope="col" className="right">
                    Sleeps
                  </th>
                  <th scope="col" className="right">
                    How
                    <br />
                    many
                  </th>
                  <th scope="col" className="right">
                    Upcoming
                    <br />
                    bookings
                  </th>
                  <th scope="col">Website</th>
                  <th scope="col">
                    <span className="visually-hidden">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {rooms.data.items.map((room) => (
                  <tr key={room.id} className="clickable" onClick={() => navigate(`${ADMIN}/rooms/${room.id}`)}>
                    <td data-label="">
                      <RoomVisual images={room.images} kind={room.kind} name={room.name} thumb className="thumb" />
                    </td>
                    <td data-label="Room type" style={{ minWidth: 128 }}>
                      <Link to={`${ADMIN}/rooms/${room.id}`} className="strong" onClick={(e) => e.stopPropagation()}>
                        {room.name}
                      </Link>
                      <div className="muted small">
                        {KIND_LABEL[room.kind]} · {room.images.length} {room.images.length === 1 ? "photo" : "photos"}
                      </div>
                    </td>
                    <td data-label="Price a night" className="right num strong">
                      {money(room.price_per_night)}
                    </td>
                    <td data-label="Sleeps" className="right num">
                      {room.capacity}
                    </td>
                    <td data-label="How many" className="right num">
                      {room.quantity}
                    </td>
                    <td data-label="Upcoming bookings" className="right num">
                      {room.upcoming_bookings}
                    </td>
                    <td data-label="Website">
                      <span className={`badge ${room.is_active ? "status-confirmed" : "status-checked_out"}`}>
                        {room.is_active ? "Shown" : "Hidden"}
                      </span>
                    </td>
                    <td data-label="" onClick={(e) => e.stopPropagation()}>
                      <div className="actions actions-wide-row">
                        <Link to={`${ADMIN}/rooms/${room.id}`} className="btn btn-outline btn-sm">
                          Edit
                        </Link>
                        <button type="button" className="btn btn-outline btn-sm" onClick={() => toggle.mutate(room)} disabled={toggle.isPending}>
                          {room.is_active ? "Hide" : "Show"}
                        </button>
                        <button type="button" className="btn btn-danger btn-sm" onClick={() => setToDelete(room)}>
                          Delete
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {rooms.data && (
          <div style={{ padding: "0 24px 20px" }}>
            <Pagination
              page={rooms.data.page}
              pages={rooms.data.pages}
              total={rooms.data.total}
              pageSize={rooms.data.page_size}
              onPage={(n) => update({ page: String(n) })}
            />
          </div>
        )}
      </section>

      <ConfirmDialog
        open={!!toDelete}
        title={`Delete ${toDelete?.name ?? "room"}?`}
        confirmLabel="Delete room"
        danger
        busy={remove.isPending}
        onConfirm={() => toDelete && remove.mutate(toDelete)}
        onCancel={() => setToDelete(null)}
      >
        This removes the room type and its photos for good. Room types that have bookings cannot be deleted; hide them instead.
      </ConfirmDialog>
    </>
  );
}
