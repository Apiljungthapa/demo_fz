// Reservations at the front desk: upcoming guests on each room card, the reservations list (arrivals, departures,
// approvals, no-shows), the room calendar, one booking with its room and history, and bookings taken by phone.
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router'
import { DateInput } from '../../components/DateInput'
import { ADMIN } from '../../config/admin'
import { api } from '../api'
import { useAuth } from '../auth'
import { adDate, addDays, bsDate, dateBoth, money, num, timeStr, todayISO } from '../format'
import { useT } from '../i18n'
import { Badge, ErrorBox, Field, In, Loading, Modal, Search, useLoad, useRun } from '../ui'

export const ID_TYPES = ['Citizenship', 'Passport', 'Driving licence', 'Voter ID', 'National ID', 'Other']
export const NATIONS = ['Nepali', 'Indian', 'Chinese', 'American', 'British', 'Australian', 'German', 'French', 'Japanese', 'Korean', 'Other']
export const SOURCES = [['phone', 'Phone call'], ['walk_in', 'Walk-in (booked at the desk)'], ['email', 'Email / message'], ['agent', 'Travel agent / company'], ['other', 'Other']]
const SOURCE_LABEL = { website: 'Website', ...Object.fromEntries(SOURCES) }
const TITLES = ['Mr', 'Mrs', 'Ms', 'Miss', 'Dr', 'Mx']
export const STATUS_KIND = { pending: 'warn', confirmed: 'ok', checked_in: 'info', checked_out: '', cancelled: 'bad', no_show: 'bad' }
export const STATUS_TEXT = { pending: 'waiting for approval', confirmed: 'confirmed', checked_in: 'checked in', checked_out: 'checked out', cancelled: 'cancelled', no_show: 'no-show' }
const UNIT_KIND = { available: 'ok', occupied: 'bad', cleaning: 'warn', maintenance: '' }

/** "14:00" -> "2:00 PM" */
export const clock = (hhmm) => (hhmm ? timeStr(`2000-01-01T${hhmm}:00`) : '')
const shortDay = (iso) => bsDate(iso, { year: false })
const adShort = (iso) => adDate(iso).split(' ').slice(0, 2).join(' ')
const initial = (name) => (name || '?').replace(/^(Mr|Mrs|Ms|Miss|Dr|Mx)\.? /i, '').charAt(0).toUpperCase()
const upcoming = (b) => b.status === 'pending' || b.status === 'confirmed'

/** Everything the room board shows (reservations of the next month, guests in the house). Updates live. */
export function useBoard() {
  return useLoad(() => api.get('/reservations?days=31'), [], 60000, ['rooms', 'bookings'])
}

/** Today at a glance: arrivals, late arrivals, departures, guests in the house, rooms left tonight. */
export function TodayStrip({ board, onPick }) {
  const { t } = useT()
  const today = board.today
  const arriving = board.bookings.filter((b) => upcoming(b) && b.check_in === today)
  const late = board.bookings.filter((b) => upcoming(b) && b.check_in < today)
  const inHouse = board.stays.filter((s) => s.status === 'in')
  const leaving = inHouse.filter((s) => s.expected_checkout.slice(0, 10) <= today)
  const overdue = inHouse.filter((s) => s.overdue)
  const free = board.types.reduce((a, k) => a + (k.free[today] ?? 0), 0)
  const items = [
    ['Arriving today', arriving.length, late.length ? `${num(late.length)} ${t('not arrived yet')}` : `${t('Check-in from')} ${clock(board.checkin_time)}`, 'reservations'],
    ['Leaving today', leaving.length, overdue.length ? `${num(overdue.length)} ${t('past check-out time')}` : `${t('Check-out by')} ${clock(board.checkout_time)}`, 'reservations'],
    ['In the house', inHouse.length, t('guests staying now'), 'inhouse'],
    ['Rooms left tonight', free, t('all room types'), 'calendar'],
  ]
  return (
    <div className="stats mb today-strip">
      {items.map(([k, v, s, tab]) => (
        <button key={k} type="button" className="stat" onClick={() => onPick(tab)} style={{ textAlign: 'left', font: 'inherit' }}>
          <div className="k">{t(k)}</div>
          <div className="v">{num(v)}</div>
          <div className="s">{s}</div>
        </button>
      ))}
    </div>
  )
}

/** Bookings of the coming days that have no numbered room yet. */
export function WithoutRoom({ board, onOpen }) {
  const { t } = useT()
  const list = board.bookings.filter((b) => upcoming(b) && !b.unit_id && b.check_in <= addDays(board.today, 7))
  if (!list.length) return null
  return (
    <div className="card mb without-room">
      <div className="card-head">
        <b>{t('No room number yet')} ({num(list.length)})</b>
        <span className="small muted">{t('Arriving in the next 7 days. Tap a guest to keep a room for them.')}</span>
      </div>
      <div className="chips wrap">
        {list.map((b) => (
          <button key={b.id} type="button" className="chip" onClick={() => onOpen(b.id)}>
            <b>{b.guest_name}</b> · {b.room_type} · {shortDay(b.check_in)}{b.status === 'pending' ? ` · ${t('to approve')}` : ''}
          </button>
        ))}
      </div>
    </div>
  )
}

/** The upcoming guests of one numbered room on its card, grouped by arrival day: day, then time and guest. */
export function RoomReservations({ list, checkinTime, onOpen, onMore, max = 2 }) {
  const { t } = useT()
  if (!list.length) return null
  const groups = []
  for (const b of list.slice(0, max)) {
    const g = groups.find((x) => x.date === b.check_in)
    if (g) g.items.push(b)
    else groups.push({ date: b.check_in, items: [b] })
  }
  return (
    <div className="res-list">
      <div className="res-head">{t('Upcoming reservations')} ({num(list.length)})</div>
      {groups.map((g) => (
        <div key={g.date} className="res-day">
          <div className="res-date">{shortDay(g.date)} <span className="muted">· {adShort(g.date)}</span></div>
          {g.items.map((b) => (
            <button key={b.id} type="button" className={'res-item ' + b.status} onClick={() => onOpen(b.id)}>
              <span className="res-time">{clock(b.arrival_time || checkinTime)} → {shortDay(b.check_out)}{b.departure_time ? ` ${clock(b.departure_time)}` : ''}</span>
              <span className="res-who">{b.guest_name}{b.status === 'pending' ? ` · ${t('to approve')}` : ''}</span>
            </button>
          ))}
        </div>
      ))}
      {list.length > max && (
        <button type="button" className="res-more" onClick={onMore}>{t('See {n} more', { n: num(list.length - max) })}</button>
      )}
    </div>
  )
}

