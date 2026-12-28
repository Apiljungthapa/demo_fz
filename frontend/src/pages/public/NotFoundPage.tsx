import { Link } from "react-router";
import { useTitle } from "../../lib/hooks";

export default function NotFoundPage() {
  useTitle("Page not found");
  return (
    <div className="container section" style={{ maxWidth: 720 }}>
      <p className="step-label">Error 404</p>
      <h1 className="h1" style={{ marginTop: 8 }}>
        We could not find that page
      </h1>
      <p className="lead muted" style={{ marginTop: 16, marginBottom: 32 }}>
        The link may be old, or the page may have moved.
      </p>
      <div className="row">
        <Link to="/" className="btn btn-dark">
          Go to the home page
        </Link>
        <Link to="/rooms" className="btn btn-outline">
          See the rooms
        </Link>
      </div>
    </div>
  );
}
