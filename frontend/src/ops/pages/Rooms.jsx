import { useEffect, useState } from 'react'
import { api } from '../api'
import { useAuth } from '../auth'
import PaymentPicker, { CASH, PayMethod, payReady } from '../components/PaymentPicker'
import { CancelBill, WaitingCancel, stayToCancel } from '../components/CancelBill'
import { PrintNow, StayInvoice } from '../components/Receipt'
import { adDate, bsDate, dateBoth, money, num, qty, timeStr, todayISO } from '../format'
import { useT } from '../i18n'
import { Badge, ErrorBox, Field, In, Icon, Loading, Modal, Search, Tabs, payLabel, roomType, useLoad, useRun } from '../ui'
import {
  BookingCheckIn, CalendarTab, ID_TYPES, NATIONS, NewReservation, ReservationModal, ReservationsTab,
  RoomReservationsModal, TodayStrip, WithoutRoom, clock, useBoard,
} from './Reservations'

export default function Rooms() {
  const { t } = useT()
  const [tab, setTab] = useState('rooms')
  const [hist, setHist] = useState('out')  // guest history: out | cancelled
  const { data: rooms, error, loading, reload } = useLoad(() => api.get('/rooms'), [], 30000, ['rooms', 'bookings'])
  const board = useBoard()
  const [pick, setPick] = useState(null) // room for check-in / status
  const [stayId, setStayId] = useState(null)
  const [bookingId, setBookingId] = useState(null)
  const [roomList, setRoomList] = useState(null) // "See N more" of one room
  const [newRes, setNewRes] = useState(null) // prefill of a new reservation
  const [checkIn, setCheckIn] = useState(null) // a booked guest checked in straight from their room card

  const today = board.data?.today || todayISO()
  const reservationsOf = (unitId) => (board.data?.bookings || []).filter((b) => b.unit_id === unitId)
  const arrivingIn = (unitId) => reservationsOf(unitId).filter((b) => b.check_in <= today)
  const refresh = () => { reload(true); board.reload(true) }
  const openStay = (sid) => { setBookingId(null); setStayId(sid) }

  return (
    <>
      <div className="page-head">
        <div><h1>{t('Front desk')}</h1><p className="sub">{t('Rooms, reservations (website, phone and desk), guests in the house and their bills')}</p></div>
        <button type="button" className="btn primary" style={{ marginLeft: 'auto' }} onClick={() => setNewRes({})}>+ {t('New reservation')}</button>
      </div>
      <Tabs value={tab} onChange={setTab} tabs={[['rooms', 'Room board'], ['calendar', 'Calendar'], ['reservations', 'Reservations'], ['inhouse', 'In-house guests'], ['history', 'Guest history']]}
        help={{
          rooms: 'All rooms at a glance, with the guests booked into each room. Tap a free room to check a guest in, an occupied room for the bill, or a reserved guest for their booking. Cleaning = the guest has left and the room needs cleaning; tap it when it is ready.',
          calendar: 'Every room for the next two weeks. See which nights are free, who is booked into which room, and take a reservation by tapping a free night.',
          reservations: 'Arrivals, departures and bookings to confirm, from the website and from the desk. Keep a room for each guest, check them in when they come, or mark a no-show.',
          inhouse: 'Guests staying in the hotel right now (not checked out yet). Tap a guest to add charges, take payment or check out. "Due" is what they still owe.',
          history: 'Guests who have already left, with their final bills. Cancelled check-ins and cancelled bills are under Cancelled.',
        }} />

      {tab === 'rooms' && (
        <>
          {board.data && <TodayStrip board={board.data} onPick={setTab} />}
          {board.data && <WithoutRoom board={board.data} onOpen={setBookingId} />}
          {loading && !rooms && <Loading />}
          {error && !rooms && <ErrorBox error={error} retry={reload} />}
          {rooms && (
            <RoomBoard rooms={rooms} board={board.data} today={today} onOpenRoom={(r) => (r.stay ? setStayId(r.stay.id) : setPick(r))}
              onOpenBooking={setBookingId} onMore={setRoomList} onCheckIn={setCheckIn} onChanged={refresh} />
          )}
        </>
      )}
      {tab === 'calendar' && <CalendarTab onOpen={setBookingId} onOpenStay={setStayId} onNew={setNewRes} />}
      {tab === 'reservations' && (board.data ? <ReservationsTab board={board.data} onOpen={setBookingId} onOpenStay={setStayId} onNew={setNewRes} />
        : board.error ? <ErrorBox error={board.error} retry={board.reload} /> : <Loading />)}
      {tab === 'inhouse' && <StayList params="status=in" onOpen={setStayId} />}
      {tab === 'history' && (
        <>
          <div className="chips mb" role="tablist">
            {[['out', 'Checked out'], ['cancelled', 'Cancelled']].map(([k, l]) => (
              <button key={k} role="tab" aria-selected={hist === k} className={'chip' + (hist === k ? ' active' : '')} onClick={() => setHist(k)}>{t(l)}</button>
            ))}
          </div>
          {hist === 'cancelled' && <div className="small muted mb">{t('Check-ins cancelled because they were a mistake, and stays whose bill the admin cancelled later (these show a bill number).')}</div>}
          <StayList key={hist} params={'status=' + hist} search onOpen={setStayId} />
        </>
      )}

      {pick && <RoomActions room={pick} rooms={rooms || []} arriving={arrivingIn(pick.id)} onOpenBooking={(id) => { setPick(null); setBookingId(id) }}
        onClose={() => setPick(null)} onDone={(sid) => { setPick(null); refresh(); if (sid) setStayId(sid) }} />}
      {roomList && <RoomReservationsModal unit={roomList} list={reservationsOf(roomList.id)} onOpen={(id) => { setRoomList(null); setBookingId(id) }} onClose={() => setRoomList(null)} />}
      {bookingId && <ReservationModal id={bookingId} rooms={rooms || []} onClose={() => { setBookingId(null); refresh() }} onOpenStay={openStay} />}
      {newRes && <NewReservation prefill={newRes} onClose={() => setNewRes(null)} onDone={(id) => { setNewRes(null); refresh(); setBookingId(id) }} />}
      {stayId && <StayModal id={stayId} onClose={() => { setStayId(null); refresh() }} />}
      {checkIn && <BookingCheckIn booking={checkIn} rooms={rooms || []} onClose={() => setCheckIn(null)}
        onDone={(sid) => { setCheckIn(null); refresh(); if (sid) setStayId(sid) }} />}
    </>
  )
}