/** All upcoming reservations of one numbered room ("See N more"). */
export function RoomReservationsModal({ unit, list, onOpen, onClose }) {
  const { t } = useT()
  return (
    <Modal title={`${t('Room')} ${unit.number} · ${t('Upcoming reservations')}`} onClose={onClose}>
      <div className="col">
        {list.map((b) => <ResRow key={b.id} b={b} onOpen={onOpen} />)}
      </div>
    </Modal>
  )
}

function ResRow({ b, onOpen }) {
  const { t } = useT()
  return (
    <button type="button" className="card booking-card click res-row" onClick={() => onOpen(b.id)}>
      <span className="avatar" aria-hidden="true">{initial(b.guest_name)}</span>
      <span className="info">
        <span><b>{b.guest_name}</b> <span className="muted small">#{b.reference}</span> <Badge kind={STATUS_KIND[b.status]}>{t(STATUS_TEXT[b.status])}</Badge> {b.source !== 'website' && <Badge kind="info">{t(SOURCE_LABEL[b.source] || b.source)}</Badge>}</span>
        <span className="small">{b.room_type} · {b.unit_number ? <b>{t('Room')} {b.unit_number}</b> : <span className="warn-text">{t('No room number yet')}</span>} · {num(b.guests)} {t('guests')}</span>
        <span className="small"><b>{shortDay(b.check_in)}</b> → <b>{shortDay(b.check_out)}</b> <span className="muted">({num(b.nights)} {t('nights')})</span>{b.arrival_time ? ` · ${t('arrives around')} ${clock(b.arrival_time)}` : ''}</span>
        <span className="small muted">{b.phone} · {money(b.total, { round: true })} · {t(b.payment_status === 'paid' ? 'Paid' : 'Not paid yet')}</span>
      </span>
    </button>
  )
}

function StayRow({ s, onOpen }) {
  const { t } = useT()
  return (
    <button type="button" className="card booking-card click res-row" onClick={() => onOpen(s.id)}>
      <span className="avatar" aria-hidden="true">{initial(s.guest_name)}</span>
      <span className="info">
        <span><b>{s.guest_name}</b> <Badge kind="info">{t('Room')} {s.room_number}</Badge> {s.overdue && <Badge kind="bad">{t('past check-out time')}</Badge>}</span>
        <span className="small">{t('Leaves')} {shortDay(s.expected_checkout)} {timeStr(s.expected_checkout)}{s.due > 0 ? ` · ${t('Due')} ${money(s.due, { round: true })}` : ''}</span>
        {s.phone && <span className="small muted">{s.phone}</span>}
      </span>
    </button>
  )
}

/** The reservations list: what needs doing today first, then what is coming. */
export function ReservationsTab({ board, onOpen, onOpenStay, onNew }) {
  const { t } = useT()
  const [q, setQ] = useState('')
  const today = board.today
  const match = (x) => !q || [x.guest_name, x.phone, x.reference, x.unit_number, x.room_number].some((v) => v && String(v).toLowerCase().includes(q.toLowerCase()))
  const bookings = board.bookings.filter(match)
  const sections = [
    ['Waiting for approval', 'New bookings from the website (and tentative ones). Keep a room number for each, then confirm it – or reject it.', bookings.filter((b) => b.status === 'pending'), 'b'],
    ['Arriving today', `Check-in from ${clock(board.checkin_time)}. Keep a room for each guest, then check them in when they come.`, bookings.filter((b) => b.status === 'confirmed' && b.check_in === today), 'b'],
    ['Not arrived yet', 'Their arrival day has passed and they have not checked in. Check them in, or mark them as a no-show to give the room back.', bookings.filter((b) => b.status === 'confirmed' && b.check_in < today), 'b'],
    ['Leaving today', `Check-out by ${clock(board.checkout_time)}.`, board.stays.filter((s) => s.status === 'in' && s.expected_checkout.slice(0, 10) <= today && match(s)), 's'],
    ['Coming up', 'Confirmed guests of the next 30 days.', bookings.filter((b) => b.status === 'confirmed' && b.check_in > today), 'b'],
    ['Dates passed, never checked in', 'These bookings ended without the guest coming. Mark them as a no-show or cancel them, so the records are right.', board.stale.filter(match), 'b'],
  ]
  return (
    <div className="col">
      <div className="row">
        <div style={{ flex: 1, minWidth: 220 }}><Search value={q} onChange={setQ} placeholder="Search name, phone, booking or room number" /></div>
        <button type="button" className="btn primary" onClick={() => onNew({})}>+ {t('New reservation')}</button>
      </div>
      {sections.map(([title, help, items, kind]) => (items.length > 0 || title === 'Arriving today') && (
        <section key={title} className="col">
          <div>
            <h3 className="res-section">{t(title)} <span className="muted">({num(items.length)})</span></h3>
            <div className="small muted">{t(help)}</div>
          </div>
          {items.length === 0 && <div className="card muted small">{t('Nobody is arriving today.')}</div>}
          {items.map((x) => (kind === 'b' ? <ResRow key={'b' + x.id} b={x} onOpen={onOpen} /> : <StayRow key={'s' + x.id} s={x} onOpen={onOpenStay} />))}
        </section>
      ))}
    </div>
  )
}

// ------------------------------------------------------------------ the room calendar (rooms down, nights across)
const CAL_DAYS = 14

