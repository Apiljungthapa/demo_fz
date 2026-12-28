import { Link } from "react-router";
import { ErrorNote, Loading, NoPhoto } from "../../components/ui";
import { site } from "../../config/site";
import { mediaUrl } from "../../lib/api";
import { money } from "../../lib/format";
import { useTitle } from "../../lib/hooks";
import { useMenu, usePhotos } from "../../lib/queries";

export default function RestaurantPage() {
  useTitle("Restaurant");
  const photos = usePhotos("restaurant");
  const menuQuery = useMenu();
  const menu = menuQuery.data ?? [];
  const list = photos.data ?? [];
  const lead = list[0];

  return (
    <>
      <section className="dark">
        <div className="container section feature">
          <div>
            <h1 className="h1">The restaurant</h1>
            <p className="lead">
              On the ground floor, open to everyone. Guests come down for breakfast. Neighbours come in for lunch and dinner. You do not need a
              room to get a table.
            </p>
            <dl className="facts" style={{ maxWidth: 460 }}>
              {site.restaurantHours.map((h) => (
                <div key={h.label}>
                  <dt>{h.label}</dt>
                  <dd>{h.value}</dd>
                </div>
              ))}
            </dl>
          </div>
          <div className="feature-media">
            {lead ? <img src={mediaUrl(lead.url)} alt={lead.caption || "The restaurant"} /> : <NoPhoto label="The restaurant" />}
          </div>
        </div>
      </section>

      {list.length > 1 && (
        <section className="container section" style={{ paddingBottom: 0 }} aria-label="Photos of the restaurant">
          <ul className="restaurant-photos">
            {list.slice(1).map((photo, i) => (
              <li key={photo.url + i}>
                <img src={mediaUrl(photo.thumb_url)} alt={photo.caption || "The restaurant"} loading="lazy" />
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="container section">
        <div className="section-head">
          <h2 className="h2">Menu</h2>
        </div>
        {menuQuery.isPending && <Loading label="Loading the menu…" />}
        {menuQuery.isError && <ErrorNote message="We could not load the menu." onRetry={() => menuQuery.refetch()} />}
        {menuQuery.data && menu.length === 0 && <p className="muted">The menu will be here soon.</p>}
        <div className="menu-grid">
          {menu.map((section) => (
            <section key={section.id} className="menu-card" aria-labelledby={`menu-${section.id}`}>
              <h3 id={`menu-${section.id}`} className="h3">
                {section.title}
              </h3>
              {section.note && <p className="muted small">{section.note}</p>}
              <ul className="menu-items">
                {section.items.map((dish) => (
                  <li key={dish.id}>
                    {dish.thumb_url && <img className="dish-photo" src={mediaUrl(dish.thumb_url)} alt={dish.name} loading="lazy" />}
                    <div className="dish-text">
                      <div className="dish">{dish.name}</div>
                      {dish.description && <div className="desc">{dish.description}</div>}
                    </div>
                    <div className="strong num">{money(dish.price)}</div>
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      </section>

      {list.length > 1 && (
        <section className="container" style={{ paddingBottom: "var(--section)" }}>
          <div className="section-head">
            <h2 className="h2">Photos</h2>
            <Link to="/gallery" className="link-strong">
              See all photos
            </Link>
          </div>
          <div className="photo-strip">
            {list.slice(1, 4).map((p) => (
              <figure key={p.key}>
                <img src={mediaUrl(p.thumb_url)} alt={p.caption} loading="lazy" />
              </figure>
            ))}
          </div>
        </section>
      )}

      <section className="container" style={{ paddingBottom: "var(--section)" }}>
        <div className="card split" style={{ alignItems: "center" }}>
          <h2 className="h2" style={{ flex: "1 1 300px" }}>
            Want to book a table?
          </h2>
          <div style={{ flex: "1 1 300px" }} className="stack">
            <p className="lead">Call us, or just walk in.</p>
            <div className="row">
              <a className="btn btn-dark" href={`tel:${site.phone.replace(/[^+\d]/g, "")}`}>
                Call {site.phone}
              </a>
              <Link to="/contact" className="btn btn-outline">
                How to find us
              </Link>
            </div>
          </div>
        </div>
      </section>
    </>
  );
}