// ------------------------------------------------------------------ the room board, floor by floor
const STATUSES = ['available', 'occupied', 'cleaning', 'maintenance']
const IDLE_TEXT = { available: 'Ready for a guest', cleaning: 'Guest has left: clean the room', maintenance: 'Not in use' }
const leavesOn = (st) => st.expected_checkout.slice(0, 10)

/** Every room, floor by floor: who is in it, who arrives, what needs doing next. Find a room or guest, or show only the
 * rooms that need something today. The usual next step (mark a cleaned room ready, check in the guest who has arrived)
 * is one tap on the card. */
function RoomBoard({ rooms, board, today, onOpenRoom, onOpenBooking, onMore, onCheckIn, onChanged }) {
  const { t } = useT()
  const run = useRun()
  const [filter, setFilter] = useState('all')
  const [q, setQ] = useState('')
  const bookings = board?.bookings || []
  const reservationsOf = (id) => bookings.filter((b) => b.unit_id === id)
  const arrivingIn = (id) => reservationsOf(id).filter((b) => b.check_in <= today)
  const tests = {
    all: () => true,
    ...Object.fromEntries(STATUSES.map((s) => [s, (r) => r.status === s])),
    arriving: (r) => !r.stay && arrivingIn(r.id).length > 0,
    leaving: (r) => !!r.stay && leavesOn(r.stay) <= today,
  }
  const count = (k) => rooms.filter(tests[k]).length
  const needle = q.trim().toLowerCase()
  const found = (r) => !needle || [r.number, r.type, r.type_ne, r.stay?.guest_name, ...reservationsOf(r.id).map((b) => b.guest_name)]
    .some((x) => x && String(x).toLowerCase().includes(needle))
  const shown = rooms.filter((r) => tests[filter](r) && found(r))
  const floors = [...new Set(rooms.map((r) => r.floor))].sort((a, b) => a - b)
  const markClean = async (r) => { if (await run(() => api.post(`/rooms/${r.id}/status`, { status: 'available' }), 'Room is ready for a guest')) onChanged() }

  const chips = [
    ['all', t('All')],
    ...STATUSES.map((s) => [s, <><span className={'dot ' + s} /> <span className="cap">{t(s)}</span></>]),
    ['arriving', <><span className="dot arriving" /> {t('Arriving today')}</>],
    ['leaving', <><span className="dot leaving" /> {t('Leaving today')}</>],
  ]
  return (
    <>
      <div className="board-tools">
        <div className="search-box">
          <Icon name="search" />
          <Search value={q} onChange={setQ} placeholder="Find a room or guest" />
        </div>
        <div className="chips" role="group" aria-label={t('Show')}>
          {chips.map(([k, label]) => {
            const n = count(k)
            if (n === 0 && k !== 'all' && filter !== k) return null
            return (
              <button key={k} type="button" aria-pressed={filter === k} className={'chip' + (filter === k ? ' active' : '')} onClick={() => setFilter(k)}>
                {label} <span className="chip-n">{num(n)}</span>
              </button>
            )
          })}
        </div>
      </div>

      {shown.length === 0 && <div className="empty">{t('No room matches. Clear the search or choose All.')}</div>}
      {floors.map((fl) => {
        const onFloor = rooms.filter((r) => r.floor === fl)
        const list = shown.filter((r) => r.floor === fl)
        if (!list.length) return null
        return (
          <section key={fl} className="floor">
            <div className="floor-title">
              <h3>{t('Floor')} {num(fl)}</h3>
              <span className="floor-rule" />
              <span className="floor-counts">
                {STATUSES.map((s) => {
                  const n = onFloor.filter((r) => r.status === s).length
                  return n ? <span key={s} title={t(s)}><span className={'dot ' + s} /> {num(n)} <span className="hide-sm">{t(s)}</span></span> : null
                })}
              </span>
            </div>
            <div className="room-grid board">
              {list.map((r) => (
                <RoomCard key={r.id} r={r} today={today} reservations={reservationsOf(r.id)} checkinTime={board?.checkin_time}
                  onOpen={() => onOpenRoom(r)} onCheckIn={onCheckIn} onMarkClean={() => markClean(r)} onOpenBooking={onOpenBooking} onMore={() => onMore(r)} />
              ))}
            </div>
          </section>
        )
      })}
    </>
  )
}