function lanes(list) {
  const out = []
  for (const b of [...list].sort((x, y) => (x.check_in < y.check_in ? -1 : 1))) {
    const lane = out.find((l) => l[l.length - 1].check_out <= b.check_in)
    if (lane) lane.push(b)
    else out.push([b])
  }
  return out
}

export function CalendarTab({ onOpen, onOpenStay, onNew }) {
  const { t } = useT()
  const [start, setStart] = useState(todayISO())
  const { data, error, loading, reload } = useLoad(() => api.get(`/reservations?start=${start}&days=${CAL_DAYS}`), [start], 60000, ['rooms', 'bookings'])
  const days = useMemo(() => Array.from({ length: CAL_DAYS }, (_, i) => addDays(start, i)), [start])
  if (loading && !data) return <Loading />
  if (!data) return <ErrorBox error={error} retry={reload} />
  const end = addDays(start, CAL_DAYS)
  const col = (iso) => days.indexOf(iso < start ? start : iso) + 2
  const span = (from, to) => Math.max(1, (new Date((to > end ? end : to) + 'T00:00') - new Date((from < start ? start : from) + 'T00:00')) / 86400000)
  const types = data.types.filter((k) => data.units.some((u) => u.room_type_id === k.id) || data.bookings.some((b) => b.room_type_id === k.id))
  const grid = { gridTemplateColumns: `minmax(92px, 120px) repeat(${CAL_DAYS}, minmax(44px, 1fr))` }

  const bar = (b) => (
    <button key={'b' + b.id} type="button" className={'cal-bar ' + b.status} style={{ gridColumn: `${col(b.check_in)} / span ${span(b.check_in, b.check_out)}`, gridRow: 1 }}
      onClick={() => onOpen(b.id)} title={`${b.guest_name} · ${b.reference} · ${t(STATUS_TEXT[b.status])}`}>
      {b.guest_name}{b.status === 'pending' ? ' ?' : ''}
    </button>
  )
  const stayBar = (s) => {
    const from = s.checkin_at.slice(0, 10)
    const to = s.end > from ? s.end : addDays(from, 1)
    if (to <= start && start !== data.today) return null // left before this week
    const leavingToday = to <= start
    return (
      <button key={'s' + s.id} type="button" className={'cal-bar stay' + (s.status === 'out' ? ' out' : '') + (s.overdue ? ' overdue' : '')}
        style={{ gridColumn: leavingToday ? '2 / span 1' : `${col(from)} / span ${span(from, to)}`, gridRow: 1 }}
        onClick={() => onOpenStay(s.id)} title={`${s.guest_name} · ${t('Room')} ${s.room_number}`}>
        {leavingToday ? '↦ ' : ''}{s.guest_name}
      </button>
    )
  }

  return (
    <div className="col">
      <div className="row">
        <button type="button" className="btn sm" onClick={() => setStart(addDays(start, -7))}>← {t('Week before')}</button>
        <button type="button" className="btn sm" onClick={() => setStart(todayISO())}>{t('Today')}</button>
        <button type="button" className="btn sm" onClick={() => setStart(addDays(start, 7))}>{t('Week after')} →</button>
        <span className="small muted">{bsDate(start)} – {bsDate(addDays(end, -1))}</span>
        <span className="cal-legend small"><span className="cal-key confirmed" /> {t('confirmed')} <span className="cal-key pending" /> {t('waiting for approval')} <span className="cal-key stay" /> {t('in the house')}</span>
      </div>
      <div className="small muted">{t('Each column is one night. Tap a free square to take a reservation for that room and night; tap a name to open it.')}</div>
      <div className="cal card flush">
        <div className="cal-row cal-head" style={grid}>
          <div className="cal-label">{t('Room')}</div>
          {days.map((d) => (
            <div key={d} className={'cal-day' + (d === data.today ? ' today' : '') + (new Date(d + 'T00:00').getDay() === 6 ? ' sat' : '')}>
              <b>{bsDate(d, { year: false }).split(' ')[0]}</b><span>{bsDate(d, { year: false }).split(' ').slice(1).join(' ').slice(0, 5)}</span>
            </div>
          ))}
        </div>
        {types.map((k) => {
          const units = data.units.filter((u) => u.room_type_id === k.id)
          const unassigned = lanes(data.bookings.filter((b) => b.room_type_id === k.id && !b.unit_id))
          return (
            <div key={k.id} className="cal-type">
              <div className="cal-row cal-type-head" style={grid}>
                <div className="cal-label"><b>{k.name}</b></div>
                {days.map((d) => <div key={d} className={'cal-free' + (k.free[d] === 0 ? ' none' : '')} title={t('rooms left')}>{num(k.free[d] ?? 0)} {t('left')}</div>)}
              </div>
              {units.map((u) => (
                <div key={u.id} className="cal-row" style={grid}>
                  <div className="cal-label" style={{ gridRow: 1 }}><b>{u.number}</b> <Badge kind={UNIT_KIND[u.status]}>{t(u.status)}</Badge></div>
                  {days.map((d, i) => (
                    <button key={d} type="button" className="cal-cell" style={{ gridColumn: i + 2, gridRow: 1 }} disabled={d < data.today}
                      aria-label={`${t('New reservation')} · ${t('Room')} ${u.number} · ${bsDate(d)}`}
                      onClick={() => onNew({ room_type_id: k.id, unit_id: u.id, check_in: d, check_out: addDays(d, 1) })} />
                  ))}
                  {data.bookings.filter((b) => b.unit_id === u.id).map(bar)}
                  {data.stays.filter((s) => s.unit_id === u.id).map(stayBar)}
                </div>
              ))}
              {unassigned.map((lane, i) => (
                <div key={'lane' + i} className="cal-row unassigned" style={grid}>
                  <div className="cal-label small muted" style={{ gridRow: 1 }}>{t('No room number yet')}</div>
                  {lane.map(bar)}
                </div>
              ))}
              {!units.length && <div className="small muted cal-empty">{t('This room type has no numbered rooms yet. Ask the owner to add them under Settings.')}</div>}
            </div>
          )
        })}
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ one booking
export function ReservationModal({ id, rooms, onClose, onOpenStay }) {
  const { t } = useT()
  const { user, settings } = useAuth()
  const run = useRun()
  const { data: b, error, reload } = useLoad(() => api.get('/bookings/' + id), [id], 0, ['bookings', 'rooms'])
  const [sub, setSub] = useState(null) // checkin | edit | cancelled | no_show
  const act = async (fn, ok) => { const r = await run(fn, ok); if (r) reload(true); return r }
  if (!b) return <Modal title={t('Reservation')} onClose={onClose}>{error ? <ErrorBox error={error} /> : <Loading />}</Modal>
  const open = upcoming(b)
  const canBookings = (user?.permissions || []).includes('bookings')
  const setStatus = (status) => act(() => api.post(`/bookings/${b.id}/status`, { status }), status === 'confirmed' ? 'Booking confirmed' : status === 'pending' ? 'Booking reopened' : 'Saved')
  return (
    <>
      <Modal wide title={`${b.guest_name} · #${b.reference}`} onClose={onClose}
        footer={<>
          {open && <button className="btn danger-ghost" style={{ marginRight: 'auto' }} onClick={() => setSub('cancelled')}>{t(b.status === 'pending' ? 'Reject' : 'Cancel booking')}</button>}
          {b.allowed_statuses.includes('no_show') && <button className="btn" onClick={() => setSub('no_show')}>{t('Did not come (no-show)')}</button>}
          {(b.status === 'cancelled' || b.status === 'no_show') && <button className="btn" onClick={() => setStatus('pending')}>{t('Reopen booking')}</button>}
          {open && <button className="btn" onClick={() => setSub('edit')}>{t('Change booking')}</button>}
          {b.status === 'pending' && <button className="btn primary" disabled={!b.unit_id} title={b.unit_id ? '' : t('Choose a room number first')} onClick={() => setStatus('confirmed')}>{t('Confirm booking')}</button>}
          {b.can_check_in && <button className="btn primary" onClick={() => setSub('checkin')}>{t('Check in')}</button>}
          {b.stay && b.stay.status === 'in' && <button className="btn primary" onClick={() => onOpenStay(b.stay.id)}>{t('Open guest bill')}</button>}
        </>}>
        <div className="row mb">
          <Badge kind={STATUS_KIND[b.status]}>{t(STATUS_TEXT[b.status])}</Badge>
          <Badge kind="info">{t(b.source_label)}</Badge>
          <Badge kind={b.payment_status === 'paid' ? 'ok' : 'warn'}>{t(b.payment_status === 'paid' ? 'Paid' : 'Not paid yet')} · {money(b.total, { round: true })}</Badge>
          {canBookings && <Link className="small" to={`${ADMIN}/bookings/${b.id}`}>{t('Open on the Bookings page')} →</Link>}
        </div>
        {b.status_note && (b.status === 'cancelled' || b.status === 'no_show') && <div className="alert bad mb">{t('Reason')}: {b.status_note}</div>}
        {b.status === 'pending' && !b.unit_id && <div className="alert mb">{t('Choose a room number below, then confirm the booking.')}</div>}
        {b.status === 'confirmed' && b.check_in < todayISO() && <div className="alert mb">{t('The arrival day has passed and the guest has not checked in.')}</div>}
        <div className="grid2" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 300px), 1fr))', alignItems: 'start' }}>
          <dl className="kv">
            <dt>{t('Guest')}</dt><dd>{b.guest_name}</dd>
            <dt>{t('Phone')}</dt><dd><a href={'tel:' + b.phone.replace(/[^+\d]/g, '')}>{b.phone}</a></dd>
            <dt>{t('Email')}</dt><dd>{b.email ? <a href={'mailto:' + b.email}>{b.email}</a> : <span className="muted">—</span>}</dd>
            <dt>{t('Guests')}</dt><dd>{num(b.guests)}</dd>
            <dt>{t('Booked on')}</dt><dd>{dateBoth(b.created_at)} {timeStr(b.created_at)}</dd>
            <dt>{t('Booked by')}</dt><dd>{b.created_by || t(b.source === 'website' ? 'The guest, on the website' : SOURCE_LABEL[b.source] || b.source)}</dd>
            {b.special_requests && <><dt>{t('Requests')}</dt><dd style={{ whiteSpace: 'pre-line' }}>{b.special_requests}</dd></>}
            {b.admin_notes && <><dt>{t('Notes')}</dt><dd style={{ whiteSpace: 'pre-line' }}>{b.admin_notes}</dd></>}
          </dl>
          <dl className="kv">
            <dt>{t('Room type')}</dt><dd>{b.room_type}</dd>
            <dt>{t('Room number')}</dt><dd>{b.unit_number ? b.unit_number : <span className="warn-text">{t('Not given yet')}</span>}</dd>
            <dt>{t('Check-in')}</dt><dd>{dateBoth(b.check_in)}<div className="tiny muted">{t('from')} {clock(settings?.checkin_time || '14:00')}{b.arrival_time ? ` · ${t('arrives around')} ${clock(b.arrival_time)}` : ''}</div></dd>
            <dt>{t('Check-out')}</dt><dd>{dateBoth(b.check_out)}<div className={'tiny ' + (b.departure_time ? 'warn-text' : 'muted')}>{t('by')} {clock(b.departure_time || settings?.checkout_time || '12:00')}{b.departure_time ? ` · ${t('late check-out agreed')}` : ''}</div></dd>
            <dt>{t('Nights')}</dt><dd>{num(b.nights)}</dd>
            <dt>{t('Total')}</dt><dd>{money(b.total)}{open && <div><button className="btn ghost sm" onClick={() => act(() => api.post(`/bookings/${b.id}/payment`, { paid: b.payment_status !== 'paid' }), 'Saved')}>{t(b.payment_status === 'paid' ? 'Mark as not paid' : 'Mark as paid')}</button></div>}</dd>
            {b.stay && <><dt>{t('Stay')}</dt><dd>{t('Room')} {b.stay.room_number} · {dateBoth(b.stay.checkin_at)}{b.stay.bill_no ? ` · ${b.stay.bill_no}` : ''}</dd></>}
          </dl>
        </div>

        {open && <RoomPicker b={b} onChanged={() => reload(true)} />}

        <h3 className="res-section mt">{t('History')}</h3>
        <ol className="res-history">
          {b.history.map((h, i) => (
            <li key={i}><span className="tiny muted">{dateBoth(h.at)} {timeStr(h.at)}</span><span><b>{h.who}</b> · {h.summary}</span></li>
          ))}
          {b.history.length === 0 && <li className="muted small">{t('Nothing recorded yet.')}</li>}
        </ol>
      </Modal>
      {sub === 'checkin' && <BookingCheckIn booking={b} rooms={rooms} onClose={() => setSub(null)} onDone={(sid) => { setSub(null); reload(true); onOpenStay(sid) }} />}
      {sub === 'edit' && <EditReservation b={b} onClose={() => setSub(null)} onDone={() => { setSub(null); reload(true) }} />}
      {(sub === 'cancelled' || sub === 'no_show') && <StatusReason b={b} status={sub} onClose={() => setSub(null)} onDone={() => { setSub(null); reload(true) }} />}
    </>
  )
}

