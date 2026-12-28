import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";
import { ConfirmDialog, Empty, ErrorNote, Field, Loading, Modal, Pagination } from "../../components/ui";
import { ApiError, api, errorMessage } from "../../lib/api";
import { addDays, formatDateTime } from "../../lib/dates";
import { useTitle } from "../../lib/hooks";
import { useToast } from "../../lib/toast";
import type {
  BiometricAttendance,
  BiometricCheck,
  BiometricDevice,
  BiometricPage as Paged,
  BiometricScan,
  BiometricSyncResult,
  BiometricUser,
} from "../../lib/types";

type Tab = "devices" | "users" | "attendance";
const PAGE_SIZE = 25;
const KEY = ["admin", "biometric"] as const;

const STATUS_CLASS = { online: "status-confirmed", offline: "status-cancelled", unknown: "status-pending" } as const;

function time(iso: string | null) {
  return iso ? formatDateTime(iso) : "—";
}

const SHIFT = {
  complete: { label: "Complete", className: "status-confirmed" },
  working: { label: "At work", className: "status-checked_in" },
  missed_checkout: { label: "Missed check-out", className: "status-cancelled" },
} as const;

/** "2026-12-28T06:00" for a datetime-local input, in this computer's time */
function toLocalInput(d: Date) {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export default function BiometricPage() {
  useTitle("Biometric");
  const [tab, setTab] = useState<Tab>("devices");
  const devices = useQuery({ queryKey: [...KEY, "devices"], queryFn: () => api<BiometricDevice[]>("/api/admin/biometric/devices") });

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Biometric</h1>
          <p>Fingerprint devices, the people on them, and their attendance. Fingers are enrolled on the device itself.</p>
        </div>
      </div>

      <div className="status-tabs" role="group" aria-label="Biometric sections">
        {(["devices", "users", "attendance"] as const).map((t) => (
          <button key={t} type="button" aria-pressed={tab === t} onClick={() => setTab(t)}>
            {t === "devices" ? "Devices" : t === "users" ? "People" : "Attendance"}
          </button>
        ))}
      </div>

      {devices.isPending && <Loading label="Loading devices…" />}
      {devices.isError && <ErrorNote message={errorMessage(devices.error)} onRetry={() => devices.refetch()} />}
      {devices.data && tab === "devices" && <Devices devices={devices.data} />}
      {devices.data && tab === "users" && <Users devices={devices.data} />}
      {devices.data && tab === "attendance" && <Attendance devices={devices.data} />}
    </>
  );
}

/* ----- Devices ----- */