function RoomCard({ r, today, reservations, checkinTime, onOpen, onCheckIn, onMarkClean, onOpenBooking, onMore }) {
  const { t, lang } = useT()
  const st = r.stay
  const arriving = !st && reservations.find((b) => b.check_in <= today)
  const later = reservations.filter((b) => b !== arriving)
  const leavesToday = !!st && leavesOn(st) <= today
  const tone = st?.overdue ? 'late' : leavesToday ? 'leaving' : ''
  const next = later[0]
  return (
    <div className={'room-card ' + r.status + (arriving ? ' reserved-now' : '') + (tone ? ' ' + tone : '')}>
      <button type="button" className="room-main" onClick={onOpen}>
        <span className="room-top">
          <span className="no">{r.number}</span>
          <span className={'room-state ' + r.status}>{t(r.status)}</span>
        </span>
        <span className="room-type">{roomType(r, lang, t)}<span className="room-rate"> · {money(r.rate, { round: true })}</span></span>
        {st ? (
          <span className="room-body">
            <span className="room-guest">{st.guest_name}</span>
            <span className={'room-when ' + tone}>
              {st.overdue ? t('Past check-out time') : leavesToday ? `${t('Leaves today')} · ${timeStr(st.expected_checkout)}` : `${t('Leaves')} ${bsDate(st.expected_checkout, { year: false })}`}
            </span>
            <span className={'room-money ' + (st.due > 0 ? 'due' : 'paid')}>{st.due > 0 ? `${t('Due')} ${money(st.due, { round: true })}` : t('Fully paid')}</span>
          </span>
        ) : arriving ? (
          <span className="room-body arrive">
            <span className="room-when">{t(arriving.check_in < today ? 'Expected (late)' : 'Arrives today')} · {clock(arriving.arrival_time || checkinTime)}</span>
            <span className="room-guest">{arriving.guest_name}</span>
            {arriving.status === 'pending' && <span className="tiny">{t('to approve')}</span>}
          </span>
        ) : (
          <span className="room-body"><span className="room-when">{r.status === 'maintenance' && r.notes ? r.notes : t(IDLE_TEXT[r.status] || '')}</span></span>
        )}
      </button>

      {r.status === 'cleaning' ? (
        <div className="room-quick"><button type="button" className="btn sm soft" onClick={onMarkClean}><Icon name="check" /> {t('Mark clean')}</button></div>
      ) : arriving && r.status === 'available' ? (
        <div className="room-quick">
          {arriving.status === 'confirmed'
            ? <button type="button" className="btn sm primary" onClick={() => onCheckIn(arriving)}>{t('Check in')} {arriving.first_name}</button>
            : <button type="button" className="btn sm" onClick={() => onOpenBooking(arriving.id)}>{t('Open booking')}</button>}
        </div>
      ) : null}

      {next && (
        <button type="button" className="room-next" onClick={() => (later.length === 1 ? onOpenBooking(next.id) : onMore())}
          title={later.map((b) => `${bsDate(b.check_in, { year: false })} · ${b.guest_name}`).join('\n')}>
          <span className="lbl">{t('Next')}</span>
          {next.status === 'pending' && <span className="dot cleaning" title={t('to approve')} />}
          <span className="who"><b>{bsDate(next.check_in, { year: false })}</b> · {next.guest_name}</span>
          {later.length > 1 && <span className="more">+{num(later.length - 1)}</span>}
        </button>
      )}
    </div>
  )
}

function StayList({ params, search, onOpen }) {
  const { t } = useT()
  const cancelled = params.includes('status=cancelled')
  const [q, setQ] = useState('')
  const { data, error, loading, reload } = useLoad(() => api.get(`/stays?${params}${q ? '&q=' + encodeURIComponent(q) : ''}`), [q], 0, ['rooms'])
  return (
    <div className="col">
      {search && <Search value={q} onChange={setQ} placeholder="Search name, phone, ID or bill no." />}
      {loading && !data && <Loading />}
      {error && !data && <ErrorBox error={error} retry={reload} />}
      {data && (
        cancelled ? (
          <div className="card flush table-wrap">
            <table className="table">
              <thead><tr><th>{t('Room')}</th><th>{t('Guest')}</th><th>{t('Reason')}</th><th>{t('Cancelled on')}</th></tr></thead>
              <tbody>
                {data.map((s) => (
                  <tr key={s.id} className="click" onClick={() => onOpen(s.id)}>
                    <td><Badge kind="info">{s.room_number}</Badge></td>
                    <td><div className="bold">{s.guest_name}</div><div className="tiny muted">{s.phone || s.nationality}{s.bill_no ? ` · ${t('Cancelled bill')} ${s.bill_no}` : ''}</div></td>
                    <td>{s.cancel_reason || <span className="muted">{t('No reason given')}</span>}<div className="tiny muted">{t('by')} {s.cancelled_by || '—'}</div></td>
                    <td className="nowrap">{s.bill_no && <span className="tiny muted">{t('Check-out')} </span>}{adDate(s.checkout_at)} <span className="tiny muted">{timeStr(s.checkout_at)}</span></td>
                  </tr>
                ))}
                {data.length === 0 && <tr><td colSpan="4" className="empty">{t('No cancelled check-ins')}</td></tr>}
              </tbody>
            </table>
          </div>
        ) : (
        <div className="card flush table-wrap">
          <table className="table">
            <thead><tr><th>{t('Room')}</th><th>{t('Guest')}</th><th className="hide-sm">{t('Check-in')}</th><th>{t('Check-out')}</th><th className="right">{t(params.includes('in') && params.includes('status=in') ? 'Due' : 'Total')}</th></tr></thead>
            <tbody>
              {data.map((s) => (
                <tr key={s.id} className="click" onClick={() => onOpen(s.id)}>
                  <td><Badge kind="info">{s.room_number}</Badge></td>
                  <td><div className="bold">{s.guest_name}</div><div className="tiny muted">{s.phone || s.nationality}{s.bill_no ? ` · ${s.bill_no}` : ''}</div></td>
                  <td className="hide-sm">{adDate(s.checkin_at)}</td>
                  <td>{s.status === 'out' ? adDate(s.checkout_at) : bsDate(s.expected_checkout, { year: false })}</td>
                  <td className="right num">{money(s.status === 'in' ? s.due : s.grand_total, { round: true })}{s.cancel_requested && <div><Badge kind="warn">{t('Waiting for approval')}</Badge></div>}</td>
                </tr>
              ))}
              {data.length === 0 && <tr><td colSpan="5" className="empty">{t('Nothing found')}</td></tr>}
            </tbody>
          </table>
        </div>
        )
      )}
    </div>
  )
}