/** Keep a numbered room for the booking: every room of the booked type on every floor; taken ones say why. */
function RoomPicker({ b, onChanged }) {
  const { t } = useT()
  const run = useRun()
  const { data, error, reload } = useLoad(() => api.get(`/bookings/${b.id}/rooms`), [b.id, b.unit_id, b.check_in, b.check_out, b.room_type_id], 0, ['bookings', 'rooms'])
  const choose = async (unit_id) => {
    if (await run(() => api.post(`/bookings/${b.id}/room`, { unit_id }), unit_id ? 'Room kept for this guest' : 'Room given back')) { reload(true); onChanged() }
  }
  const list = data?.rooms || []
  const floors = [...new Set(list.map((r) => r.floor))].sort((x, y) => x - y)
  return (
    <div className="mt">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h3 className="res-section">{t('Room number')}</h3>
        {b.unit_number && b.status === 'pending' && <button className="btn sm" onClick={() => choose(null)}>{t('Stop keeping room {n}', { n: b.unit_number })}</button>}
        {b.unit_number && b.status === 'confirmed' && <span className="tiny muted">{t('A confirmed booking keeps its room. Choose another room to change it.')}</span>}
      </div>
      <div className="small muted mb">{t('Rooms that are free on every night of this booking can be chosen. The chosen room is kept for this guest; nobody else is given it.')}</div>
      {error && <ErrorBox error={error} retry={reload} />}
      {data && !list.length && <div className="alert bad small">{t('This room type has no numbered rooms yet. Ask the owner to add them under Settings.')}</div>}
      {data && list.length > 0 && !list.some((r) => r.free) && !b.unit_id && <div className="alert small mb">{t('No single room of this type is free for all these nights. Change another guest’s room, or the dates.')}</div>}
      {floors.map((fl) => (
        <div key={fl} className="mb">
          <div className="tiny bold muted mb">{t('Floor')} {num(fl)}</div>
          <div className="room-grid pick">
            {list.filter((r) => r.floor === fl).map((r) => (
              <button key={r.id} type="button" disabled={!r.free || r.assigned} aria-pressed={r.assigned}
                className={'room-card ' + (r.assigned ? 'available chosen' : r.free ? 'available' : 'maintenance')} title={r.reason}
                onClick={() => choose(r.id)}>
                <div className="row nowrap" style={{ justifyContent: 'space-between' }}>
                  <span className="no">{r.number}</span>
                  <Badge kind={UNIT_KIND[r.status]}>{t(r.status)}</Badge>
                </div>
                <div className="small">{r.assigned ? <b>{t('Kept for this guest')}</b> : r.free ? (r.maintenance_now ? t('Free · under repair now') : t('Free – tap to keep')) : <span className="muted">{r.reason}</span>}</div>
              </button>
            ))}
          </div>
        </div>
      ))}
    </div>
  )
}

