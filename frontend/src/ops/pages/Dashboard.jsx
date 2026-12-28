import { useState } from 'react'
import { useNavigate } from 'react-router'
import { OPS } from '../paths'
import { api } from '../api'
import { api as rootApi } from '../../lib/api'
import { ADMIN } from '../../config/admin'
import OutletFilter from '../components/OutletFilter'
import StackedBars from '../components/StackedBars'
import { adDate, bsDate, money, num, qty } from '../format'
import { useT } from '../i18n'
import { useAuth } from '../auth'
import { Badge, ErrorBox, Loading, Stat, methodLabel, useLoad, useRun } from '../ui'
import { ReservationModal } from './Reservations'

/** New website bookings: the front desk keeps a room number for each and confirms it (in the booking), or rejects it. */
function WebsiteBookings({ onChanged }) {
  const { t } = useT()
  const nav = useNavigate()
  const run = useRun()
  const [openId, setOpenId] = useState(null)
  const { data, error, loading, reload } = useLoad(() => rootApi('/api/admin/bookings', { query: { status: 'pending', page_size: 8, sort: 'check_in', order: 'asc' } }), [], 30000, ['bookings'])
  const reject = async (b) => {
    if (!window.confirm(t('Reject this booking? The guest will not get a room.'))) return
    if (await run(() => rootApi('/api/admin/bookings/' + b.id, { method: 'PATCH', body: { status: 'cancelled' } }), 'Booking rejected')) { reload(true); onChanged() }
  }
  return (
    <section className="card" style={{ gridColumn: '1 / -1' }}>
      <div className="card-head">
        <h2>{t('New website bookings')}</h2>
        {data && data.total > 0 && <Badge kind="warn">{num(data.total)} {t('waiting')}</Badge>}
        <span className="spacer" />
        <button className="btn sm" onClick={() => nav(ADMIN + '/bookings')}>{t('All bookings')}</button>
      </div>
      {loading && !data && <Loading />}
      {!data && error && <ErrorBox error={error} retry={reload} />}
      {data && data.items.length > 0 && <div className="small muted mb">{t('Keep a room number for each new website booking, then confirm it – or reject it.')}</div>}
      {data && data.items.length === 0 && <div className="empty">✓ {t('No bookings are waiting for approval')}</div>}
      {data?.items.map((b) => (
        <div className="list-row" key={b.id}>
          <div style={{ minWidth: 0 }}>
            <div className="bold">{b.title} {b.first_name} {b.last_name} <span className="muted small">· {b.phone}</span></div>
            <div className="tiny muted">{b.room.name} · {bsDate(b.check_in, { year: false })} → {bsDate(b.check_out, { year: false })} · {num(b.nights)} {t('nights')} · {num(b.guests)} {t('guests')} · {t('Pays at reception')}</div>
          </div>
          <span className="spacer" />
          <b className="num">{money(b.total_amount, { round: true })}</b>
          <button className="btn primary sm" onClick={() => setOpenId(b.id)}>{t('Choose room')}</button>
          <button className="btn sm" onClick={() => reject(b)}>{t('Reject')}</button>
        </div>
      ))}
      {openId && <ReservationModal id={openId} rooms={[]} onClose={() => { setOpenId(null); reload(true); onChanged() }} onOpenStay={() => nav(OPS.rooms)} />}
    </section>
  )
}

export default function Dashboard() {
  const { t } = useT()
  const [one, setOne] = useState(null) // one restaurant, or null for the whole hotel
  return (
    <div className="col" style={{ gap: 14 }}>
      <div className="page-head">
        <h1>{t('Dashboard')}</h1>
        <span className="muted">{t('Updates automatically')}</span>
      </div>
      <OutletFilter value={one} onChange={setOne} />
      <Numbers key={one?.key} one={one} />
    </div>
  )
}