// ------------------------------------------------------------------ available / cleaning / maintenance room
function RoomActions({ room, rooms, arriving = [], onOpenBooking, onClose, onDone }) {
  const { t } = useT()
  const run = useRun()
  // A free room kept for a guest arriving today goes to that guest first; the walk-in form is one tap further.
  const [mode, setMode] = useState(room.status === 'available' && !arriving.length ? 'checkin' : 'menu')
  const [booking, setBooking] = useState(null)
  const setStatus = async (status) => { if (await run(() => api.post(`/rooms/${room.id}/status`, { status }), 'Updated')) onDone() }

  if (mode === 'checkin') return <CheckIn room={room} onClose={onClose} onDone={onDone} />
  if (booking) return <BookingCheckIn booking={booking} rooms={rooms} onClose={() => setBooking(null)} onDone={onDone} />
  return (
    <Modal title={`${t('Room')} ${room.number} · ${t(room.status)}`} onClose={onClose}>
      <div className="col">
        {arriving.map((b) => (
          <div key={b.id} className="card col" style={{ background: 'var(--surface-2)' }}>
            <div><b>{t('Kept for')} {b.guest_name}</b> <span className="muted small">#{b.reference}</span></div>
            <div className="small muted">{bsDate(b.check_in, { year: false })} → {bsDate(b.check_out, { year: false })} · {num(b.guests)} {t('guests')}{b.arrival_time ? ` · ${t('arrives around')} ${clock(b.arrival_time)}` : ''}</div>
            <div className="row">
              {b.status === 'confirmed' && <button className="btn primary" onClick={() => setBooking(b)}>{t('Check in')} {b.first_name}</button>}
              <button className="btn" onClick={() => onOpenBooking(b.id)}>{t(b.status === 'pending' ? 'Open booking (choose a room, then confirm)' : 'Open booking')}</button>
            </div>
          </div>
        ))}
        {room.status === 'available' && arriving.length > 0 && <button className="btn lg" onClick={() => setMode('checkin')}>{t('Check in a walk-in guest instead')}</button>}
        {room.status === 'cleaning' && <button className="btn primary lg" onClick={() => setStatus('available')}><Icon name="check" /> {t('Room is clean – mark available')}</button>}
        {room.status === 'maintenance' && <button className="btn primary lg" onClick={() => setStatus('available')}>{t('Repair finished – mark available')}</button>}
        {room.status !== 'maintenance' && <button className="btn lg" onClick={() => setStatus('maintenance')}>{t('Mark under maintenance')}</button>}
        {room.status === 'cleaning' && <button className="btn lg" onClick={() => setMode('checkin')}>{t('Check in a guest anyway')}</button>}
      </div>
    </Modal>
  )
}