function StatusReason({ b, status, onClose, onDone }) {
  const { t } = useT()
  const run = useRun()
  const [reason, setReason] = useState('')
  const noShow = status === 'no_show'
  const go = async () => { if (await run(() => api.post(`/bookings/${b.id}/status`, { status, reason }), noShow ? 'Marked as no-show' : 'Booking cancelled')) onDone() }
  return (
    <Modal title={t(noShow ? 'The guest did not come?' : b.status === 'pending' ? 'Reject this booking?' : 'Cancel this booking?')} onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>{t('Go back')}</button><button className="btn danger" onClick={go}>{t(noShow ? 'Yes, mark as no-show' : 'Yes, cancel it')}</button></>}>
      <div className="form">
        <div className="alert bad">{t(noShow ? 'The room is given back for other guests. The booking stays on record as a no-show.' : 'The room becomes free for other guests on these dates. Let the guest know by phone.')}{b.unit_number ? ` ${t('Room {n} is no longer kept.', { n: b.unit_number })}` : ''}</div>
        <Field label="Reason (optional)"><input value={reason} maxLength={200} onChange={(e) => setReason(e.target.value)} placeholder={t(noShow ? 'e.g. did not answer the phone' : 'e.g. guest changed plans')} autoFocus /></Field>
      </div>
    </Modal>
  )
}

