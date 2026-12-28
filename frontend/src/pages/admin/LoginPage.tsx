import { useEffect, useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router";
import { PoweredBy } from "../../components/PoweredBy";
import { Logo } from "../../components/Logo";
import { Field } from "../../components/ui";
import { currentPortal, errorMessage, setTabPortal } from "../../lib/api";
import { useAuth, type Portal } from "../../lib/auth";
import { useTitle } from "../../lib/hooks";
import "../../styles/admin.css";
import { ADMIN } from "../../config/admin";

export default function LoginPage({ portal = "admin" }: { portal?: Portal }) {
  const staff = portal === "staff";
  useTitle(staff ? "Staff login" : "Admin login");
  const { admin, login } = useAuth();
  // This page belongs to one role. If the tab was acting as the other one, switch it and start again.
  useEffect(() => {
    if (currentPortal() !== portal) {
      setTabPortal(portal);
      window.location.reload();
    }
  }, [portal]);
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const next = params.get("next");
  const target = next && next.startsWith(ADMIN) ? next : staff ? `${ADMIN}/business` : ADMIN;

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  if (admin) return <Navigate to={target} replace />;

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      await login(email.trim(), password, portal);
      navigate(target, { replace: true });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="login-page">
      <form className="login-card" onSubmit={onSubmit}>
        <div className="row" style={{ gap: 14 }}>
          <Logo size={64} />
          <div>
            <h1 className="h4">ForthPOS Demo Hotel</h1>
            <p className="muted small">{staff ? "Staff login" : "Admin login"}</p>
          </div>
        </div>
        {error && (
          <p className="notice notice-error" role="alert">
            {error}
          </p>
        )}
        <Field required label="Email">
          {(p) => <input {...p} type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" required autoFocus />}
        </Field>
        <Field required label="Password">
          {(p) => (
            <div className="password-field">
              <input
                {...p}
                type={show ? "text" : "password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
                required
              />
              <button type="button" onClick={() => setShow((s) => !s)} aria-pressed={show}>
                {show ? "Hide" : "Show"}
              </button>
            </div>
          )}
        </Field>
        <button type="submit" className="btn btn-dark btn-block" disabled={busy}>
          {busy ? "Logging in…" : "Log in"}
        </button>
        <Link to="/" className="small">
          Back to the website
        </Link>
      </form>
      <PoweredBy />
    </main>
  );
}