function CheckIn({ room, onClose, onDone }) {
  const { t, lang } = useT()
  const run = useRun()
  const [f, setF] = useState({
    guest_name: '', phone: '', address: '', nationality: 'Nepali', id_type: 'Citizenship', id_number: '', customer_pan: '',
    adults: 1, children: 0, nights: 1, rate: room.rate, notes: '', adv_amount: '',
  })
  const [busy, setBusy] = useState(false)
  const [advBy, setAdvBy] = useState(CASH)
  const [idOther, setIdOther] = useState('')  // typed when ID type = Other
  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    const { adv_amount, ...rest } = f
    const body = { ...rest, id_type: f.id_type === 'Other' ? idOther.trim() : f.id_type, room_id: room.id, adults: Number(f.adults) || 1, children: Number(f.children) || 0, nights: Number(f.nights) || 1, rate: Number(f.rate) }
    if (Number(adv_amount) > 0) body.advance = { ...advBy, amount: Number(adv_amount) }
    const st = await run(() => api.post('/stays', body), 'Guest checked in')
    setBusy(false)
    if (st) onDone(st.id)
  }
  const foreign = f.nationality !== 'Nepali'
  return (
    <Modal title={`${t('Check in')} · ${t('Room')} ${room.number} (${roomType(room, lang, t)})`} onClose={onClose}
      footer={<><button type="button" className="btn" onClick={onClose}>{t('Cancel')}</button><button type="submit" form="checkin-form" className="btn primary" disabled={busy || !f.guest_name.trim() || (Number(f.adv_amount) > 0 && !payReady(advBy)) || (f.id_type === 'Other' && !idOther.trim())}>{t('Check in')}</button></>}>
      <form id="checkin-form" className="form" onSubmit={submit}>
        <Field required label="Guest name" required><In form={f} set={setF} k="guest_name" required autoFocus /></Field>
        <div className="grid2">
          <Field label="Phone"><In form={f} set={setF} k="phone" type="tel" inputMode="tel" /></Field>
          <Field label="Nationality">
            <input list="nations" value={f.nationality} onChange={(e) => setF({ ...f, nationality: e.target.value, id_type: e.target.value === 'Nepali' ? 'Citizenship' : 'Passport' })} />
            <datalist id="nations">{NATIONS.map((n) => <option key={n} value={n} />)}</datalist>
          </Field>
        </div>
        <div className="grid2">
          <Field label={foreign ? 'ID type (passport required for foreigners)' : 'ID type'}>
            <select value={f.id_type} onChange={(e) => setF({ ...f, id_type: e.target.value })}>{ID_TYPES.map((x) => <option key={x} value={x}>{t(x)}</option>)}</select>
          </Field>
          <Field label="ID number"><In form={f} set={setF} k="id_number" /></Field>
        </div>
        {f.id_type === 'Other' && <Field label="Specify ID type" required><input value={idOther} onChange={(e) => setIdOther(e.target.value)} maxLength={30} placeholder={t('e.g. Student card, Work permit')} autoFocus /></Field>}
        <Field label="Address"><In form={f} set={setF} k="address" /></Field>
        <div className="grid3 keep">
          <Field required label="Adults"><In form={f} set={setF} k="adults" type="number" min="1" /></Field>
          <Field label="Children"><In form={f} set={setF} k="children" type="number" min="0" /></Field>
          <Field required label="Nights"><In form={f} set={setF} k="nights" type="number" min="1" /></Field>
        </div>
        <div className="grid2">
          <Field required label="Rate per night (before tax)"><In form={f} set={setF} k="rate" type="number" min="0" /></Field>
          <Field label="Company PAN (for company bill)"><In form={f} set={setF} k="customer_pan" /></Field>
        </div>
        <div className="card" style={{ background: 'var(--surface-2)' }}>
          <div className="label mb">{t('Advance payment (optional)')}</div>
          <In form={f} set={setF} k="adv_amount" type="number" min="0" placeholder={t('Amount')} />
          {Number(f.adv_amount) > 0 && <div className="form mt"><PayMethod value={advBy} onChange={setAdvBy} amount={Number(f.adv_amount)} /></div>}
        </div>
        <Field label="Notes"><In form={f} set={setF} k="notes" /></Field>
      </form>
    </Modal>
  )
}

