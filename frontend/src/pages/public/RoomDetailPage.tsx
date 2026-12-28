import { useState } from "react";
import { NightLines, NightlyPrice, OfferList, runningOffer } from "../../components/OfferList";
import { Link, useNavigate, useParams } from "react-router";
import { ErrorNote, Field, Loading, NoPhoto } from "../../components/ui";
import { ApiError, mediaUrl } from "../../lib/api";
import { addDays, formatRange, stayProblem, todayISO } from "../../lib/dates";
import { money, plural } from "../../lib/format";
import { useTitle } from "../../lib/hooks";
import { useQuote, useRoom } from "../../lib/queries";
import NotFoundPage from "./NotFoundPage";
import { DateInput } from "../../components/DateInput";
import { FreeAgainNote } from "../../components/FreeAgain";

export default function RoomDetailPage() {
  const { slug } = useParams();
  const room = useRoom(slug);
  const navigate = useNavigate();
  const today = todayISO();
  const [photo, setPhoto] = useState(0);
  const [checkIn, setCheckIn] = useState(addDays(today, 1));
  const [checkOut, setCheckOut] = useState(addDays(today, 2));
  const [guests, setGuests] = useState(1);

  useTitle(room.data?.name ?? "Room");
  const quote = useQuote(room.data?.id, checkIn, checkOut, guests);

  if (room.isPending) return <Loading label="Loading room…" />;
  if (room.error instanceof ApiError && room.error.status === 404) return <NotFoundPage />;
  if (room.isError || !room.data) {
    return (
      <div className="container section">
        <ErrorNote message="We could not load this room." onRetry={() => room.refetch()} />
      </div>
    );
  }

  const r = room.data;
  const images = r.images;
  const current = images[Math.min(photo, images.length - 1)];
  const problem = stayProblem(checkIn, checkOut);
  const q = quote.data;
  const canBook = !problem && q?.available;

  return (
    <div className="container section" style={{ paddingTop: 32 }}>
      <nav aria-label="Breadcrumb">
        <ol className="crumbs">
          <li>
            <Link to="/rooms">Rooms</Link>
          </li>
          <li aria-current="page">{r.name}</li>
        </ol>
      </nav>

      <div className="two-col">
        <div className="stack" style={{ gap: 32 }}>
          <div>
            <div className="viewer room-visual" style={{ aspectRatio: "3 / 2" }}>
              {current ? (
                <img src={mediaUrl(current.url)} alt={current.alt_text || r.name} width={current.width} height={current.height} />
              ) : (
                <NoPhoto />
              )}
              {images.length > 1 && (
                <>
                  <button type="button" className="carousel-arrow prev" aria-label="Previous photo" onClick={() => setPhoto((photo + images.length - 1) % images.length)}>
                    ‹
                  </button>
                  <button type="button" className="carousel-arrow next" aria-label="Next photo" onClick={() => setPhoto((photo + 1) % images.length)}>
                    ›
                  </button>
                </>
              )}
            </div>
            {images.length > 1 && (
              <div className="thumbs">
                {images.map((img, i) => (
                  <button key={img.id} type="button" aria-pressed={i === photo} aria-label={`Show photo ${i + 1}`} onClick={() => setPhoto(i)}>
                    <img src={mediaUrl(img.thumb_url)} alt="" loading="lazy" />
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="stack">
            <h1 className="h1">{r.name}</h1>
            <p className="price" style={{ fontSize: 18 }}>
              {runningOffer(r.offers) ? "" : "From "}
              <NightlyPrice base={r.price_per_night} offers={r.offers} /> a night
            </p>
            <OfferList offers={r.offers} />
            {r.summary && <p className="lead muted">{r.summary}</p>}
            {r.description && (
              <div style={{ lineHeight: 1.7, whiteSpace: "pre-line", maxWidth: "65ch" }}>{r.description}</div>
            )}
          </div>

          <dl className="facts">
            <div>
              <dt>Sleeps</dt>
              <dd>{plural(r.capacity, "person", "people")}</dd>
            </div>
            {r.beds && (
              <div>
                <dt>Beds</dt>
                <dd>{r.beds}</dd>
              </div>
            )}
            {r.size_sqm && (
              <div>
                <dt>Size</dt>
                <dd>{r.size_sqm} m²</dd>
              </div>
            )}
            {r.amenities.length > 0 && (
              <div>
                <dt>In the room</dt>
                <dd>
                  <ul className="tags">
                    {r.amenities.map((a) => (
                      <li key={a} className="tag">
                        {a}
                      </li>
                    ))}
                  </ul>
                </dd>
              </div>
            )}
          </dl>
        </div>

        <aside className="sticky" aria-label="Book this room">
          <form
            className="box"
            onSubmit={(e) => {
              e.preventDefault();
              if (canBook) {
                navigate(`/book?${new URLSearchParams({ room: r.slug, check_in: checkIn, check_out: checkOut, guests: String(guests) })}`);
              }
            }}
          >
            <h2 className="box-title">Check your dates</h2>
            <Field required label="Check in">
              {(p) => (
                <DateInput
                  {...p}
                  min={today}
                  value={checkIn}
                  onChange={(v) => {
                    setCheckIn(v);
                    if (v && checkOut <= v) setCheckOut(addDays(v, 1));
                  }}
                  required
                />
              )}
            </Field>
            <Field required label="Check out">
              {(p) => <DateInput {...p} min={addDays(checkIn || today, 1)} value={checkOut} onChange={(v) => setCheckOut(v)} required />}
            </Field>
            <Field required label="Guests">
              {(p) => (
                <select {...p} value={guests} onChange={(e) => setGuests(Number(e.target.value))}>
                  {Array.from({ length: r.capacity }, (_, i) => i + 1).map((n) => (
                    <option key={n} value={n}>
                      {n} {n === 1 ? "guest" : "guests"}
                    </option>
                  ))}
                </select>
              )}
            </Field>

            <div aria-live="polite">
              {problem && <p className="field-error">{problem}</p>}
              {!problem && quote.isPending && <p className="muted">Checking…</p>}
              {!problem && quote.isError && <p className="field-error">We could not check these dates. Please try again.</p>}
              {!problem && q && (
                <>
                  <NightLines nightly={q.nightly} />
                  <div className="total-line">
                    <span>
                      Total for {plural(q.nights, "night")}
                    </span>
                    <span className="amount">{money(q.total)}</span>
                  </div>
                  {q.available ? (
                    <p className="availability ok" style={{ marginTop: 8 }}>
                      Free on these dates.
                    </p>
                  ) : q.guests > r.capacity ? (
                    <p className="availability no" style={{ marginTop: 8 }}>
                      {q.message}
                    </p>
                  ) : (
                    <FreeAgainNote
                      info={q}
                      action={
                        <button
                          type="button"
                          className="btn btn-outline btn-sm btn-block"
                          onClick={() => {
                            setCheckIn(q.next_check_in!);
                            setCheckOut(q.next_check_out!);
                          }}
                        >
                          Use {formatRange(q.next_check_in!, q.next_check_out!)}
                        </button>
                      }
                    />
                  )}
                </>
              )}
            </div>

            <button type="submit" className="btn btn-dark btn-block" disabled={!canBook}>
              Book this room
            </button>
          </form>
        </aside>
      </div>
    </div>
  );
}