/** Check in a confirmed booking: the kept room is chosen already; any other free room of the type can be taken instead. */
export function BookingCheckIn({ booking, rooms, onClose, onDone }) {
  const { t } = useT()
  const run = useRun()
  const opts = useLoad(() => api.get(`/bookings/${booking.id}/rooms`), [booking.id], 0, ['rooms', 'bookings'])
  const list = opts.data?.rooms || []
  const ready = (r) => (r.free || r.assigned) && ['available', 'cleaning'].includes(r.status)
  const stayOf = Object.fromEntries((rooms || []).filter((r) => r.stay).map((r) => [r.id, r.stay]))
  const [f, setF] = useState({ room_id: '', nationality: 'Nepali', id_type: 'Citizenship', id_number: '', address: '', customer_pan: '', notes: '' })
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    if (!opts.data || f.room_id) return
    const kept = list.find((r) => r.assigned && ready(r))
    const pick = kept || list.find((r) => ready(r) && r.status === 'available') || list.find(ready)
    if (pick) setF((x) => ({ ...x, room_id: pick.id }))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [opts.data])
  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    const st = await run(() => api.post(`/bookings/${booking.id}/check-in`, { ...f, room_id: Number(f.room_id) }), 'Guest checked in')
    setBusy(false)
    if (st) onDone(st.id)
  }
  return (
    <Modal title={`${t('Check in')} · ${booking.guest_name}`} onClose={onClose}
      footer={<><button type="button" className="btn" onClick={onClose}>{t('Cancel')}</button><button type="submit" form="bk-checkin" className="btn primary" disabled={busy || !f.room_id}>{t('Check in')}</button></>}>
      <form id="bk-checkin" className="form" onSubmit={submit}>
        <div className="small muted">#{booking.reference} · {booking.room_type} · {dateBoth(booking.check_in)} → {dateBoth(booking.check_out)}</div>
        <Field label="Room" required>
          {opts.loading && !opts.data ? <Loading /> : !list.length
            ? <div className="alert bad small">{t('This room type has no numbered rooms yet. Ask the owner to add them under Settings.')}</div>
            : <>
              {!list.some(ready) && <div className="alert bad small mb">{t('Every room of this type is in use. Free one first (check a guest out, or mark a cleaned room as available).')}</div>}
              <div className="room-grid pick">
                {list.map((r) => {
                  const ok = ready(r)
                  const chosen = Number(f.room_id) === r.id
                  return (
                    <button key={r.id} type="button" disabled={!ok} aria-pressed={chosen} title={ok ? '' : r.reason || t('This room is not free')}
                      className={'room-card ' + r.status + (chosen ? ' chosen' : '')} onClick={() => setF({ ...f, room_id: r.id })}>
                      <div className="row nowrap" style={{ justifyContent: 'space-between' }}>
                        <span className="no">{r.number}</span>
                        <Badge kind={UNIT_KIND[r.status]}>{t(r.status)}</Badge>
                      </div>
                      <div className="small muted">
                        {r.assigned ? <b>{t('Kept for this guest')}</b> : ok ? (r.status === 'cleaning' ? t('Needs cleaning first') : t('Free – tap to choose'))
                          : stayOf[r.id] ? `${stayOf[r.id].guest_name} · ${stayOf[r.id].overdue ? t('past check-out time') : `${t('Leaves')} ${bsDate(stayOf[r.id].expected_checkout, { year: false })}`}` : r.reason || t('Not available')}
                      </div>
                    </button>
                  )
                })}
              </div>
            </>}
        </Field>
        <div className="grid2">
          <Field label="Nationality"><In form={f} set={setF} k="nationality" /></Field>
          <Field label="ID type"><select value={f.id_type} onChange={(e) => setF({ ...f, id_type: e.target.value })}>{ID_TYPES.map((x) => <option key={x} value={x}>{t(x)}</option>)}</select></Field>
        </div>
        <div className="grid2">
          <Field label="ID number"><In form={f} set={setF} k="id_number" /></Field>
          <Field label="Company PAN (for company bill)"><In form={f} set={setF} k="customer_pan" /></Field>
        </div>
        <Field label="Address"><In form={f} set={setF} k="address" /></Field>
        <Field label="Notes"><In form={f} set={setF} k="notes" /></Field>
      </form>
    </Modal>
  )
}

// ------------------------------------------------------------------ taking a booking at the desk, and changing one
function useQuote(f, skipId) {
  const ok = f.room_type_id && f.check_in && f.check_out && f.check_out > f.check_in
  const rate = f.rate === '' || f.rate == null ? '' : `&rate=${Number(f.rate) || 0}`
  return useLoad(() => (ok ? api.get(`/reservations/quote?room_type_id=${f.room_type_id}&check_in=${f.check_in}&check_out=${f.check_out}${rate}${skipId ? `&skip_booking_id=${skipId}` : ''}`) : Promise.resolve(null)),
    [f.room_type_id, f.check_in, f.check_out, f.rate])
}

function QuoteBox({ quote, f }) {
  const { t } = useT()
  if (!f.check_out || f.check_out <= f.check_in) return <div className="alert small">{t('Choose a check-out date after the check-in date.')}</div>
  const q = quote.data
  if (!q) return quote.error ? <ErrorBox error={quote.error} /> : <Loading />
  return (
    <div className="card quote-box" style={{ background: 'var(--surface-2)' }}>
      {q.problem ? <div className="alert bad small mb">{t(q.problem)}</div> : <div className="small mb"><Badge kind="ok">{t('Available')}</Badge> {num(q.rooms_left)} {t('left of this type on the busiest night')}</div>}
      <div className="bill-lines">
        {q.nights.map((n) => (
          <div key={n.date} className="ln small"><span>{t('Night of')} {shortDay(n.date)}{n.offer ? ` · ${n.offer}` : ''}</span><span className="num">{money(n.price)}</span></div>
        ))}
        <div className="ln bold"><span>{t('Total')} ({num(q.nights.length)} {t('nights')}, {t('before tax')})</span><span className="num">{money(q.total)}</span></div>
      </div>
    </div>
  )
}

function UnitChoice({ quote, value, onChange, required }) {
  const { t } = useT()
  const units = quote.data?.free_units || []
  if (!units.length) return null
  return (
    <Field label={required ? 'Room number (needed to confirm)' : 'Room number (optional – can be chosen later)'} required={required}>
      <div className="chips wrap">
        <button type="button" className={'chip' + (!value ? ' active' : '')} onClick={() => onChange('')}>{t('Choose later')}</button>
        {units.map((u) => (
          <button key={u.id} type="button" disabled={!u.free} title={u.reason} className={'chip' + (Number(value) === u.id ? ' active' : '')} onClick={() => onChange(u.id)}>
            {u.number} <span className="muted tiny">· {t('Floor')} {num(u.floor)}</span>
          </button>
        ))}
      </div>
    </Field>
  )
}

