import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Field } from "../../components/ui";
import { ApiError, api, errorMessage } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatDateTime } from "../../lib/dates";
import { useTitle } from "../../lib/hooks";
import { useToast } from "../../lib/toast";
import type { SessionResponse } from "../../lib/types";

export default function AccountPage() {
  useTitle("Account");
  const { admin, setSession } = useAuth();
  const toast = useToast();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [repeat, setRepeat] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});

  const change = useMutation({
    mutationFn: () =>
      api<SessionResponse>("/api/admin/auth/change-password", {
        method: "POST",
        body: { current_password: current, new_password: next },
      }),
    onSuccess: (res) => {
      setSession(res);
      setCurrent("");
      setNext("");
      setRepeat("");
      setErrors({});
      toast.success("Password changed. Other devices have been logged out.");
    },
    onError: (err) => {
      if (err instanceof ApiError) {
        const fe = err.fieldErrors;
        setErrors({
          current: err.status === 400 ? err.message : "",
          next: fe.new_password ?? (fe.form && !fe.new_password ? fe.form : ""),
        });
      }
      toast.error(errorMessage(err));
    },
  });

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    const found: Record<string, string> = {};
    if (!current) found.current = "Enter your current password.";
    if (next.length < 10) found.next = "Use at least 10 characters.";
    else if (/^\d+$/.test(next) || /^[a-zA-Z]+$/.test(next)) found.next = "Mix letters with numbers or symbols.";
    if (repeat !== next) found.repeat = "The two new passwords do not match.";
    setErrors(found);
    if (!Object.keys(found).length) change.mutate();
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Account</h1>
          <p>Your login details.</p>
        </div>
      </div>

      <div className="grid-2">
        <section className="panel" style={{ margin: 0 }}>
          <div className="panel-head">
            <h2>You</h2>
          </div>
          <dl className="kv">
            <dt>Name</dt>
            <dd>{admin?.full_name || "–"}</dd>
            <dt>Email</dt>
            <dd>{admin?.email}</dd>
            <dt>Last login</dt>
            <dd>{admin?.last_login_at ? formatDateTime(admin.last_login_at) : "–"}</dd>
          </dl>
          <p className="hint" style={{ marginTop: 16 }}>
            To add another admin, run <code>python -m app.cli create-admin</code> on the server.
          </p>
        </section>

        <section className="panel" style={{ margin: 0 }}>
          <div className="panel-head">
            <h2>Change password</h2>
          </div>
          <form className="stack" onSubmit={onSubmit} noValidate>
            <Field required label="Current password" error={errors.current}>
              {(p) => <input {...p} type="password" value={current} onChange={(e) => setCurrent(e.target.value)} autoComplete="current-password" />}
            </Field>
            <Field required label="New password" error={errors.next} hint="At least 10 characters, with letters and numbers or symbols.">
              {(p) => <input {...p} type="password" value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password" />}
            </Field>
            <Field required label="New password again" error={errors.repeat}>
              {(p) => <input {...p} type="password" value={repeat} onChange={(e) => setRepeat(e.target.value)} autoComplete="new-password" />}
            </Field>
            <div>
              <button type="submit" className="btn btn-dark" disabled={change.isPending}>
                {change.isPending ? "Saving…" : "Change password"}
              </button>
            </div>
          </form>
        </section>
      </div>
    </>
  );
}