// ------------------------------------------------------------------ in-house guest / past stay
function StayModal({ id, onClose }) {
  const { t } = useT()
  const { user, settings, isVat } = useAuth()
  const run = useRun()
  const { data: st, error, reload } = useLoad(() => api.get('/stays/' + id), [id], 0, ['rooms', 'pos'])
  const [sub, setSub] = useState(null) // charge | pay | checkout | move | print | final | edit | cancel | cancelBill
  const isMgr = user.role === 'owner' || user.role === 'manager'

  const act = async (fn, ok) => { const r = await run(fn, ok); if (r) reload(true); return r }
  if (!st) return <Modal title={t('Guest')} onClose={onClose}>{error ? <ErrorBox error={error} /> : <Loading />}</Modal>
  const b = st.bill
  const inn = st.status === 'in'
  const cancelled = st.status === 'cancelled' && !st.bill_no // a check-in made by mistake: there never was a bill
  const billCancelled = st.status === 'cancelled' && !!st.bill_no

  return (
    <>
      <Modal wide title={`${t('Room')} ${st.room_number} · ${st.guest_name}`} onClose={onClose}
        footer={inn ? <>
          {isMgr && <button className="btn danger-ghost" style={{ marginRight: 'auto' }} onClick={() => setSub('cancel')}>{t('Cancel check-in')}</button>}
          <button className="btn" onClick={() => setSub('print')}><Icon name="print" /> {t('Print bill')}</button>
          <button className="btn" onClick={() => setSub('move')}>{t('Change room')}</button>
          <button className="btn" onClick={() => setSub('pay')}>{t('Take payment')}</button>
          <button className="btn primary" onClick={() => setSub('checkout')}>{t('Check out')}</button>
        </> : cancelled ? null : <>
          {!billCancelled && !st.cancel_requested && <button className="btn danger-ghost" style={{ marginRight: 'auto' }} onClick={() => setSub('cancelBill')}>{t('Cancel bill')}</button>}
          <button className="btn primary" onClick={() => setSub('print')}><Icon name="print" /> {t('Print invoice')}</button>
        </>}>
        {st.cancel_requested && <WaitingCancel kind="stay" id={id} onDone={() => reload(true)} />}
        {billCancelled && <div className="alert bad mb">{t('This bill was cancelled by {by}.', { by: st.cancelled_by || '—' })} {t('Reason')}: {st.cancel_reason}</div>}
        {cancelled && <div className="alert bad mb">{t('This check-in was cancelled on {date} by {by}.', { date: `${dateBoth(st.checkout_at)} ${timeStr(st.checkout_at)}`, by: st.cancelled_by || '—' })} {st.cancel_reason ? `${t('Reason')}: ${st.cancel_reason}` : t('No reason given')}</div>}
        <div className="grid2" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 300px), 1fr))', alignItems: 'start' }}>
          <div className="col">
            <dl className="kv">
              <dt>{t('Guest')}</dt><dd>{st.guest_name}</dd>
              {st.phone && <><dt>{t('Phone')}</dt><dd><a href={'tel:' + st.phone}>{st.phone}</a></dd></>}
              <dt>{t('Nationality')}</dt><dd>{st.nationality}</dd>
              {st.id_number && <><dt>{t(st.id_type || 'ID')}</dt><dd>{st.id_number}</dd></>}
              <dt>{t('Guests')}</dt><dd>{t('Adults')} {num(st.adults)}{st.children ? ` · ${t('Children')} ${num(st.children)}` : ''}</dd>
              <dt>{t('Check-in')}</dt><dd>{dateBoth(st.checkin_at)} {timeStr(st.checkin_at)}</dd>
              <dt>{inn ? t('Booked until') : cancelled ? t('Cancelled on') : t('Check-out')}</dt><dd>{dateBoth(inn ? st.expected_checkout : st.checkout_at)} {timeStr(inn ? st.expected_checkout : st.checkout_at)}</dd>
              {st.bill_no && <><dt>{t('Bill no.')}</dt><dd>{st.bill_no}</dd></>}
            </dl>
            {inn && (
              <div className="row">
                <button className="btn sm" onClick={() => act(() => api.patch('/stays/' + id, { extend_nights: -1 }))}>− {t('1 night')}</button>
                <button className="btn sm" onClick={() => act(() => api.patch('/stays/' + id, { extend_nights: 1 }))}>+ {t('1 night')}</button>
                <button className="btn sm" onClick={() => setSub('edit')}><Icon name="edit" /> {t('Edit')}</button>
              </div>
            )}
            {inn && <LeaveTime st={st} onSave={(v) => act(() => api.patch('/stays/' + id, { leave_time: v }), 'Saved')} />}
          </div>

          {!cancelled && <div className="bill-lines card">
            <div className="ln"><span>{t('Room')} {num(b.nights)} {t('night(s)')} × {money(st.rate)}</span><span className="num">{money(b.room_charge)}</span></div>
            {st.folio.map((f) => (
              <div className="ln" key={f.id}>
                <span>{f.description}{f.qty !== 1 ? ` × ${qty(f.qty)}` : ''} {inn && <button className="btn ghost sm icon" onClick={() => act(() => api.del(`/stays/${id}/folio/${f.id}`))} aria-label={t('Remove')}><Icon name="x" /></button>}</span>
                <span className="num">{money(f.qty * f.price)}</span>
              </div>
            ))}
            {b.discount > 0 && <div className="ln"><span>{t('Discount')}</span><span className="num">-{money(b.discount)}</span></div>}
            <div className="ln muted"><span>{t('Service charge')} {num(settings?.service_rate)}%</span><span className="num">{money(b.service_charge)}</span></div>
            {isVat && <div className="ln muted"><span>{t('VAT')} {num(settings?.vat_rate)}%</span><span className="num">{money(b.vat)}</span></div>}
            <div className="ln bold"><span>{t('Room total')}</span><span className="num">{money(b.room_total)}</span></div>
            {b.restaurant_orders.map((o) => (
              <div className="ln" key={o.id}><span>{t('Restaurant')} <span className="tiny muted">{o.bill_no}{o.outlet_name ? ` · ${o.outlet_name}` : ''}</span></span><span className="num">{money(o.total)}</span></div>
            ))}
            <div className="ln total"><span>{t('GRAND TOTAL')}</span><span className="num">{money(b.grand_total)}</span></div>
            {b.payments.map((p) => (
              <div className="ln muted" key={p.id}><span>{t(p.kind === 'advance' ? 'Advance' : p.kind === 'refund' ? 'Given back' : 'Paid')} · {payLabel(p)} · {adDate(p.created_at)}</span><span className="num">{p.amount < 0 ? money(-p.amount) : `-${money(p.amount)}`}</span></div>
            ))}
            {!billCancelled && <div className={'ln ' + (b.due > 0 ? 'due' : 'bold')}><span>{t('Balance due')}</span><span className="num">{money(b.due)}</span></div>}
            {inn && <button className="btn sm mt" onClick={() => setSub('charge')}><Icon name="plus" /> {t('Add charge')}</button>}
          </div>}
        </div>
      </Modal>

      {sub === 'charge' && <ChargeModal id={id} onClose={() => setSub(null)} onDone={() => { setSub(null); reload(true) }} />}
      {sub === 'cancelBill' && <CancelBill bill={stayToCancel(st, t)} onClose={() => setSub(null)} onDone={() => { setSub(null); reload(true) }} />}
      {sub === 'cancel' && <CancelStayModal st={st} onClose={() => setSub(null)} onDone={onClose} />}
      {sub === 'pay' && <AdvanceModal id={id} due={b.due} onClose={() => setSub(null)} onDone={() => { setSub(null); reload(true) }} />}
      {sub === 'move' && <MoveModal id={id} onClose={() => setSub(null)} onDone={() => { setSub(null); reload(true) }} />}
      {sub === 'edit' && <EditStay st={st} isMgr={isMgr} onClose={() => setSub(null)} onDone={() => { setSub(null); reload(true) }} />}
      {sub === 'checkout' && <CheckoutModal st={st} onClose={() => setSub(null)} onDone={() => { reload(true); setSub('final') }} />}
      {/* after check-out ('final') wait for the closed stay: the one on the screen is still the provisional bill */}
      {(sub === 'print' || (sub === 'final' && !inn)) && settings && <PrintNow onDone={() => setSub(null)}><StayInvoice stay={st} settings={settings} /></PrintNow>}
    </>
  )
}