/** One restaurant shows its sales, money, open bills and best sellers; rooms, guests, bookings and stock are the hotel's. */
function Numbers({ one }) {
  const { t, lang } = useT()
  const nav = useNavigate()
  const { isVat, settings } = useAuth()
  const { data: d, error, loading, reload } = useLoad(() => api.get('/dashboard' + (one ? '?outlet=' + encodeURIComponent(one.key) : '')), [], 30000, ['bookings', 'rooms', 'pos', 'stock', 'settings'])
  if (loading && !d) return <Loading />
  if (!d) return <ErrorBox error={error} retry={reload} />

  const diff = d.yesterday.total ? ((d.today.total - d.yesterday.total) / d.yesterday.total) * 100 : null
  const topMax = Math.max(...d.top_items.map((x) => x.amount), 1)
  const cashTotal = Object.values(d.collected_by_method).reduce((a, b) => a + b, 0)

  return (
    <>
      {error && <ErrorBox error={error} />}

      <div className="stats">
        <Stat hero k="Today's sales" v={money(d.today.total, { round: true })}
          s={diff == null ? t('No sales yesterday') : <>{diff >= 0 ? '▲' : '▼'} {num(Math.abs(diff), 0)}% {t('vs yesterday')}</>} />
        {!one && <><Stat k="Restaurant today" v={money(d.today.restaurant, { round: true })} s={t(isVat ? 'incl. VAT & service' : 'incl. service charge')} />
        <Stat k="Rooms today" v={money(d.today.rooms, { round: true })} s={t('from check-outs')} />
        <Stat k="Rooms occupied" v={`${num(d.rooms.occupied)} / ${num(d.rooms.total)}`} s={`${num(d.rooms.occupancy_pct)}% · ${num(d.rooms.guests_in_house)} ${t('guests')}`} onClick={() => nav(OPS.rooms)} />
        </>}
        {!one && d.bookings && <Stat k="Website bookings to approve" v={num(d.bookings.pending)} s={`${num(d.bookings.arrivals_today)} ${t('arriving today')} · ${num(d.bookings.departures_today)} ${t('leaving today')}`} onClick={() => nav(OPS.rooms)} />}
        {!one && d.housekeeping && <Stat k="Rooms to clean / under repair" v={`${num(d.housekeeping.cleaning)} / ${num(d.housekeeping.maintenance)}`} s={t('housekeeping and maintenance')} onClick={() => nav(OPS.rooms)} />}
        <Stat k="Open bills" v={num(d.open_orders.count)} s={money(d.open_orders.amount, { round: true })} onClick={() => nav(OPS.pos)} />
        {!one && <Stat k="Low stock items" v={num(d.low_stock_count)} s={`${t('Stock value')}: ${money(d.stock_value, { round: true })}`} onClick={() => nav(OPS.stock)} />}
      </div>

      <div className="grid2" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 420px), 1fr))' }}>
        {!one && <WebsiteBookings onChanged={() => reload(true)} />}
        <section className="card">
          <div className="card-head"><h2>{t('Last 7 days')}</h2></div>
          <StackedBars
            data={d.series}
            total={(x) => x.restaurant + x.rooms}
            xLabel={(x, long, compact) => (long ? `${bsDate(x.date)} · ${adDate(x.date)}` : compact ? (() => { const [d, m] = bsDate(x.date, { year: false }).split(' '); return d === '1' ? `${d} ${m}` : d })() : bsDate(x.date, { year: false }))}
            series={[{ key: 'restaurant', label: 'Restaurant', color: 'var(--series-1)' }, ...(one ? [] : [{ key: 'rooms', label: 'Rooms', color: 'var(--series-2)' }])]}
          />
        </section>

        <section className="card">
          <div className="card-head"><h2>{t('Money collected today')}</h2><span className="spacer" /><b className="num">{money(cashTotal, { round: true })}</b></div>
          {Object.keys(d.collected_by_method).length === 0 && <div className="empty">{t('No payments yet today')}</div>}
          {Object.entries(d.collected_by_method).map(([m, v]) => (
            <div className="list-row" key={m}><span className="bold">{methodLabel(m)}</span><span className="spacer" /><span className="num">{money(v, { round: true })}</span></div>
          ))}
          <div className="tiny muted mt">{t(one ? 'Bills put on a room are not in here: the guest pays them at check-out.' : 'Includes advances taken from guests.')}</div>
        </section>

        {!one && d.by_outlet?.some((o) => o.name) && <section className="card">
          <div className="card-head"><h2>{t('Restaurants today')}</h2></div>
          {d.by_outlet.map((o) => <div className="list-row" key={o.name}><span className="bold">{o.name || settings?.business_name}</span><span className="muted small">{num(o.bills)}×</span><span className="spacer" /><span className="num">{money(o.amount, { round: true })}</span></div>)}
        </section>}

        {!one && <section className="card">
          <div className="card-head"><h2>{t('Guests in house')}</h2><span className="spacer" />
            {d.rooms.departures_due > 0 && <Badge kind="warn">{num(d.rooms.departures_due)} {t('due to leave today')}</Badge>}</div>
          {d.guests.length === 0 && <div className="empty">{t('No guests in house')}</div>}
          {d.guests.map((g) => (
            <div className="list-row" key={g.id} onClick={() => nav(OPS.rooms)} style={{ cursor: 'pointer' }}>
              <span className="badge info">{g.room}</span>
              <div style={{ minWidth: 0 }}>
                <div className="bold" style={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>{g.guest_name}</div>
                <div className="tiny muted">{t('Leaves')} {bsDate(g.expected_checkout, { year: false })}</div>
              </div>
              <span className="spacer" />
              <span className={'num bold ' + (g.due > 0 ? '' : 'muted')}>{g.due > 0 ? money(g.due, { round: true }) : t('Paid')}</span>
            </div>
          ))}
        </section>}

        <section className="card">
          <div className="card-head"><h2>{t('Best sellers (7 days)')}</h2></div>
          {d.top_items.length === 0 && <div className="empty">{t('No sales yet')}</div>}
          {d.top_items.map((it) => (
            <div className="hbar" key={it.name}>
              <span title={it.name} style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{it.name}</span>
              <div className="track"><div className="fill" style={{ width: (it.amount / topMax) * 100 + '%' }} /></div>
              <span className="num small">{num(it.qty)} × · {money(it.amount, { round: true })}</span>
            </div>
          ))}
        </section>

        {!one && <section className="card">
          <div className="card-head"><h2>{t('Running low')}</h2><span className="spacer" /><button className="btn sm" onClick={() => nav(OPS.stock)}>{t('Open stock')}</button></div>
          {d.low_stock.length === 0 && <div className="empty">✓ {t('Everything is well stocked')}</div>}
          {d.low_stock.map((i) => (
            <div className="list-row" key={i.id}>
              <span className="bold">{lang === 'ne' && i.name_ne ? i.name_ne : i.name}</span>
              <span className="spacer" />
              <Badge kind={i.stock <= 0 ? 'bad' : 'warn'}>{qty(i.stock)} {i.unit} {t('left')}</Badge>
            </div>
          ))}
        </section>}
      </div>
    </>
  )
}