function Devices({ devices }: { devices: BiometricDevice[] }) {
  const toast = useToast();
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState<BiometricDevice | "new" | null>(null);
  const [removing, setRemoving] = useState<BiometricDevice | null>(null);
  const refresh = () => queryClient.invalidateQueries({ queryKey: KEY });
  const fail = (err: unknown) => {
    toast.error(errorMessage(err));
    refresh(); // the device may now be marked offline
  };

  const test = useMutation({
    mutationFn: (d: BiometricDevice) => api<BiometricCheck>(`/api/admin/biometric/devices/${d.id}/test`, { method: "POST" }),
    onSuccess: (r) => {
      refresh();
      if (r.ok) toast.success(`Connected: ${r.detail}`);
      else toast.error(r.detail);
    },
    onError: fail,
  });
  const sync = useMutation({
    mutationFn: (d: BiometricDevice) => api<BiometricSyncResult>(`/api/admin/biometric/devices/${d.id}/sync`, { method: "POST" }),
    onSuccess: (r) => {
      refresh();
      toast.success(
        `Synced. ${r.users_from_device} new from the device, ${r.users_sent_to_device} sent to it, ${r.attendance_added} attendance updates.`,
      );
    },
    onError: fail,
  });
  const toggle = useMutation({
    mutationFn: (d: BiometricDevice) => api<BiometricDevice>(`/api/admin/biometric/devices/${d.id}`, { method: "PATCH", body: { is_active: !d.is_active } }),
    onSuccess: refresh,
    onError: fail,
  });
  const remove = useMutation({
    mutationFn: (d: BiometricDevice) => api<void>(`/api/admin/biometric/devices/${d.id}`, { method: "DELETE" }),
    onSuccess: () => {
      refresh();
      toast.success("Device removed.");
      setRemoving(null);
    },
    onError: (err) => {
      fail(err);
      setRemoving(null);
    },
  });

  return (
    <>
      <div style={{ display: "flex", justifyContent: "flex-end", alignItems: "center", marginBottom: 16 }}>
        <button type="button" className="btn btn-dark btn-sm" onClick={() => setEditing("new")}>
          Add device
        </button>
      </div>
      {devices.length === 0 && <Empty title="No devices yet">Add the fingerprint terminal by its network address, or by its serial number if it connects to the website itself (ADMS).</Empty>}
      {devices.length > 0 && (
        <section className="panel">
          <ul className="menu-admin-list staff-list">
            {devices.map((d) => (
              <li key={d.id} className={d.is_active ? "" : "off"} style={{ gridTemplateColumns: "minmax(0, 1fr) auto auto" }}>
                <div className="text">
                  <div className="strong">
                    {d.name} {d.location && <span className="muted small">· {d.location}</span>}
                  </div>
                  <div className="muted small" style={{ overflowWrap: "anywhere" }}>
                    {d.mode === "push" ? `Push (ADMS) · serial ${d.serial_number}` : `${d.ip_address}:${d.port}`} · {d.user_count} {d.user_count === 1 ? "person" : "people"} · {d.mode === "push" ? `Last contact ${time(d.last_seen_at)}` : `Last sync ${time(d.last_sync_at)}`}
                    {d.mode === "push" && d.pending_commands > 0 && ` · ${d.pending_commands} ${d.pending_commands === 1 ? "change" : "changes"} waiting for the device`}
                  </div>
                  {(d.status === "offline" || d.mode === "push") && d.last_error && <div className="small" style={{ color: "var(--danger, #b42318)" }}>{d.last_error}</div>}
                </div>
                <span className={`badge ${STATUS_CLASS[d.status]}`}>{d.is_active ? d.status : "switched off"}</span>
                <div className="row actions">
                  <button type="button" className="btn btn-outline btn-sm" disabled={test.isPending} onClick={() => test.mutate(d)}>
                    Test
                  </button>
                  <button type="button" className="btn btn-outline btn-sm" disabled={!d.is_active || sync.isPending} onClick={() => sync.mutate(d)}>
                    {sync.isPending && sync.variables?.id === d.id ? "Syncing…" : "Sync now"}
                  </button>
                  <button type="button" className="btn btn-outline btn-sm" onClick={() => setEditing(d)}>
                    Edit
                  </button>
                  <button type="button" className="btn btn-outline btn-sm" disabled={toggle.isPending} onClick={() => toggle.mutate(d)}>
                    {d.is_active ? "Switch off" : "Switch on"}
                  </button>
                  <button type="button" className="btn btn-danger btn-sm" onClick={() => setRemoving(d)}>
                    Remove
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      <DeviceForm device={editing} onClose={() => setEditing(null)} onSaved={refresh} />
      <ConfirmDialog
        open={!!removing}
        title={`Remove ${removing?.name ?? ""}?`}
        confirmLabel="Remove device"
        danger
        busy={remove.isPending}
        onConfirm={() => removing && remove.mutate(removing)}
        onCancel={() => setRemoving(null)}
      >
        This deletes the device, its people and all their attendance from the website. The terminal itself is not touched.
      </ConfirmDialog>
    </>
  );
}

function DeviceForm({ device, onClose, onSaved }: { device: BiometricDevice | "new" | null; onClose: () => void; onSaved: () => void }) {
  const toast = useToast();
  const existing = device && device !== "new" ? device : null;
  const blank = { name: "", mode: "push" as BiometricDevice["mode"], ip_address: "", port: "4370", serial_number: "", location: "" };
  const [form, setForm] = useState(blank);
  const [errors, setErrors] = useState<Record<string, string>>({});

  useEffect(() => {
    if (device) {
      setForm(
        existing
          ? {
              name: existing.name,
              mode: existing.mode,
              ip_address: existing.ip_address ?? "",
              port: String(existing.port),
              serial_number: existing.serial_number ?? "",
              location: existing.location,
            }
          : blank,
      );
      setErrors({});
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [device, existing]);

  const save = useMutation({
    mutationFn: () => {
      const push = form.mode === "push";
      const body = {
        name: form.name.trim(),
        mode: form.mode,
        location: form.location.trim(),
        ...(push ? { serial_number: form.serial_number.trim() } : { ip_address: form.ip_address.trim(), port: Number(form.port) }),
      };
      return existing
        ? api<BiometricDevice>(`/api/admin/biometric/devices/${existing.id}`, { method: "PATCH", body })
        : api<BiometricDevice>("/api/admin/biometric/devices", { method: "POST", body });
    },
    onSuccess: (d) => {
      onSaved();
      toast.success(
        existing
          ? `${d.name} saved.`
          : d.mode === "push"
            ? `${d.name} added. It shows as online once the device contacts the website.`
            : `${d.name} added. Press “Test” to check the connection.`,
      );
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
    if (!form.name.trim()) found.name = "Enter a name.";
    if (form.mode === "push") {
      if (!/^[A-Za-z0-9_-]{1,50}$/.test(form.serial_number.trim())) found.serial_number = "Enter the serial number shown on the device.";
    } else {
      if (!form.ip_address.trim()) found.ip_address = "Enter the device's IP address.";
      const port = Number(form.port);
      if (!Number.isInteger(port) || port < 1 || port > 65535) found.port = "Use a number from 1 to 65535.";
    }
    setErrors(found);
    if (!Object.keys(found).length) save.mutate();
  }
  const set = (key: keyof typeof form, value: string) => setForm((f) => ({ ...f, [key]: value }));

  return (
    <Modal open={!!device} title={existing ? "Edit device" : "Add device"} onClose={onClose}>
      <form onSubmit={submit} noValidate className="stack">
        <Field required label="Name" error={errors.name}>
          {(p) => <input {...p} value={form.name} maxLength={100} onChange={(e) => set("name", e.target.value)} autoFocus />}
        </Field>
        <Field required label="How it connects" error={errors.mode}>
          {(p) => (
            <select {...p} value={form.mode} onChange={(e) => set("mode", e.target.value)}>
              <option value="push">Push (ADMS): the device connects to the website</option>
              <option value="pull">Direct: the website connects to the device</option>
            </select>
          )}
        </Field>
        {form.mode === "push" ? (
          <>
            <Field required label="Serial number" error={errors.serial_number} hint="On the device: Menu → System Info → Device Info.">
              {(p) => <input {...p} value={form.serial_number} maxLength={50} onChange={(e) => set("serial_number", e.target.value)} autoComplete="off" />}
            </Field>
            <p className="muted small" style={{ margin: 0 }}>
              On the device, under Comm → Cloud Server Setting: server address {window.location.hostname}, port 443 with HTTPS on (or this
              server&apos;s IP address with port 80 and HTTPS off), proxy off.
            </p>
          </>
        ) : (
          <>
            <Field required label="IP address" error={errors.ip_address} hint="For example 192.168.1.50. The server must be able to reach it.">
              {(p) => <input {...p} value={form.ip_address} onChange={(e) => set("ip_address", e.target.value)} autoComplete="off" />}
            </Field>
            <Field required label="Port" error={errors.port} hint="ZKTeco devices use 4370.">
              {(p) => <input {...p} inputMode="numeric" value={form.port} onChange={(e) => set("port", e.target.value)} />}
            </Field>
          </>
        )}
        <Field label="Location" optional error={errors.location}>
          {(p) => <input {...p} value={form.location} maxLength={100} onChange={(e) => set("location", e.target.value)} />}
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

/* ----- People ----- */

function Users({ devices }: { devices: BiometricDevice[] }) {
  const toast = useToast();
  const queryClient = useQueryClient();
  const [deviceId, setDeviceId] = useState("");
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [adding, setAdding] = useState(false);
  const [renaming, setRenaming] = useState<BiometricUser | null>(null);
  const [removing, setRemoving] = useState<BiometricUser | null>(null);

  useEffect(() => {
    const t = setTimeout(() => {
      setSearch(q.trim());
      setPage(1);
    }, 300);
    return () => clearTimeout(t);
  }, [q]);

  const users = useQuery({
    queryKey: [...KEY, "users", deviceId, search, page],
    queryFn: () => api<Paged<BiometricUser>>("/api/admin/biometric/users", { query: { device_id: deviceId, q: search, page, page_size: PAGE_SIZE } }),
    placeholderData: (prev) => prev,
  });
  const refresh = () => queryClient.invalidateQueries({ queryKey: KEY });
  const fail = (err: unknown) => toast.error(errorMessage(err));

  const remove = useMutation({
    mutationFn: (u: BiometricUser) => api<void>(`/api/admin/biometric/users/${u.id}`, { method: "DELETE" }),
    onSuccess: () => {
      refresh();
      toast.success("Person deleted and removed from the device.");
      setRemoving(null);
    },
    onError: (err) => {
      fail(err);
      setRemoving(null);
    },
  });

  const usable = devices.filter((d) => d.is_active);

  return (
    <>
      <div style={{ display: "flex", gap: 12, flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", marginBottom: 16 }}>
        <div style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "center" }}>
          <input type="search" placeholder="Search by name" aria-label="Search by name" value={q} onChange={(e) => setQ(e.target.value)} />
          <DeviceSelect devices={devices} value={deviceId} onChange={(v) => { setDeviceId(v); setPage(1); }} />
        </div>
        <button type="button" className="btn btn-dark btn-sm" style={{ flex: "0 0 auto" }} disabled={usable.length === 0} onClick={() => setAdding(true)} title={usable.length === 0 ? "Add a device first" : undefined}>
          Add person
        </button>
      </div>

      {users.isPending && <Loading label="Loading people…" />}
      {users.isError && <ErrorNote message={errorMessage(users.error)} onRetry={() => users.refetch()} />}
      {users.data && users.data.total === 0 && <Empty title="No people found">Add someone, or press “Sync now” on a device to read the people already on it.</Empty>}
      {users.data && users.data.total > 0 && (
        <section className="panel panel-flush">
          <div className="table-wrap" style={{ opacity: users.isFetching ? 0.6 : 1 }}>
            <table className="table table-stack">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Device</th>
                  <th>Number</th>
                  <th>Status</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {users.data.items.map((u) => (
                  <tr key={u.id}>
                    <td data-label="Name" className="strong">{u.name}</td>
                    <td data-label="Device">{u.device_name}</td>
                    <td data-label="Number">{u.device_uid}</td>
                    <td data-label="Status">
                      <span className={`badge ${u.on_device ? "status-confirmed" : "status-pending"}`}>{u.on_device ? "On device" : "Not on device"}</span>
                    </td>
                    <td>
                      <div className="row actions">
                        <button type="button" className="btn btn-outline btn-sm" onClick={() => setRenaming(u)}>
                          Rename
                        </button>
                        <button type="button" className="btn btn-danger btn-sm" onClick={() => setRemoving(u)}>
                          Delete
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination page={users.data.page} pages={users.data.pages} total={users.data.total} pageSize={PAGE_SIZE} onPage={setPage} />
        </section>
      )}

      <AddUser open={adding} devices={usable} onClose={() => setAdding(false)} onSaved={refresh} />
      <RenameUser user={renaming} onClose={() => setRenaming(null)} onSaved={refresh} />
      <ConfirmDialog
        open={!!removing}
        title={`Delete ${removing?.name ?? ""}?`}
        confirmLabel="Delete person"
        danger
        busy={remove.isPending}
        onConfirm={() => removing && remove.mutate(removing)}
        onCancel={() => setRemoving(null)}
      >
        They are removed from the device with their fingerprint, so their finger stops working at once, and all their attendance is deleted. To let them scan again later, add them again and they enroll their finger on the device.
      </ConfirmDialog>
    </>
  );
}

function DeviceSelect({ devices, value, onChange }: { devices: BiometricDevice[]; value: string; onChange: (v: string) => void }) {
  return (
    <select aria-label="Device" value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">All devices</option>
      {devices.map((d) => (
        <option key={d.id} value={d.id}>
          {d.name}
        </option>
      ))}
    </select>
  );
}

function AddUser({ open, devices, onClose, onSaved }: { open: boolean; devices: BiometricDevice[]; onClose: () => void; onSaved: () => void }) {
  const toast = useToast();
  const [form, setForm] = useState({ device_id: "", name: "", device_uid: "" });
  const [errors, setErrors] = useState<Record<string, string>>({});

  useEffect(() => {
    if (open) {
      setForm({ device_id: devices[0] ? String(devices[0].id) : "", name: "", device_uid: "" });
      setErrors({});
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const save = useMutation({
    mutationFn: () =>
      api<BiometricUser>("/api/admin/biometric/users", {
        method: "POST",
        body: { device_id: Number(form.device_id), name: form.name.trim(), device_uid: form.device_uid ? Number(form.device_uid) : null },
      }),
    onSuccess: (u) => {
      onSaved();
      toast.success(
        u.on_device
          ? `${u.name} was added as number ${u.device_uid}. They can now enroll their finger on the device.`
          : `${u.name} was added as number ${u.device_uid}. The device receives them within a minute; then they enroll their finger on it.`,
      );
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
    if (!form.device_id) found.device_id = "Choose a device.";
    if (!form.name.trim()) found.name = "Enter their name.";
    if (form.device_uid && !/^\d+$/.test(form.device_uid)) found.device_uid = "Use a whole number from 1 to 65535.";
    setErrors(found);
    if (!Object.keys(found).length) save.mutate();
  }

  return (
    <Modal open={open} title="Add person" onClose={onClose}>
      <form onSubmit={submit} noValidate className="stack">
        <Field required label="Device" error={errors.device_id}>
          {(p) => (
            <select {...p} value={form.device_id} onChange={(e) => setForm((f) => ({ ...f, device_id: e.target.value }))}>
              {devices.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field required label="Name" error={errors.name}>
          {(p) => <input {...p} value={form.name} maxLength={100} onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))} autoFocus />}
        </Field>
        <Field label="Number on the device" optional error={errors.device_uid} hint="Leave empty to use the next free number.">
          {(p) => <input {...p} inputMode="numeric" value={form.device_uid} onChange={(e) => setForm((f) => ({ ...f, device_uid: e.target.value }))} />}
        </Field>
        <div className="dialog-actions">
          <button type="button" className="btn btn-outline" onClick={onClose} disabled={save.isPending}>
            Cancel
          </button>
          <button type="submit" className="btn btn-dark" disabled={save.isPending}>
            {save.isPending ? "Sending to device…" : "Add person"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

function RenameUser({ user, onClose, onSaved }: { user: BiometricUser | null; onClose: () => void; onSaved: () => void }) {
  const toast = useToast();
  const [name, setName] = useState("");
  const [error, setError] = useState<string | undefined>();

  useEffect(() => {
    if (user) {
      setName(user.name);
      setError(undefined);
    }
  }, [user]);

  const save = useMutation({
    mutationFn: () => api<BiometricUser>(`/api/admin/biometric/users/${user?.id}`, { method: "PATCH", body: { name: name.trim() } }),
    onSuccess: () => {
      onSaved();
      toast.success("Name saved.");
      onClose();
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return setError("Enter a name.");
    save.mutate();
  }

  return (
    <Modal open={!!user} title="Rename" onClose={onClose}>
      <form onSubmit={submit} noValidate className="stack">
        <Field required label="Name" error={error}>
          {(p) => <input {...p} value={name} maxLength={100} onChange={(e) => setName(e.target.value)} autoFocus />}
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

/* ----- Attendance ----- */

function Attendance({ devices }: { devices: BiometricDevice[] }) {
  const [deviceId, setDeviceId] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [page, setPage] = useState(1);
  const [fixing, setFixing] = useState<BiometricAttendance | null>(null);

  const rows = useQuery({
    queryKey: [...KEY, "attendance", deviceId, from, to, page],
    queryFn: () =>
      api<Paged<BiometricAttendance>>("/api/admin/biometric/attendance", {
        query: { device_id: deviceId, date_from: from, date_to: to, page, page_size: PAGE_SIZE },
      }),
    placeholderData: (prev) => prev,
  });

  return (
    <>
      <div style={{ display: "flex", gap: 12, flexWrap: "wrap", marginBottom: 16 }}>
        <DeviceSelect devices={devices} value={deviceId} onChange={(v) => { setDeviceId(v); setPage(1); }} />
        <input type="date" aria-label="From date" value={from} onChange={(e) => { setFrom(e.target.value); setPage(1); }} />
        <input type="date" aria-label="To date" value={to} onChange={(e) => { setTo(e.target.value); setPage(1); }} />
      </div>
      {rows.isPending && <Loading label="Loading attendance…" />}
      {rows.isError && <ErrorNote message={errorMessage(rows.error)} onRetry={() => rows.refetch()} />}
      <p className="muted small" style={{ marginTop: 0 }}>
        Scans pair in order: check-in, check-out, check-in… A night shift counts on the day it started. A scan 14 hours or more after a
        check-in starts a new shift, and the old one shows “Missed check-out”: use Fix to add the time they left.
      </p>
      {rows.data && rows.data.total === 0 && <Empty title="No attendance yet">Scans from push (ADMS) devices appear by themselves; for other devices press “Sync now”.</Empty>}
      {rows.data && rows.data.total > 0 && (
        <section className="panel panel-flush">
          <div className="table-wrap" style={{ opacity: rows.isFetching ? 0.6 : 1 }}>
            <table className="table table-stack">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Name</th>
                  <th>Device</th>
                  <th>Check-in</th>
                  <th>Check-out</th>
                  <th>Hours</th>
                  <th>Status</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {rows.data.items.map((r) => (
                  <tr key={r.id}>
                    <td data-label="Date">{r.day}</td>
                    <td data-label="Name" className="strong">{r.user_name}</td>
                    <td data-label="Device">{r.device_name}</td>
                    <td data-label="Check-in">{time(r.check_in)}</td>
                    <td data-label="Check-out">{time(r.check_out)}</td>
                    <td data-label="Hours">{r.hours === null ? "—" : `${r.hours.toFixed(2)} h`}</td>
                    <td data-label="Status">
                      <span className={`badge ${SHIFT[r.status].className}`}>{SHIFT[r.status].label}</span>
                      {r.source === "manual" && <div className="muted small">Fixed by an admin</div>}
                    </td>
                    <td>
                      <button type="button" className="btn btn-outline btn-sm" onClick={() => setFixing(r)}>
                        Fix
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination page={rows.data.page} pages={rows.data.pages} total={rows.data.total} pageSize={PAGE_SIZE} onPage={setPage} />
        </section>
      )}
      <FixShift shift={fixing} onClose={() => setFixing(null)} />
    </>
  );
}

/** Fix a shift: add the scan the person forgot, or stop counting one that was a mistake. The shifts are then worked out again. */
function FixShift({ shift, onClose }: { shift: BiometricAttendance | null; onClose: () => void }) {
  const toast = useToast();
  const queryClient = useQueryClient();
  const [at, setAt] = useState("");
  const [error, setError] = useState<string | undefined>();

  useEffect(() => {
    if (shift) {
      // a good guess for a missed check-out: eight hours after the check-in
      setAt(shift.check_out ? "" : toLocalInput(new Date(new Date(shift.check_in).getTime() + 8 * 3600_000)));
      setError(undefined);
    }
  }, [shift]);

  // the day before to the day after: a night shift's scans are on two days
  const range = shift ? { date_from: addDays(shift.day, -1), date_to: addDays(shift.day, 1) } : null;
  const scans = useQuery({
    queryKey: [...KEY, "scans", shift?.user_id, range?.date_from],
    queryFn: () => api<BiometricScan[]>(`/api/admin/biometric/users/${shift?.user_id}/scans`, { query: range ?? {} }),
    enabled: !!shift,
  });
  const refresh = () => queryClient.invalidateQueries({ queryKey: KEY });

  const add = useMutation({
    mutationFn: () => api<BiometricScan>(`/api/admin/biometric/users/${shift?.user_id}/scans`, { method: "POST", body: { at: new Date(at).toISOString() } }),
    onSuccess: () => {
      refresh();
      toast.success("Scan added. The shifts were worked out again.");
      setAt("");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const toggle = useMutation({
    mutationFn: (s: BiometricScan) => api<BiometricScan>(`/api/admin/biometric/scans/${s.id}`, { method: "PATCH", body: { ignored: !s.ignored } }),
    onSuccess: (s) => {
      refresh();
      toast.success(s.ignored ? "That scan no longer counts." : "That scan counts again.");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!at || Number.isNaN(new Date(at).getTime())) return setError("Choose the date and time.");
    if (new Date(at).getTime() > Date.now()) return setError("That time is in the future.");
    setError(undefined);
    add.mutate();
  }

  return (
    <Modal open={!!shift} title={`Fix attendance: ${shift?.user_name ?? ""}`} onClose={onClose}>
      {shift && (
        <div className="stack">
          <p className="muted small" style={{ margin: 0 }}>
            Shift of {shift.day}: in {time(shift.check_in)}, out {time(shift.check_out)}.{" "}
            <span className={`badge ${SHIFT[shift.status].className}`}>{SHIFT[shift.status].label}</span>
          </p>

          <div>
            <div className="strong" style={{ marginBottom: 8 }}>Scans from {range?.date_from} to {range?.date_to}</div>
            {scans.isPending && <Loading label="Loading scans…" />}
            {scans.isError && <ErrorNote message={errorMessage(scans.error)} onRetry={() => scans.refetch()} />}
            {scans.data && scans.data.length === 0 && <p className="muted small">No scans.</p>}
            {scans.data && scans.data.length > 0 && (
              <ul className="menu-admin-list" style={{ margin: 0 }}>
                {scans.data.map((s) => (
                  <li key={s.id} style={{ gridTemplateColumns: "minmax(0, 1fr) auto", opacity: s.ignored ? 0.55 : 1 }}>
                    <div className="text">
                      <div style={{ textDecoration: s.ignored ? "line-through" : undefined }}>{time(s.at)}</div>
                      <div className="muted small">
                        {s.source === "manual" ? "Added by an admin" : "From the device"}
                        {s.ignored && " · not counted"}
                      </div>
                    </div>
                    <button type="button" className="btn btn-outline btn-sm" disabled={toggle.isPending} onClick={() => toggle.mutate(s)}>
                      {s.ignored ? "Count again" : "Don't count"}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <form onSubmit={submit} noValidate className="stack">
            <Field label="Add a scan they forgot" error={error} hint="For example the time they left. It is paired with the other scans like a real one.">
              {(p) => <input {...p} type="datetime-local" value={at} onChange={(e) => setAt(e.target.value)} />}
            </Field>
            <div className="dialog-actions">
              <button type="button" className="btn btn-outline" onClick={onClose}>
                Close
              </button>
              <button type="submit" className="btn btn-dark" disabled={add.isPending || !at}>
                {add.isPending ? "Adding…" : "Add scan"}
              </button>
            </div>
          </form>
        </div>
      )}
    </Modal>
  );
}