/** The time the guest leaves on their last day: the hotel's usual check-out time, or a later one agreed with them. */
function LeaveTime({ st, onSave }) {
  const { t } = useT()
  const { settings } = useAuth()
  const usual = settings?.checkout_time || '12:00'
  const current = st.expected_checkout.slice(11, 16)
  const [v, setV] = useState(current)
  useEffect(() => setV(current), [current])
  return (
    <div className="row mt" style={{ alignItems: 'flex-end' }}>
      <Field label="Leaves by (last day)" hint={current > usual ? t('Late check-out agreed') : `${t('Usual')}: ${clock(usual)}`}>
        <input type="time" value={v} onChange={(e) => setV(e.target.value)} />
      </Field>
      <button className="btn sm" disabled={!v || v === current} onClick={() => onSave(v === usual ? '' : v)}>{t('Save time')}</button>
    </div>
  )
}

/** "Are you sure?" for undoing a check-in made by mistake. The server refuses if money was already taken. */
function CancelStayModal({ st, onClose, onDone }) {
  const { t } = useT()
  const run = useRun()
  const [reason, setReason] = useState('')
  const go = async () => { if (await run(() => api.post(`/stays/${st.id}/cancel`, { reason }), 'Check-in cancelled')) onDone() }
  return (
    <Modal title={t('Cancel this check-in?')} onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>{t('No, keep the guest')}</button><button className="btn danger" onClick={go}>{t('Yes, cancel check-in')}</button></>}>
      <div className="form">
        <div className="alert bad">{t('Are you sure you want to cancel the check-in of {guest} in Room {room}? The room becomes available again and no bill is made. Use this only if the check-in was a mistake.', { guest: st.guest_name, room: st.room_number })}</div>
        <Field label="Reason (optional)"><input value={reason} onChange={(e) => setReason(e.target.value)} placeholder={t('e.g. wrong room, guest did not arrive')} autoFocus /></Field>
        <div className="small muted">{t('If the guest already paid, or restaurant bills were charged to the room, use Check out instead.')}</div>
      </div>
    </Modal>
  )
}

function ChargeModal({ id, onClose, onDone }) {
  const { t, lang } = useT()
  const run = useRun()
  const presets = useLoad(() => api.get('/room-charges'), [], 0, ['settings'])  // managed in Settings → Rooms & tables → Room bill charges
  const [f, setF] = useState({ description: '', qty: 1, price: '' })
  const save = async () => { if (await run(() => api.post(`/stays/${id}/folio`, { ...f, qty: Number(f.qty), price: Number(f.price) }), 'Charge added')) onDone() }
  return (
    <Modal title={t('Add charge to room bill')} onClose={onClose} footer={<><button className="btn" onClick={onClose}>{t('Cancel')}</button><button className="btn primary" disabled={!f.description || !f.price} onClick={save}>{t('Add')}</button></>}>
      <div className="form">
        {(presets.data || []).length > 0 && <div className="chips wrap">{presets.data.map((c) => <button key={c.id} type="button" className={'chip' + (f.description === c.name ? ' active' : '')} onClick={() => setF({ ...f, description: c.name, price: c.price || '' })}>{lang === 'ne' && c.name_ne ? c.name_ne : c.name}{c.price > 0 && <span className="muted num"> · {money(c.price, { round: true })}</span>}</button>)}</div>}
        {presets.data && presets.data.length === 0 && <div className="small muted">{t('No quick charges yet. Type a description below, or ask the owner to add some in Settings.')}</div>}
        <Field label="Description" required><In form={f} set={setF} k="description" /></Field>
        <div className="grid2"><Field label="Quantity" required><In form={f} set={setF} k="qty" type="number" min="0" /></Field><Field label="Price each (before tax)" required><In form={f} set={setF} k="price" type="number" min="0" /></Field></div>
      </div>
    </Modal>
  )
}

