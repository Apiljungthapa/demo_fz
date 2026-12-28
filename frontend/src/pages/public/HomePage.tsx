import { useState } from "react";
import { NightlyPrice, OfferList, runningOffer } from "../../components/OfferList";
import { Link, useNavigate } from "react-router";
import heroImage from "../../assets/hero.webp";
import { Carousel } from "../../components/Photos";
import { ErrorNote, Field, Loading, NoPhoto, RoomVisual } from "../../components/ui";
import { site } from "../../config/site";
import { mediaUrl } from "../../lib/api";
import { addDays, todayISO } from "../../lib/dates";
import { money, numberWord } from "../../lib/format";
import { useTitle } from "../../lib/hooks";
import { usePhotos, useRooms } from "../../lib/queries";
import { DateInput } from "../../components/DateInput";

export default function HomePage() {
  useTitle(undefined);
  const navigate = useNavigate();
  const today = todayISO();
  const [checkIn, setCheckIn] = useState(addDays(today, 1));
  const [checkOut, setCheckOut] = useState(addDays(today, 2));
  const [guests, setGuests] = useState("2");

  const rooms = useRooms();
  const photos = usePhotos();
  const all = photos.data ?? [];
  const restaurantPhoto = all.find((p) => p.category === "restaurant");
  const housePhotos = all.filter((p) => p.category === "hotel").slice(0, 3);

  const stayQuery = new URLSearchParams({ check_in: checkIn, check_out: checkOut, guests });

  function changeCheckIn(value: string) {
    setCheckIn(value);
    if (value && checkOut <= value) setCheckOut(addDays(value, 1));
  }

  const roomList = rooms.data ?? [];
  const roomCount = roomList.length;

  return (
    <>
      <section className="hero">
        <img className="hero-bg" src={heroImage} alt="" fetchPriority="high" />
        <div className="container hero-inner">
          <h1 className="display">{site.tagline}</h1>
          <p className="lead">{site.intro}</p>
          <div className="row">
            <Link to="/book" className="btn btn-light">
              Book a room
            </Link>
            <Link to="/restaurant" className="btn btn-ghost">
              See the menu
            </Link>
          </div>
        </div>
      </section>

      <section aria-labelledby="search-title" className="container search-wrap">
        <form
          className="search-card"
          onSubmit={(e) => {
            e.preventDefault();
            navigate(`/rooms?${stayQuery}`);
          }}
        >
          <h2 id="search-title">Find a room for your dates</h2>
          <div className="search-bar">
            <Field required label="Check in">
              {(p) => <DateInput {...p} min={today} value={checkIn} onChange={(v) => changeCheckIn(v)} required />}
            </Field>
            <Field required label="Check out">
              {(p) => (
                <DateInput {...p} min={addDays(checkIn || today, 1)} value={checkOut} onChange={(v) => setCheckOut(v)} required />
              )}
            </Field>
            <Field required label="Guests">
              {(p) => (
                <select {...p} value={guests} onChange={(e) => setGuests(e.target.value)}>
                  {Array.from({ length: site.maxGuestsInSearch }, (_, i) => i + 1).map((n) => (
                    <option key={n} value={n}>
                      {n} {n === 1 ? "guest" : "guests"}
                    </option>
                  ))}
                </select>
              )}
            </Field>
            <button type="submit" className="btn btn-dark">
              Check availability
            </button>
          </div>
        </form>
      </section>

      <section className="container section">
        <div className="section-head">
          <div>
            <p className="eyebrow">Stay with us</p>
            <h2 className="h2">{roomCount === 1 ? "Our room" : roomCount ? `${numberWord(roomCount)} kinds of room` : "Our rooms"}</h2>
          </div>
          <Link to="/rooms" className="link-strong">
            Compare all rooms
          </Link>
        </div>
        {rooms.isPending && <Loading label="Loading rooms…" />}
        {rooms.isError && <ErrorNote message="We could not load the rooms." onRetry={() => rooms.refetch()} />}
        {rooms.data && rooms.data.length === 0 && <p className="muted">Rooms will be listed here soon.</p>}
        <div className="room-grid">
          {roomList.map((room) => (
            <article key={room.id} className="room-card">
              <Link to={`/rooms/${room.slug}`} className="media" tabIndex={-1} aria-hidden="true">
                <RoomVisual images={room.images} name={room.name} />
                {runningOffer(room.offers) && <span className="offer-ribbon">Special price</span>}
                <span className="price-pill">
                  <NightlyPrice base={room.price_per_night} offers={room.offers} /> a night
                </span>
              </Link>
              <div className="body">
                <h3 className="h4">
                  <Link to={`/rooms/${room.slug}`}>{room.name}</Link>
                </h3>
                <p className="meta">
                  Sleeps {room.capacity}
                  {room.beds ? ` · ${room.beds}` : ""}
                </p>
                <OfferList offers={room.offers.slice(0, 2)} />
                <p className="summary">{room.summary}</p>
                <p className="visually-hidden">{money(room.price_per_night)} a night</p>
                <div className="actions">
                  <Link to={`/book?room=${room.slug}&${stayQuery}`} className="btn btn-dark btn-sm">
                    Book now
                  </Link>
                  <Link to={`/rooms/${room.slug}`} className="link-strong">
                    Details
                  </Link>
                </div>
              </div>
            </article>
          ))}
        </div>
      </section>

      <section className="tinted">
        <div className="container section feature">
          <div className="feature-media">
            {restaurantPhoto ? (
              <img src={mediaUrl(restaurantPhoto.url)} alt={restaurantPhoto.caption || "The restaurant"} loading="lazy" />
            ) : (
              <NoPhoto label="The restaurant" />
            )}
          </div>
          <div>
            <p className="eyebrow">Downstairs</p>
            <h2 className="h2">The restaurant is open to everyone</h2>
            <p className="lead muted">
              Guests come down for breakfast. Neighbours come in for lunch and dinner. You do not need a room to get a table.
            </p>
            <Link to="/restaurant" className="btn btn-dark">
              See the menu
            </Link>
          </div>
        </div>
      </section>

      {all.length > 0 && (
        <section className="container section">
          <div className="section-head">
            <div>
              <p className="eyebrow">Gallery</p>
              <h2 className="h2">Take a look inside</h2>
            </div>
            <Link to="/gallery" className="link-strong">
              See all photos
            </Link>
          </div>
          <Carousel photos={all.slice(0, 6)} />
        </section>
      )}

      {housePhotos.length > 0 && (
        <section className="container" style={{ paddingBottom: "var(--section)" }}>
          <div className="section-head">
            <div>
              <p className="eyebrow">The house</p>
              <h2 className="h2">Around the house</h2>
            </div>
          </div>
          <div className="photo-strip">
            {housePhotos.map((p) => (
              <figure key={p.key}>
                <img src={mediaUrl(p.thumb_url)} alt={p.caption} loading="lazy" />
                {p.caption && <figcaption>{p.caption}</figcaption>}
              </figure>
            ))}
          </div>
        </section>
      )}

      <section className="container" style={{ paddingBottom: "var(--section)" }}>
        <div className="card split">
          <div style={{ flex: "1 1 280px" }}>
            <p className="eyebrow">Good to know</p>
            <h2 className="h2">Before you arrive</h2>
            <p className="muted" style={{ marginTop: 12 }}>
              Questions? <Link to="/contact">Contact us</Link> any time.
            </p>
          </div>
          <dl className="facts" style={{ flex: "2 1 440px", minWidth: 0 }}>
            {site.arrival.map((item) => (
              <div key={item.label}>
                <dt>{item.label}</dt>
                <dd>{item.value}</dd>
              </div>
            ))}
          </dl>
        </div>
      </section>
    </>
  );
}
