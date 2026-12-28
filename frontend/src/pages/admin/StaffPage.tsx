import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";
import { ConfirmDialog, Empty, ErrorNote, Field, Loading, Modal } from "../../components/ui";
import { ADMIN, STAFF_LOGIN } from "../../config/admin";
import { ApiError, api, errorMessage } from "../../lib/api";
import { formatDateTime } from "../../lib/dates";
import { useTitle } from "../../lib/hooks";
import { useToast } from "../../lib/toast";
import type { StaffMember, StaffOptions, UserType } from "../../lib/types";
import { useAuth } from "../../lib/auth";

export default function StaffPage() {
  useTitle("Staff");
  const toast = useToast();
  const queryClient = useQueryClient();
  const staff = useQuery({ queryKey: ["admin", "staff"], queryFn: () => api<StaffMember[]>("/api/admin/staff") });
  const options = useQuery({ queryKey: ["admin", "staff", "options"], queryFn: () => api<StaffOptions>("/api/admin/staff/options") });
  const me = useAuth().admin;

  const [adding, setAdding] = useState(false);
  const [resetFor, setResetFor] = useState<StaffMember | null>(null);
  const [accessFor, setAccessFor] = useState<StaffMember | null>(null);
  const [removing, setRemoving] = useState<StaffMember | null>(null);

  const refresh = () => queryClient.invalidateQueries({ queryKey: ["admin", "staff"] });
  const fail = (err: unknown) => toast.error(errorMessage(err));

  const toggle = useMutation({
    mutationFn: (m: StaffMember) => api<StaffMember>(`/api/admin/staff/${m.id}`, { method: "PATCH", body: { is_active: !m.is_active } }),
    onSuccess: (m) => {
      refresh();
      toast.success(m.is_active ? `${m.full_name} can log in again.` : `${m.full_name} is paused and cannot log in.`);
    },
    onError: fail,
  });
  const remove = useMutation({
    mutationFn: (m: StaffMember) => api<void>(`/api/admin/staff/${m.id}`, { method: "DELETE" }),
    onSuccess: () => {
      refresh();
      toast.success("Account deleted.");
      setRemoving(null);
    },
    onError: (err) => {
      fail(err);
      setRemoving(null);
    },
  });

  const list = staff.data ?? [];
  const loginAddress = `${window.location.origin}${STAFF_LOGIN}`;

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Staff</h1>
          <p>
            Choose a type for each person, then tick or untick the parts they may open. Owners log in at{" "}
            <strong style={{ overflowWrap: "anywhere" }}>{`${window.location.origin}${ADMIN}/login`}</strong>, everyone else at{" "}
            <strong style={{ overflowWrap: "anywhere" }}>{loginAddress}</strong>
          </p>
        </div>
        <button type="button" className="btn btn-dark" onClick={() => setAdding(true)} disabled={!options.data}>
          Add person
        </button>
      </div>

      {staff.isPending && <Loading label="Loading staff…" />}
      {staff.isError && <ErrorNote message={errorMessage(staff.error)} onRetry={() => staff.refetch()} />}
      {staff.data && list.length === 0 && <Empty title="No other accounts yet">Add one for each person who should log in.</Empty>}

      {list.length > 0 && (
        <section className="panel">
          <ul className="menu-admin-list staff-list">
            {list.map((m) => (
              <li key={m.id} className={m.is_active ? "" : "off"} style={{ gridTemplateColumns: "minmax(0, 1fr) auto auto" }}>
                <div className="text">
                  <div className="strong">{m.full_name}</div>
                  <div className="muted small" style={{ overflowWrap: "anywhere" }}>
                    {m.email} · {m.last_login_at ? `Last login ${formatDateTime(m.last_login_at)}` : "Never logged in"}
                  </div>
                  <div className="muted small">{typeLabel(options.data, m.user_type)} · {m.role === "admin" ? "Everything" : `${m.permissions.length} parts`}</div>
                </div>
                <span className={`badge ${m.is_active ? "status-confirmed" : "status-cancelled"}`}>{m.is_active ? "Active" : "Paused"}</span>
                <div className="row actions">
                  {m.role !== "admin" && (
                    <button type="button" className="btn btn-outline btn-sm" onClick={() => setAccessFor(m)}>
                      Access
                    </button>
                  )}
                  <button type="button" className="btn btn-outline btn-sm" onClick={() => setResetFor(m)}>
                    New password
                  </button>
                  {m.id !== me?.id && (
                    <>
                      <button type="button" className="btn btn-outline btn-sm" disabled={toggle.isPending} onClick={() => toggle.mutate(m)}>
                        {m.is_active ? "Pause" : "Resume"}
                      </button>
                      <button type="button" className="btn btn-danger btn-sm" onClick={() => setRemoving(m)}>
                        Delete
                      </button>
                    </>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      <AddStaff open={adding} options={options.data} onClose={() => setAdding(false)} onSaved={refresh} />
      <EditAccess member={accessFor} options={options.data} onClose={() => setAccessFor(null)} onSaved={refresh} />
      <ResetPassword member={resetFor} onClose={() => setResetFor(null)} onSaved={refresh} />
      <ConfirmDialog
        open={!!removing}
        title={`Delete ${removing?.full_name ?? ""}?`}
        confirmLabel="Delete account"
        danger
        busy={remove.isPending}
        onConfirm={() => removing && remove.mutate(removing)}
        onCancel={() => setRemoving(null)}
      >
        They will not be able to log in any more. To stop them for a while, use “Pause” instead.
      </ConfirmDialog>
    </>
  );
}

function typeLabel(options: StaffOptions | undefined, type: string) {
  return options?.types.find((t) => t.key === type)?.label ?? (type === "owner" ? "Owner" : type);
}

/** The type of account, and one tick per part. Choosing a type ticks that type's usual parts; each tick can then be changed. */
function AccessPicker({
  options,
  type,
  perms,
  onType,
  onPerms,
}: {
  options: StaffOptions;
  type: UserType;
  perms: string[];
  onType: (t: UserType) => void;
  onPerms: (p: string[]) => void;
}) {
  const info = options.types.find((t) => t.key === type);
  const owner = type === "owner";
  const toggle = (key: string, on: boolean) => onPerms(on ? [...perms, key] : perms.filter((p) => p !== key));
  return (
    <>
      <Field required label="Type" hint={info?.access}>
        {(p) => (
          <select {...p} value={type} onChange={(e) => onType(e.target.value as UserType)}>
            {options.types.map((t) => (
              <option key={t.key} value={t.key}>
                {t.label}
              </option>
            ))}
          </select>
        )}
      </Field>
      <div className="access">
        <div className="strong">What they can open</div>
        {owner && <p className="muted small">An owner always has every part.</p>}
        {options.groups.map((g) => (
          <fieldset key={g.group} className="access-group">
            <legend>{g.group}</legend>
            {g.items.map((item) => {
              const mine = options.can_grant.includes(item.key);
              return (
                <label key={item.key} className="check access-item" title={mine ? item.hint : "Your own account does not have this part, so you cannot give it."}>
                  <input
                    type="checkbox"
                    checked={owner || perms.includes(item.key)}
                    disabled={owner || !mine}
                    onChange={(e) => toggle(item.key, e.target.checked)}
                  />
                  <span>
                    {item.label}
                    <span className="muted small"> {item.hint}</span>
                  </span>
                </label>
              );
            })}
          </fieldset>
        ))}
      </div>
    </>
  );
}

function AddStaff({ open, options, onClose, onSaved }: { open: boolean; options: StaffOptions | undefined; onClose: () => void; onSaved: () => void }) {
  const toast = useToast();
  const [form, setForm] = useState({ full_name: "", email: "", password: "" });
  const [type, setType] = useState<UserType>("reception");
  const [perms, setPerms] = useState<string[]>([]);
  const [errors, setErrors] = useState<Record<string, string>>({});

  const usual = (t: UserType) => (options?.types.find((x) => x.key === t)?.permissions ?? []).filter((p) => options?.can_grant.includes(p));
  useEffect(() => {
    if (open) {
      setForm({ full_name: "", email: "", password: "" });
      setType("reception");
      setPerms(usual("reception"));
      setErrors({});
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const save = useMutation({
    mutationFn: () =>
      api<StaffMember>("/api/admin/staff", {
        method: "POST",
        body: { ...form, full_name: form.full_name.trim(), email: form.email.trim(), user_type: type, permissions: type === "owner" ? undefined : perms },
      }),
    onSuccess: (m) => {
      onSaved();
      toast.success(`${m.full_name} was added. Give them the login address and their password.`);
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
    if (!form.full_name.trim()) found.full_name = "Enter their name.";
    if (!/^\S+@\S+\.\S+$/.test(form.email.trim())) found.email = "Enter a valid email address.";
    if (form.password.length < 10) found.password = "Use at least 10 characters.";
    if (type !== "owner" && perms.length === 0) found.permissions = "Tick at least one part.";
    setErrors(found);
    if (!Object.keys(found).length) save.mutate();
  }
  const set = (key: keyof typeof form, value: string) => setForm((f) => ({ ...f, [key]: value }));

  return (
    <Modal open={open} title="Add person" onClose={onClose}>
      <form onSubmit={submit} noValidate className="stack">
        <Field required label="Name" error={errors.full_name}>
          {(p) => <input {...p} value={form.full_name} maxLength={120} onChange={(e) => set("full_name", e.target.value)} autoFocus />}
        </Field>
        <Field required label="Email (their login)" error={errors.email}>
          {(p) => <input {...p} type="email" value={form.email} onChange={(e) => set("email", e.target.value)} autoComplete="off" />}
        </Field>
        <Field required label="Password" error={errors.password} hint="At least 10 characters. Tell them to change it in Account after they log in.">
          {(p) => <input {...p} type="text" value={form.password} onChange={(e) => set("password", e.target.value)} autoComplete="off" />}
        </Field>
        {options && (
          <AccessPicker
            options={options}
            type={type}
            perms={perms}
            onType={(t) => {
              setType(t);
              setPerms(usual(t));
            }}
            onPerms={setPerms}
          />
        )}
        {errors.permissions && <span className="field-error">{errors.permissions}</span>}
        <div className="dialog-actions">
          <button type="button" className="btn btn-outline" onClick={onClose} disabled={save.isPending}>
            Cancel
          </button>
          <button type="submit" className="btn btn-dark" disabled={save.isPending}>
            {save.isPending ? "Saving…" : "Add person"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

function EditAccess({ member, options, onClose, onSaved }: { member: StaffMember | null; options: StaffOptions | undefined; onClose: () => void; onSaved: () => void }) {
  const toast = useToast();
  const me = useAuth().admin;
  const [type, setType] = useState<UserType>("reception");
  const [perms, setPerms] = useState<string[]>([]);

  useEffect(() => {
    if (member) {
      setType(member.user_type);
      setPerms(member.permissions);
    }
  }, [member]);

  const save = useMutation({
    mutationFn: () => api<StaffMember>(`/api/admin/staff/${member?.id}`, { method: "PATCH", body: { user_type: type, permissions: perms } }),
    onSuccess: (m) => {
      onSaved();
      toast.success(`Access for ${m.full_name} saved. It applies straight away.`);
      onClose();
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  const self = member?.id === me?.id;
  return (
    <Modal open={!!member} title={`Access for ${member?.full_name ?? ""}`} onClose={onClose}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (perms.length === 0) return toast.error("Tick at least one part.");
          save.mutate();
        }}
        noValidate
        className="stack"
      >
        {self && <p className="muted">You cannot change your own access.</p>}
        {options && member && (
          <fieldset disabled={self} className="access-fieldset">
            <AccessPicker
              options={options}
              type={type}
              perms={perms}
              onType={(t) => {
                setType(t);
                setPerms((options.types.find((x) => x.key === t)?.permissions ?? []).filter((p) => options.can_grant.includes(p)));
              }}
              onPerms={setPerms}
            />
          </fieldset>
        )}
        <div className="dialog-actions">
          <button type="button" className="btn btn-outline" onClick={onClose} disabled={save.isPending}>
            Cancel
          </button>
          <button type="submit" className="btn btn-dark" disabled={save.isPending || self}>
            {save.isPending ? "Saving…" : "Save access"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

function ResetPassword({ member, onClose, onSaved }: { member: StaffMember | null; onClose: () => void; onSaved: () => void }) {
  const toast = useToast();
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | undefined>();

  useEffect(() => {
    if (member) {
      setPassword("");
      setError(undefined);
    }
  }, [member]);

  const save = useMutation({
    mutationFn: () => api<StaffMember>(`/api/admin/staff/${member?.id}`, { method: "PATCH", body: { password } }),
    onSuccess: () => {
      onSaved();
      toast.success("New password saved. They are logged out everywhere.");
      onClose();
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  function submit(e: FormEvent) {
    e.preventDefault();
    if (password.length < 10) return setError("Use at least 10 characters.");
    save.mutate();
  }

  return (
    <Modal open={!!member} title={`New password for ${member?.full_name ?? ""}`} onClose={onClose}>
      <form onSubmit={submit} noValidate className="stack">
        <Field required label="New password" error={error} hint="At least 10 characters.">
          {(p) => <input {...p} type="text" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="off" autoFocus />}
        </Field>
        <div className="dialog-actions">
          <button type="button" className="btn btn-outline" onClick={onClose} disabled={save.isPending}>
            Cancel
          </button>
          <button type="submit" className="btn btn-dark" disabled={save.isPending}>
            {save.isPending ? "Saving…" : "Save password"}
          </button>
        </div>
      </form>
    </Modal>
  );
}