function DateField({ label, value, min, onChange }) {
  const { t } = useT()
  return (
    <Field label={label} required>
      <DateInput value={value} min={min} onChange={onChange} required />
      {value && <span className="tiny muted">{adDate(value)}</span>}
      {!value && <span className="tiny muted">{t('Day, month and year (Nepali calendar)')}</span>}
    </Field>
  )
}

export function NewReservation({ prefill = {}, onClose, onDone }) {
  const { t } = useT()
  const run = useRun()
  const types = useLoad(() => api.get('/room-types'), [])
  const first = prefill.check_in || todayISO()
  const [f, setF] = useState({
    room_type_id: prefill.room_type_id || '', unit_id: prefill.unit_id || '', check_in: first, check_out: prefill.check_out || addDays(first, 1),
    guests: 1, title: 'Mr', first_name: '', last_name: '', phone: '', email: '', source: 'phone', arrival_time: '', departure_time: '',
    special_requests: '', admin_notes: '', rate: '', status: 'confirmed', paid: false,
  })
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    if (!f.room_type_id && types.data?.length) setF((x) => ({ ...x, room_type_id: types.data[0].id }))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [types.data])
  const quote = useQuote(f)
  const unitFree = !f.unit_id || (quote.data?.free_units || []).some((u) => u.id === Number(f.unit_id) && u.free)
  const kind = types.data?.find((k) => k.id === Number(f.room_type_id))
  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    const body = { ...f, room_type_id: Number(f.room_type_id), unit_id: f.unit_id && unitFree ? Number(f.unit_id) : null, guests: Number(f.guests) || 1, rate: f.rate === '' ? null : Number(f.rate) }
    const b = await run(() => api.post('/reservations', body), 'Reservation saved')
    setBusy(false)
    if (b) onDone(b.id)
  }
  const needsRoom = f.status === 'confirmed' && !(f.unit_id && unitFree)
  const ready = f.room_type_id && f.first_name.trim() && f.phone.trim() && quote.data && !quote.data.problem && !needsRoom
  return (
    <Modal wide title={t('New reservation')} onClose={onClose}
      footer={<><button type="button" className="btn" onClick={onClose}>{t('Cancel')}</button><button type="submit" form="new-res" className="btn primary" disabled={busy || !ready}>{t('Save reservation')}</button></>}>
      <form id="new-res" className="form" onSubmit={submit}>
        <div className="small muted">{t('For a guest who books by phone, message, an agent or at the desk for a later day. It holds the room exactly like a website booking.')}</div>
        <div className="grid2" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 320px), 1fr))', alignItems: 'start' }}>
          <div className="form">
            <Field label="Room type" required>
              <select value={f.room_type_id} onChange={(e) => setF({ ...f, room_type_id: e.target.value, unit_id: '' })}>
                {(types.data || []).map((k) => <option key={k.id} value={k.id}>{k.name} · {money(k.rate, { round: true })}</option>)}
              </select>
            </Field>
            <div className="grid2 keep">
              <DateField label="Check-in" value={f.check_in} min={todayISO()} onChange={(v) => setF({ ...f, check_in: v, check_out: f.check_out > v ? f.check_out : addDays(v, 1) })} />
              <DateField label="Check-out" value={f.check_out} min={addDays(f.check_in || todayISO(), 1)} onChange={(v) => setF({ ...f, check_out: v })} />
            </div>
            <div className="grid3 keep">
              <Field label={kind ? `${t('Guests')} (${t('up to')} ${num(kind.capacity ?? 20)})` : 'Guests'} required><In form={f} set={setF} k="guests" type="number" min="1" /></Field>
              <Field label="Arrives around (optional)"><input type="time" value={f.arrival_time} onChange={(e) => setF({ ...f, arrival_time: e.target.value })} /></Field>
              <LeaveField f={f} setF={setF} />
            </div>
            <UnitChoice quote={quote} value={unitFree ? f.unit_id : ''} required={f.status === 'confirmed'}
              onChange={(v) => setF({ ...f, unit_id: v, status: v ? f.status : 'pending' })} />
            {needsRoom && <div className="alert small">{t('Choose a room number to confirm, or save it as waiting.')}</div>}
            <QuoteBox quote={quote} f={f} />
            <Field label="Agreed price per night (optional)" hint="Leave empty to use the price list (seasonal prices included)."><In form={f} set={setF} k="rate" type="number" min="0" /></Field>
          </div>
          <div className="form">
            <div className="grid3 keep" style={{ gridTemplateColumns: '90px 1fr 1fr' }}>
              <Field label="Title"><select value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })}>{TITLES.map((x) => <option key={x}>{x}</option>)}</select></Field>
              <Field label="First name" required><In form={f} set={setF} k="first_name" autoFocus /></Field>
              <Field label="Last name"><In form={f} set={setF} k="last_name" /></Field>
            </div>
            <div className="grid2">
              <Field label="Phone" required><In form={f} set={setF} k="phone" type="tel" inputMode="tel" /></Field>
              <Field label="Email (optional)"><In form={f} set={setF} k="email" type="email" /></Field>
            </div>
            <Field label="Booked by">
              <select value={f.source} onChange={(e) => setF({ ...f, source: e.target.value })}>{SOURCES.map(([k, l]) => <option key={k} value={k}>{t(l)}</option>)}</select>
            </Field>
            <div className="chips wrap">
              {[['confirmed', 'Confirmed'], ['pending', 'Waiting (room not chosen yet)']].map(([k, l]) => (
                <button key={k} type="button" className={'chip' + (f.status === k ? ' active' : '')} onClick={() => setF({ ...f, status: k })}>{t(l)}</button>
              ))}
              <label className="chip" style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                <input type="checkbox" checked={f.paid} onChange={(e) => setF({ ...f, paid: e.target.checked })} /> {t('Paid in full already')}
              </label>
            </div>
            <Field label="Guest's requests"><textarea rows={2} value={f.special_requests} onChange={(e) => setF({ ...f, special_requests: e.target.value })} maxLength={1000} /></Field>
            <Field label="Notes for the hotel team"><textarea rows={2} value={f.admin_notes} onChange={(e) => setF({ ...f, admin_notes: e.target.value })} maxLength={4000} /></Field>
          </div>
        </div>
      </form>
    </Modal>
  )
}

