import { useEffect, useState } from "react";
import { Link, NavLink, useLocation } from "react-router";
import { nav, site } from "../config/site";
import { PoweredBy } from "./PoweredBy";
import { Logo } from "./Logo";

function BrandName() {
  return (
    <span className="brand-name">
      ForthPOS Demo Hotel
    </span>
  );
}

export function Header() {
  const [open, setOpen] = useState(false);
  const location = useLocation();

  useEffect(() => setOpen(false), [location.pathname]);

  return (
    <header className="site-header">
      <div className="container bar">
        <Link to="/" className="brand" aria-label={`${site.name}, home`}>
          <Logo />
          <BrandName />
        </Link>
        <button
          type="button"
          className="btn btn-outline btn-sm menu-toggle"
          aria-expanded={open}
          aria-controls="main-nav"
          onClick={() => setOpen((o) => !o)}
        >
          {open ? "Close" : "Menu"}
        </button>
        <nav id="main-nav" className={`main-nav ${open ? "open" : ""}`} aria-label="Main">
          {nav.map((item) => (
            <NavLink key={item.to} to={item.to} end={item.to === "/"} className="nav-link">
              {item.label}
            </NavLink>
          ))}
          <Link to="/book" className="btn btn-dark">
            Book a room
          </Link>
        </nav>
      </div>
    </header>
  );
}

export function Footer() {
  return (
    <footer className="site-footer">
      <div className="container">
        <div className="cols">
          <div className="brand">
            <Logo size={72} />
            <BrandName />
            <p className="about">{site.intro}</p>
          </div>
          <div>
            <p className="footer-title">Explore</p>
            <nav className="footer-nav" aria-label="Footer">
              {nav.map((item) => (
                <Link key={item.to} to={item.to} className="nav-link">
                  {item.label}
                </Link>
              ))}
              <Link to="/booking" className="nav-link">
                Find your booking
              </Link>
            </nav>
          </div>
          <div>
            <p className="footer-title">Visit</p>
            <address>
              {site.address.map((line) => (
                <span key={line}>
                  {line}
                  <br />
                </span>
              ))}
              <a href={`tel:${site.phone.replace(/[^+\d]/g, "")}`}>{site.phone}</a>
              <br />
              <a href={`mailto:${site.email}`}>{site.email}</a>
            </address>
          </div>
        </div>
        <div className="legal">
          <span>
            © {new Date().getFullYear()} {site.name}
          </span>
          <Link to="/photo-credits">Photo credits</Link>
        </div>
        <PoweredBy />
      </div>
    </footer>
  );
}