function AdvanceModal({ id, due, onClose, onDone }) {
  const { t } = useT()
  const run = useRun()
  const [f, setF] = useState({ amount: due > 0 ? due : '' })
  const [by, setBy] = useState(CASH)
  const save = async () => { if (await run(() => api.post(`/stays/${id}/payments`, { ...by, amount: Number(f.amount) }), 'Payment saved')) onDone() }
  return (
    <Modal title={t('Take payment / advance')} onClose={onClose} footer={<><button className="btn" onClick={onClose}>{t('Cancel')}</button><button className="btn primary" disabled={!(Number(f.amount) > 0) || !payReady(by)} onClick={save}>{t('Save')}</button></>}>
      <div className="form">
        <Field label="Amount" required><In form={f} set={setF} k="amount" type="number" min="0" /></Field>
        <PayMethod value={by} onChange={setBy} amount={Number(f.amount)} />
      </div>
    </Modal>
  )
}

function MoveModal({ id, onClose, onDone }) {
  const { t, lang } = useT()
  const run = useRun()
  const { data } = useLoad(() => api.get('/rooms'), [], 0, ['rooms'])
  const free = data?.filter((r) => r.status === 'available') || []
  const go = async (rid) => { if (await run(() => api.post(`/stays/${id}/move`, { room_id: rid }), 'Room changed')) onDone() }
  return (
    <Modal title={t('Change room')} onClose={onClose}>
      {!data ? <Loading /> : free.length === 0 ? <div className="empty">{t('No free rooms')}</div> : (
        <div className="room-grid">{free.map((r) => <button key={r.id} className="room-card available" onClick={() => go(r.id)}><span className="no">{r.number}</span><span className="small muted">{roomType(r, lang, t)} · {money(r.rate, { round: true })}</span></button>)}</div>
      )}
    </Modal>
  )
}

function EditStay({ st, isMgr, onClose, onDone }) {
  const { t } = useT()
  const run = useRun()
  const [f, setF] = useState({ guest_name: st.guest_name, phone: st.phone, nationality: st.nationality, id_type: st.id_type, id_number: st.id_number, customer_pan: st.customer_pan, rate: st.rate, discount: st.discount, notes: st.notes })
  const save = async () => {
    const body = { ...f, rate: Number(f.rate) }
    if (isMgr) body.discount = Number(f.discount) || 0; else delete body.discount
    if (await run(() => api.patch('/stays/' + st.id, body), 'Saved')) onDone()
  }
  return (
    <Modal title={t('Edit guest')} onClose={onClose} footer={<><button className="btn" onClick={onClose}>{t('Cancel')}</button><button className="btn primary" onClick={save}>{t('Save')}</button></>}>
      <div className="form">
        <Field required label="Guest name"><In form={f} set={setF} k="guest_name" /></Field>
        <div className="grid2"><Field label="Phone"><In form={f} set={setF} k="phone" /></Field><Field label="Nationality"><In form={f} set={setF} k="nationality" /></Field></div>
        <div className="grid2"><Field label="ID type"><In form={f} set={setF} k="id_type" /></Field><Field label="ID number"><In form={f} set={setF} k="id_number" /></Field></div>
        <div className="grid2"><Field required label="Rate per night (before tax)"><In form={f} set={setF} k="rate" type="number" /></Field><Field label="Company PAN"><In form={f} set={setF} k="customer_pan" /></Field></div>
        {isMgr ? <Field label="Discount (Rs, before tax)"><In form={f} set={setF} k="discount" type="number" /></Field> : <div className="alert">{t('Only the manager can give a discount')}</div>}
        <Field label="Notes"><In form={f} set={setF} k="notes" /></Field>
      </div>
    </Modal>
  )
}

function CheckoutModal({ st, onClose, onDone }) {
  const { t } = useT()
  const run = useRun()
  // Preview exactly what check-out will charge (nights actually stayed, not the booked nights).
  const { data: pv } = useLoad(() => api.get(`/stays/${st.id}?final=true`), [st.id])
  const [rows, setRows] = useState([])
  const [valid, setValid] = useState(false)
  const b = (pv || st).bill
  const due = b.due
  const go = async () => { if (await run(() => api.post(`/stays/${st.id}/checkout`, { payments: due > 0.01 ? rows : [] }), 'Checked out')) onDone() }
  return (
    <Modal title={t('Check out')} onClose={onClose} footer={<><button className="btn" onClick={onClose}>{t('Cancel')}</button><button className="btn primary lg" disabled={!pv || (due > 0.01 && !valid)} onClick={go}>{t('Confirm check-out')}</button></>}>
      <div className="form">
        {!pv && <Loading />}
        <dl className="kv">
          <dt>{t('Nights stayed')}</dt><dd className="num">{num(b.nights)}</dd>
          <dt>{t('Grand total')}</dt><dd className="num">{money(b.grand_total)}</dd>
          <dt>{t('Already paid')}</dt><dd className="num">{money(b.paid)}</dd>
          <dt className="bold">{t('Balance due')}</dt><dd className="num" style={{ fontSize: 20 }}>{money(due)}</dd>
        </dl>
        {pv && (due > 0.01 ? <PaymentPicker total={due} onChange={(r, v) => { setRows(r); setValid(v) }} />
          : due < -0.01 ? <div className="alert">{t('Guest paid more than the bill – refund')} {money(-due)}</div>
          : <div className="alert" style={{ background: 'var(--brand-soft)', color: 'var(--brand-strong)' }}>✓ {t('Fully paid')}</div>)}
      </div>
    </Modal>
  )
}