/** The time the guest leaves on the last day. Empty: the hotel's usual check-out time; later is a late check-out. */
function LeaveField({ f, setF }) {
  const { settings } = useAuth()
  const usual = settings?.checkout_time || '12:00'
  return (
    <Field label="Leaves by" hint={f.departure_time && f.departure_time > usual ? 'Late check-out' : `Usual: ${clock(usual)}`}>
      <input type="time" value={f.departure_time} placeholder={usual} onChange={(e) => setF({ ...f, departure_time: e.target.value === usual ? '' : e.target.value })} />
    </Field>
  )
}

function EditReservation({ b, onClose, onDone }) {
  const { t } = useT()
  const run = useRun()
  const types = useLoad(() => api.get('/room-types'), [])
  const [f, setF] = useState({
    room_type_id: b.room_type_id, check_in: b.check_in, check_out: b.check_out, guests: b.guests, title: b.title, first_name: b.first_name,
    last_name: b.last_name, phone: b.phone, email: b.email, arrival_time: b.arrival_time, departure_time: b.departure_time || '', special_requests: b.special_requests,
    admin_notes: b.admin_notes, rate: '',
  })
  const [busy, setBusy] = useState(false)
  const changedStay = f.check_in !== b.check_in || f.check_out !== b.check_out || Number(f.room_type_id) !== b.room_type_id || f.rate !== ''
  const quote = useQuote(changedStay ? f : { ...f, room_type_id: '' }, b.id)
  const save = async (e) => {
    e.preventDefault()
    setBusy(true)
    const body = { ...f, room_type_id: Number(f.room_type_id), guests: Number(f.guests) || 1 }
    if (f.rate === '') delete body.rate
    else body.rate = Number(f.rate)
    const r = await run(() => api.patch(`/bookings/${b.id}`, body), 'Booking changed')
    setBusy(false)
    if (r) onDone()
  }
  return (
    <Modal wide title={`${t('Change booking')} · #${b.reference}`} onClose={onClose}
      footer={<><button type="button" className="btn" onClick={onClose}>{t('Cancel')}</button><button type="submit" form="edit-res" className="btn primary" disabled={busy || !f.first_name.trim()}>{t('Save changes')}</button></>}>
      <form id="edit-res" className="form" onSubmit={save}>
        <div className="small muted">{t('Nights that stay keep the price they were booked at. New nights take today’s price list, unless you type an agreed price per night.')}</div>
        <div className="grid2" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 320px), 1fr))', alignItems: 'start' }}>
          <div className="form">
            <Field label="Room type">
              <select value={f.room_type_id} onChange={(e) => setF({ ...f, room_type_id: e.target.value })}>
                {(types.data || []).map((k) => <option key={k.id} value={k.id}>{k.name}</option>)}
                {types.data && !types.data.some((k) => k.id === b.room_type_id) && <option value={b.room_type_id}>{b.room_type}</option>}
              </select>
            </Field>
            <div className="grid2 keep">
              <DateField label="Check-in" value={f.check_in} min={b.check_in < todayISO() ? b.check_in : todayISO()} onChange={(v) => setF({ ...f, check_in: v, check_out: f.check_out > v ? f.check_out : addDays(v, 1) })} />
              <DateField label="Check-out" value={f.check_out} min={addDays(f.check_in, 1)} onChange={(v) => setF({ ...f, check_out: v })} />
            </div>
            <div className="grid3 keep">
              <Field label="Guests"><In form={f} set={setF} k="guests" type="number" min="1" /></Field>
              <Field label="Arrives around"><input type="time" value={f.arrival_time} onChange={(e) => setF({ ...f, arrival_time: e.target.value })} /></Field>
              <LeaveField f={f} setF={setF} />
            </div>
            <Field label="Agreed price per night (optional)" hint="Every night at this price. Leave empty to keep the booked prices."><In form={f} set={setF} k="rate" type="number" min="0" /></Field>
            {changedStay && <QuoteBox quote={quote} f={f} />}
            {Number(f.room_type_id) !== b.room_type_id && b.unit_number && <div className="alert small">{t(b.status === 'confirmed'
              ? 'Room {n} is given back when the room type changes. The booking then waits until you keep a room of the new type and confirm it again.'
              : 'Room {n} is given back when the room type changes.', { n: b.unit_number })}</div>}
          </div>
          <div className="form">
            <div className="grid3 keep" style={{ gridTemplateColumns: '90px 1fr 1fr' }}>
              <Field label="Title"><select value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })}>{TITLES.map((x) => <option key={x}>{x}</option>)}</select></Field>
              <Field label="First name" required><In form={f} set={setF} k="first_name" /></Field>
              <Field label="Last name"><In form={f} set={setF} k="last_name" /></Field>
            </div>
            <div className="grid2">
              <Field label="Phone"><In form={f} set={setF} k="phone" type="tel" /></Field>
              <Field label="Email"><In form={f} set={setF} k="email" type="email" /></Field>
            </div>
            <Field label="Guest's requests"><textarea rows={2} value={f.special_requests} onChange={(e) => setF({ ...f, special_requests: e.target.value })} maxLength={1000} /></Field>
            <Field label="Notes for the hotel team"><textarea rows={2} value={f.admin_notes} onChange={(e) => setF({ ...f, admin_notes: e.target.value })} maxLength={4000} /></Field>
          </div>
        </div>
      </form>
    </Modal>
  )
}
