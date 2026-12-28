import { Link } from "react-router";
import { site } from "../../config/site";
import { useTitle } from "../../lib/hooks";

export default function ContactPage() {
  useTitle("Contact");
  const tel = site.phone.replace(/[^+\d]/g, "");
  return (
    <>
      <section className="dark">
        <div className="container page-hero">
          <h1 className="h1">Contact</h1>
          <p className="lead">Call, email or just come in. We are happy to help with bookings and questions.</p>
        </div>
      </section>

      <section className="container section">
        <div className="split">
          <div style={{ flex: "1 1 320px" }} className="stack">
            <h2 className="h2">Find us</h2>
            <address style={{ fontStyle: "normal", fontSize: 18, lineHeight: 1.7 }}>
              {site.address.map((line) => (
                <span key={line}>
                  {line}
                  <br />
                </span>
              ))}
            </address>
            {site.mapUrl && (
              <a className="link-strong" href={site.mapUrl} target="_blank" rel="noreferrer">
                Open in maps
              </a>
            )}
            <div className="row" style={{ marginTop: 8 }}>
              <a className="btn btn-dark" href={`tel:${tel}`}>
                Call {site.phone}
              </a>
              <a className="btn btn-outline" href={`mailto:${site.email}`}>
                Email us
              </a>
            </div>
          </div>
          <dl className="facts" style={{ flex: "2 1 420px", minWidth: 0 }}>
            <div>
              <dt>Phone</dt>
              <dd>
                <a href={`tel:${tel}`}>{site.phone}</a>
              </dd>
            </div>
            <div>
              <dt>Email</dt>
              <dd>
                <a href={`mailto:${site.email}`}>{site.email}</a>
              </dd>
            </div>
            <div>
              <dt>Reception</dt>
              <dd>{site.receptionHours}</dd>
            </div>
            {site.arrival.map((item) => (
              <div key={item.label}>
                <dt>{item.label}</dt>
                <dd>{item.value}</dd>
              </div>
            ))}
          </dl>
        </div>
      </section>

      <section className="dark">
        <div className="container section split" style={{ alignItems: "center" }}>
          <h2 className="h2" style={{ flex: "1 1 300px" }}>
            Already booked?
          </h2>
          <div style={{ flex: "1 1 300px" }} className="stack">
            <p className="lead">Look up your booking with its reference and your email.</p>
            <div>
              <Link to="/booking" className="btn btn-light">
                Find your booking
              </Link>
            </div>
          </div>
        </div>
      </section>
    </>
  );
}
