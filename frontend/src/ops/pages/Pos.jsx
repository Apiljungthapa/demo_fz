import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router'
import { api } from '../api'
import { useAuth } from '../auth'
import { CancelBill, WaitingCancel, orderToCancel } from '../components/CancelBill'
import KotReceipt, { KitchenSlip } from '../components/KotReceipt'
import OutletSelect from '../components/OutletSelect'
import { CASH, PayMethod, payReady } from '../components/PaymentPicker'
import { OrderReceipt, PrintNow } from '../components/Receipt'
import { duration, minutesAgo, money, num, timeStr } from '../format'
import { useT } from '../i18n'
import { Badge, ErrorBox, Field, Icon, Loading, Modal, Search, Stat, Tabs, nameOf, useLoad, useOnLive, useRun } from '../ui'

const OUTLET = 'ops_outlet'

export default function Pos() {
  const { t, lang } = useT()
  const [params, setParams] = useSearchParams()
  const [orderId, setOrderId] = useState(() => Number(params.get('order')) || null) // ?order=12: opened from the kitchen screen
  const [tab, setTab] = useState('tables')
  const run = useRun()

  const { data: outlets } = useLoad(() => api.get('/outlets'), [], 0, ['settings'])
  const [ask, setAsk] = useState(null) // a new bill waiting for its restaurant to be chosen
  const [shown, setShown] = useState(() => Number(localStorage.getItem(OUTLET)) || 0) // this device works for one restaurant: 0 = all
  const outlet = outlets?.some((x) => x.id === shown) ? shown : 0
  const show = (id) => { setShown(id); localStorage.setItem(OUTLET, String(id)) }

  const create = async (body) => {
    setAsk(null)
    const o = await run(() => api.post('/orders', body))
    if (o?.id) setOrderId(o.id)
  }
  // The restaurant of a new bill: the table's own, else the one this device works for, else ask.
  const open = (body, known) => {
    if (known || !outlets?.length) return create(body)
    return outlet ? create({ ...body, outlet_id: outlet }) : setAsk(body)
  }
  const openTable = (tb) => open({ table_id: tb.id }, !!tb.order || !!tb.outlet_id)
  const openTakeaway = () => open({ kind: 'takeaway' })

  const close = useCallback(() => { setOrderId(null); setParams({}, { replace: true }) }, [setParams])

  // Slips for a kitchen without a screen, printed one after the other. Kept here, not on the bill: cancelling a bill closes it.
  const [slips, setSlips] = useState([])
  const slipNo = useRef(0)
  const onSlip = useCallback((order) => {
    if (order.kitchen_slip) setSlips((all) => [...all, { key: ++slipNo.current, order }])
  }, [])

  if (orderId) {
    return (
      <>
        <OrderScreen orderId={orderId} outlets={outlets || []} onBack={close} onSlip={onSlip} />
        {slips[0] && <SlipPrinter key={slips[0].key} order={slips[0].order} onDone={() => setSlips((all) => all.slice(1))} />}
      </>
    )
  }
  return (
    <>
      <div className="page-head"><div><h1>{t('Restaurant')}</h1><p className="sub">{t('Take orders at the table or for takeaway, then bill and settle them')}</p></div></div>
      <Tabs value={tab} onChange={setTab} tabs={[['tables', 'Tables & takeaway'], ['takeaway', 'All open bills'], ['today', "Today's bills"]]}
        help={{
          tables: 'Tap a table to start or continue its bill. Tables with a bill show what it comes to and how long it has been open. Takeaway bills that are still open are listed under the tables.',
          takeaway: 'Every bill that is still open, at a table or for takeaway. Tap a bill to continue it.',
          today: 'Bills finished today: paid, added to a room bill, or cancelled. Tap the printer to reprint a bill.',
        }} />
      {slips[0] && <SlipPrinter key={slips[0].key} order={slips[0].order} onDone={() => setSlips((all) => all.slice(1))} />}
      {ask && <OutletModal outlets={outlets} onClose={() => setAsk(null)} onPick={(outlet_id) => create({ ...ask, outlet_id })} />}
      {tab === 'tables' && outlets?.length > 0 && (
        <div className="chips mb" role="group" aria-label={t('Restaurant')}>
          {[{ id: 0, name: t('All') }, ...outlets].map((x) => (
            <button key={x.id} type="button" aria-pressed={outlet === x.id} className={'chip' + (outlet === x.id ? ' active' : '')} onClick={() => show(x.id)}>{nameOf(x, lang)}</button>
          ))}
        </div>
      )}
      {tab === 'tables' && <Tables outlet={outlet} onOpen={openTable} onOpenBill={setOrderId} onNew={openTakeaway} />}
      {tab === 'takeaway' && <OpenBills onOpen={setOrderId} onNew={openTakeaway} />}
      {tab === 'today' && <TodayBills />}
    </>
  )
}

/** "Which restaurant is this bill for?" */
function OutletModal({ outlets, onPick, onClose }) {
  const { t, lang } = useT()
  const { settings } = useAuth()
  return (
    <Modal title={t('Which restaurant is this bill for?')} onClose={onClose}>
      <div className="col">
        {[...outlets, { id: null, name: settings?.business_name || t('Hotel') }].map((x) => (
          <button key={x.id || 0} type="button" className="btn lg block" onClick={() => onPick(x.id)}>{nameOf(x, lang)}</button>
        ))}
      </div>
    </Modal>
  )
}

const SlipPrinter = ({ order, onDone }) => <PrintNow onDone={onDone}><KitchenSlip slip={order.kitchen_slip} order={order} /></PrintNow>

const MAX_QTY = 999
const DEVANAGARI = '०१२३४५६७८९'
const LONG_OPEN = 90 // minutes: a bill open this long is shown in amber, so nobody is forgotten

/** Re-render every half minute, so "open 37 min" moves on by itself. */
function useTick(ms = 30000) {
  const [, setN] = useState(0)
  useEffect(() => { const id = setInterval(() => setN((n) => n + 1), ms); return () => clearInterval(id) }, [ms])
}

// Type-in quantity box: tap, type 50, press Enter / tap away. Accepts Nepali digits too.
function QtyInput({ value, onCommit, label }) {
  const [text, setText] = useState(String(value))
  useEffect(() => { setText(String(value)) }, [value])

  const clean = (s) => s.replace(/[०-९]/g, (d) => DEVANAGARI.indexOf(d)).replace(/\D/g, '').slice(0, 3)
  const commit = () => {
    const n = parseInt(text, 10)
    if (!n || n < 1) { setText(String(value)); return }   // empty / 0 → keep old (use − or the bin to remove)
    const q = Math.min(n, MAX_QTY)
    setText(String(q))
    if (q !== value) onCommit(q)
  }
  return (
    <input
      className="qty-input num" inputMode="numeric" pattern="[0-9]*" aria-label={label}
      value={text}
      onChange={(e) => setText(clean(e.target.value))}
      onFocus={(e) => e.target.select()}
      onBlur={commit}
      onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur(); if (e.key === 'Escape') { setText(String(value)); e.currentTarget.blur() } }}
    />
  )
}

// ------------------------------------------------------------------ the floor: tables and open takeaway bills
function Tables({ outlet, onOpen, onOpenBill, onNew }) {
  const { t } = useT()
  const { data: all, error, loading, reload } = useLoad(() => api.get('/tables'), [], 10000, ['pos', 'settings'])
  const open = useLoad(() => api.get('/orders?status=open'), [], 10000, ['pos'])
  useTick()
  if (loading && !all) return <Loading />
  if (!all) return <ErrorBox error={error} retry={reload} />
  // one restaurant: its tables, the tables of no restaurant in particular, and any table with one of its bills
  const data = all.filter((tb) => !outlet || !tb.outlet_id || tb.outlet_id === outlet || tb.order?.outlet_id === outlet)
  const busy = data.filter((tb) => tb.order)
  const takeaways = (open.data || []).filter((o) => !o.table_id && (!outlet || o.outlet_id === outlet))
  const openTotal = busy.reduce((a, tb) => a + tb.order.total, 0) + takeaways.reduce((a, o) => a + o.total, 0)
  return (
    <>
      <div className="pos-bar">
        <div className="pos-kpis">
          <div><span className="k">{t('Tables in use')}</span><b className="num">{num(busy.length)} <span className="muted">/ {num(data.length)}</span></b></div>
          <div><span className="k">{t('Free tables')}</span><b className="num ok-text">{num(data.length - busy.length)}</b></div>
          <div><span className="k">{t('On open bills')}</span><b className="num">{money(openTotal, { round: true })}</b></div>
        </div>
        <button className="btn primary lg" onClick={onNew}><Icon name="plus" /> {t('New takeaway')}</button>
      </div>

      {all.length === 0 && <div className="empty">{t('No tables yet. The owner adds them in Settings → Rooms & tables.')}</div>}
      <div className="table-grid">
        {data.map((tb) => <TableCard key={tb.id} tb={tb} onOpen={() => onOpen(tb)} />)}
      </div>

      {takeaways.length > 0 && (
        <>
          <div className="floor-title pos-sub"><h3>{t('Takeaway')}</h3><span className="floor-rule" /><span className="floor-counts">{num(takeaways.length)} {t('open')}</span></div>
          <div className="table-grid">
            {takeaways.map((o) => {
              const items = o.items.reduce((a, i) => a + i.qty, 0)
              const mins = minutesAgo(o.created_at)
              return (
                <button key={o.id} type="button" className={'table-card take' + (mins >= LONG_OPEN ? ' long' : '')} onClick={() => onOpenBill(o.id)}>
                  <span className="tc-top"><span className="nm">#{o.id}</span><span className="tc-seats">{t('Takeaway')}</span></span>
                  <span className="tc-amt num">{money(o.total, { round: true })}</span>
                  <span className="tc-meta">{items ? `${num(items)} ${t('items')}` : t('Nothing ordered yet')} · {duration(mins, t)}</span>
                  {o.outlet_name && <span className="tc-meta">{o.outlet_name}</span>}
                  {o.kots.some((k) => k.live && k.status === 'ready') && <Badge kind="ok">{t('Food ready')}</Badge>}
                  {o.cancel_requested && <Badge kind="warn">{t('Waiting for approval')}</Badge>}
                </button>
              )
            })}
          </div>
        </>
      )}
    </>
  )
}

function TableCard({ tb, onOpen }) {
  const { t } = useT()
  const o = tb.order
  const mins = o ? minutesAgo(o.since) : 0
  const state = !o ? 'free' : o.items > 0 ? 'busy' : 'opened'
  return (
    <button type="button" className={'table-card ' + state + (o && mins >= LONG_OPEN ? ' long' : '')} onClick={onOpen}
      aria-label={`${t('Table')} ${tb.name}: ${o ? money(o.total, { round: true }) : t('Free')}`}>
      <span className="tc-top">
        <span className="nm">{tb.name}</span>
        <span className="tc-seats" title={t('seats')}><Icon name="user" /> {num(tb.seats)}</span>
      </span>
      {!o ? (
        <span className="tc-free">{t('Free')}</span>
      ) : o.items > 0 ? (
        <>
          <span className="tc-amt num">{money(o.total, { round: true })}</span>
          <span className="tc-meta">{num(o.items)} {t('items')} · {duration(mins, t)}</span>
          {o.outlet_name && <span className="tc-meta">{o.outlet_name}</span>}
          {o.ready > 0 && <Badge kind="ok">{t('Food ready')}</Badge>}
          {o.cancel_requested && <Badge kind="warn">{t('Waiting for approval')}</Badge>}
        </>
      ) : (
        <>
          <span className="tc-amt opened">{t('Bill opened')}</span>
          <span className="tc-meta">{t('Nothing ordered yet')} · {duration(mins, t)}</span>
        </>
      )}
    </button>
  )
}

function OpenBills({ onOpen, onNew }) {
  const { t } = useT()
  const { data, error, loading, reload } = useLoad(() => api.get('/orders?status=open'), [], 10000, ['pos'])
  useTick()
  return (
    <div className="col">
      <button className="btn primary lg" onClick={onNew}><Icon name="plus" /> {t('New takeaway')}</button>
      {loading && !data && <Loading />}
      {error && !data && <ErrorBox error={error} retry={reload} />}
      {data && data.length === 0 && <div className="empty">{t('No open bills')}</div>}
      {data?.map((o) => (
        <button key={o.id} className="card row nowrap open-bill" onClick={() => onOpen(o.id)}>
          <span className={'ob-tag ' + (o.table_name ? 'table' : 'take')}>{o.table_name || t('Takeaway')}</span>
          <div style={{ minWidth: 0 }}>
            <b>{o.table_name ? `${t('Table')} ${o.table_name}` : `${t('Takeaway')} #${o.id}`}</b>
            <div className="muted small">{o.outlet_name ? `${o.outlet_name} · ` : ''}{t('Opened')} {timeStr(o.created_at)} · {duration(minutesAgo(o.created_at), t)} · {num(o.items.reduce((a, i) => a + i.qty, 0))} {t('items')}</div>
          </div>
          <span className="spacer" />
          {o.cancel_requested && <Badge kind="warn">{t('Waiting for approval')}</Badge>}
          <b className="num">{money(o.total, { round: true })}</b>
          <Icon name="chevron" />
        </button>
      ))}
    </div>
  )
}

function TodayBills() {
  const { t } = useT()
  const { settings } = useAuth()
  const { data, error, loading, reload } = useLoad(() => api.get('/orders?status=today'), [], 0, ['pos'])
  const [view, setView] = useState(null)
  const [cancelling, setCancelling] = useState(null)
  if (loading && !data) return <Loading />
  if (!data) return <ErrorBox error={error} retry={reload} />
  const rows = data.filter((o) => o.status !== 'open')
  const sum = (list) => list.reduce((a, o) => a + o.total, 0)
  const paid = rows.filter((o) => o.status === 'paid')
  const charged = rows.filter((o) => o.status === 'charged')
  const voided = rows.filter((o) => o.status === 'void')
  return (
    <>
      <div className="stats mb">
        <Stat hero k="Taken today" v={money(sum(paid) + sum(charged), { round: true })} s={`${num(paid.length + charged.length)} ${t('bills')}`} />
        <Stat k="Paid" v={money(sum(paid), { round: true })} s={`${num(paid.length)} ${t('bills')}`} />
        <Stat k="Added to room bills" v={money(sum(charged), { round: true })} s={`${num(charged.length)} ${t('bills')}`} />
        <Stat k="Cancelled" v={num(voided.length)} s={voided.length ? money(sum(voided), { round: true }) : t('none')} />
      </div>
      <div className="card flush table-wrap">
        <table className="table">
          <thead><tr><th>{t('Bill no.')}</th><th>{t('Time')}</th><th>{t('Table')}</th><th>{t('Status')}</th><th className="right">{t('Total')}</th><th /></tr></thead>
          <tbody>
            {rows.map((o) => (
              <tr key={o.id}>
                <td className="nowrap">{o.bill_no || '—'}</td><td>{timeStr(o.closed_at || o.created_at)}</td>
                <td>{o.table_name || t('Takeaway')}{o.room_number ? ` → ${t('Room')} ${o.room_number}` : ''}{o.outlet_name && <div className="tiny muted">{o.outlet_name}</div>}</td>
                <td><Badge kind={o.status === 'paid' ? 'ok' : o.status === 'charged' ? 'info' : 'bad'}>{t(o.status === 'charged' ? 'Room' : o.status === 'void' ? 'Cancelled' : o.status)}</Badge>{o.cancel_requested && <> <Badge kind="warn">{t('Waiting for approval')}</Badge></>}</td>
                <td className="right num">{money(o.total)}</td>
                <td className="right nowrap">
                  {o.status !== 'void' && !o.cancel_requested && <><button className="btn sm danger-ghost" onClick={() => setCancelling(o)}>{t('Cancel bill')}</button>{' '}</>}
                  <button className="btn sm" onClick={() => setView(o)} aria-label={t('Print')}><Icon name="print" /></button>
                </td>
              </tr>
            ))}
            {rows.length === 0 && <tr><td colSpan="6" className="empty">{t('No bills yet today')}</td></tr>}
          </tbody>
        </table>
      </div>
      {cancelling && <CancelBill bill={orderToCancel(cancelling, t)} onClose={() => setCancelling(null)} onDone={() => { setCancelling(null); reload(true) }} />}
      {view && settings && <PrintNow onDone={() => setView(null)}><OrderReceipt order={view} settings={settings} /></PrintNow>}
    </>
  )
}

// ------------------------------------------------------------------ taking an order
function OrderScreen({ orderId, outlets, onBack, onSlip }) {
  const { t, lang } = useT()
  const { user, settings, isVat } = useAuth()
  const run = useRun()
  const [order, setOrder] = useState(null)
  const [menu, setMenu] = useState([])
  const [cat, setCat] = useState('all')
  const [q, setQ] = useState('')
  const [pane, setPane] = useState('menu')
  const [modal, setModal] = useState(null) // pay | room | edit | print | kot | cancel
  const [kotId, setKotId] = useState(null)
  const [again, setAgain] = useState(false) // the ticket was printed before: this one is a copy
  const [sending, setSending] = useState(false)
  const search = useRef(null)
  const isMgr = user.role === 'owner' || user.role === 'manager'
  useTick()

  const load = useCallback(() => api.get('/orders/' + orderId).then(setOrder), [orderId])
  useEffect(() => { load().catch(() => onBack()) ; api.get('/menu').then(setMenu).catch(() => {}) }, [load, onBack])
  // another waiter adds to this table, or the menu changes: shown here at once
  useOnLive(['pos'], () => load().catch(() => {}))
  useOnLive(['menu', 'stock'], () => api.get('/menu').then(setMenu).catch(() => {})) // stock left changes as bills are completed
  // "/" jumps to the menu search (a keyboard at the counter)
  useEffect(() => {
    const onKey = (e) => {
      if (e.key !== '/' || e.ctrlKey || e.metaKey || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return
      e.preventDefault()
      setPane('menu')
      search.current?.focus()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  const act = async (fn, ok) => { const o = await run(fn, ok); if (o && o !== true) { setOrder(o); onSlip(o) } }

  const sections = useMemo(() => menu.map((c) => ({ ...c, items: c.items.filter((i) => i.active) })).filter((c) => c.items.length), [menu])
  const items = useMemo(() => {
    const s = q.trim().toLowerCase()
    return sections.flatMap((c) => c.items.map((i) => ({ ...i, cat: c.id })))
      .filter((i) => (cat === 'all' || i.cat === cat) && (!s || i.name.toLowerCase().includes(s) || (i.name_ne || '').includes(s)))
  }, [sections, cat, q])

  if (!order) return <Loading />
  const lines = order.items
  const count = lines.reduce((a, i) => a + i.qty, 0)
  const inBill = lines.reduce((m, l) => m.set(l.menu_item_id, (m.get(l.menu_item_id) || 0) + l.qty), new Map())
  const waiting = order.cancel_requested // the admin is asked to cancel it: nothing can be changed until the answer
  const open = order.status === 'open' && !waiting
  const paper = settings?.kitchen_screen === '0' // no screen in the kitchen: the printed ticket is all it gets
  const unsent = unsentOf(order)
  const kot = order.kots.find((k) => k.id === kotId)
  const title = order.table_name ? `${t('Table')} ${order.table_name}` : `${t('Takeaway')} #${order.id}`
  const grouped = cat === 'all' && !q.trim()

  // A table tapped by mistake (nothing ordered) is released again instead of staying "busy"
  const goBack = async () => {
    if (open && lines.length === 0) { try { await api.del('/orders/' + order.id) } catch { /* it just stays open */ } }
    onBack()
  }
  const add = (mi) => {
    if (!open) return
    // the stock records say none is left: usually the count needs fixing, but ask before selling it
    if (mi.portions_left === 0 && !window.confirm(t('Stock shows none of {name} left. Sell it anyway?', { name: nameOf(mi, lang) }))) return
    return act(() => api.post(`/orders/${order.id}/items`, { menu_item_id: mi.id, qty: 1 }))
  }
  const setQty = (it, n) => n < 1 ? cancel(it) : act(() => api.patch(`/orders/${order.id}/items/${it.id}`, { qty: n }))
  const setNote = (it, note) => act(() => api.patch(`/orders/${order.id}/items/${it.id}`, { note }))
  const cancel = (it) => act(() => api.del(`/orders/${order.id}/items/${it.id}`))
  const setOutlet = (outlet_id) => act(() => api.patch('/orders/' + order.id, { outlet_id }), 'Saved')
  const sendKot = async () => {
    setSending(true)
    const r = await run(() => api.post(`/orders/${order.id}/kot`), 'Sent to the kitchen')
    setSending(false)
    if (r?.order) { setOrder(r.order); setKotId(r.kot_id); setAgain(false); setModal('kot') }
  }
  const served = async (k) => { if (await run(() => api.put(`/kitchen/tickets/${k.id}/status`, { status: 'served' }), 'Served')) load().catch(() => {}) }
  const cancelled = (r) => { // cancelled now (the admin), or waiting for the admin
    setModal(null)
    onSlip({ ...order, kitchen_slip: r.kitchen_slip })
    if (r.status === 'approved') onBack()
    else load().catch(() => {})
  }
  const card = (i) => <MenuCard key={i.id} i={i} inBill={inBill.get(i.id) || 0} onAdd={add} />

  return (
    <>
      <div className="page-head order-head">
        <button className="btn" onClick={goBack}>← {t(order.table_name ? 'Tables' : 'Back')}</button>
        <div className="order-title">
          <h1>{title}</h1>
          <span className="muted small">
            {order.status === 'open' ? `${t('Opened')} ${timeStr(order.created_at)} · ${duration(minutesAgo(order.created_at), t)}` : `${t('Bill')} ${order.bill_no || ''}`}
            {!open && order.outlet_name ? ` · ${order.outlet_name}` : ''}{order.created_by_name ? ` · ${t('Created by')} ${order.created_by_name}` : ''}{order.note ? ` · ${order.note}` : ''}
          </span>
        </div>
        <span className="spacer" />
        {open && <button className="btn" onClick={() => setModal('edit')} aria-label={t('Bill options')} title={t('Bill options')}><Icon name="edit" /> <span className="hide-sm">{t('Bill options')}</span></button>}
      </div>

      <div className="order-screen" data-pane={pane}>
        <div className="menu-pane col">
          <div className="menu-tools">
            <div className="search-box">
              <Icon name="search" />
              <input ref={search} type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('Search menu')} aria-label={t('Search menu')} />
            </div>
            <div className="chips">
              <button className={'chip' + (cat === 'all' ? ' active' : '')} onClick={() => setCat('all')}>{t('All')}</button>
              {sections.map((c) => <button key={c.id} className={'chip' + (cat === c.id ? ' active' : '')} onClick={() => setCat(c.id)}>{nameOf(c, lang)}</button>)}
            </div>
          </div>
          {grouped ? sections.map((c) => (
            <section key={c.id}>
              <h3 className="menu-sec">{nameOf(c, lang)} <span>{num(c.items.length)}</span></h3>
              <div className="menu-grid">{c.items.map(card)}</div>
            </section>
          )) : (
            <div className="menu-grid">
              {items.map(card)}
              {items.length === 0 && <div className="empty">{t('Nothing found')}</div>}
            </div>
          )}
        </div>

        <aside className="cart">
          <div className="cart-head"><b>{t('Bill')}</b><span className="muted small">{num(count)} {t('items')}</span></div>
          {open && outlets.length > 0 && <div className="cart-outlet"><OutletSelect outlets={outlets} value={order.outlet_id} onChange={setOutlet} /></div>}
          <div className="cart-lines">
            {lines.length === 0 && <div className="cart-empty muted small">{t('Tap dishes on the menu to add them to this bill.')}</div>}
            {lines.map((i) => (
              <CartLine key={i.id} i={i} open={open} onQty={(n) => setQty(i, n)} onNote={(n) => setNote(i, n)} onRemove={() => cancel(i)} />
            ))}
          </div>
          <div className="totals">
            <div className="ln"><span>{t('Subtotal')}</span><span className="num">{money(order.subtotal)}</span></div>
            {order.discount > 0 && <div className="ln"><span>{t('Discount')}</span><span className="num">-{money(order.discount)}</span></div>}
            {order.service_charge > 0 && <div className="ln"><span>{t('Service charge')} {num(settings?.service_rate)}%</span><span className="num">{money(order.service_charge)}</span></div>}
            {isVat && <div className="ln"><span>{t('VAT')} {num(settings?.vat_rate)}%</span><span className="num">{money(order.vat)}</span></div>}
            <div className="ln grand"><span>{t('TOTAL')}</span><span className="num">{money(order.total)}</span></div>
          </div>
          {order.kots.length > 0 && (
            <div className="kot-strip">
              {order.kots.map((k) => (
                <div key={k.id} className="row nowrap">
                  <b>KOT {num(k.number)}</b>
                  <Badge kind={!k.live ? 'bad' : k.status === 'ready' ? 'ok' : k.status === 'served' ? '' : 'info'}>{t(!k.live ? 'Cancelled' : KOT_STATUS[k.status])}</Badge>
                  <span className="spacer" />
                  {k.live && k.status === 'ready' && <button className="btn sm" onClick={() => served(k)}>{t('Served')}</button>}
                  <button className="btn sm" onClick={() => { setKotId(k.id); setAgain(k.status === 'printed'); setModal('kot') }} aria-label={`${t('Print KOT')} ${k.number}`} title={t('Print KOT')}><Icon name="print" /></button>
                </div>
              ))}
            </div>
          )}
          {waiting && <div className="cart-actions"><WaitingCancel kind="order" id={order.id} onDone={cancelled} /></div>}
          {order.status !== 'open' && <div className="cart-actions"><button className="btn primary lg block" onClick={() => setModal('print')}><Icon name="print" /> {t('Print bill')}</button></div>}
          {open && (
            <div className="cart-actions">
              {lines.length > 0 && (
                <button className={'btn lg block' + (unsent ? ' primary' : '')} disabled={!unsent || sending} onClick={sendKot}>
                  <Icon name="kitchen" /> {unsent ? `${t(paper ? 'Print KOT for the kitchen' : 'Send to kitchen (KOT)')} · ${num(unsent)}` : t('All sent to the kitchen')}
                </button>
              )}
              <UnsentWarning order={order} />
              <button className={'btn lg block' + (unsent ? '' : ' primary')} disabled={!lines.length || unsent > 0} onClick={() => setModal('pay')}>{t('Pay')} · {money(order.total)}</button>
              <div className="grid2 keep">
                <button className="btn" disabled={!lines.length || unsent > 0} onClick={() => setModal('room')}><Icon name="rooms" /> {t('Charge to room')}</button>
                <button className="btn" disabled={!lines.length || unsent > 0} onClick={() => setModal('print')} title={t('Print provisional bill')}><Icon name="print" /> {t('Print bill')}</button>
              </div>
            </div>
          )}
        </aside>
      </div>

      {/* phones: the menu and the bill take turns; this bar switches between them */}
      <div className="order-bar">
        {pane === 'menu'
          ? <button className="btn primary lg block" onClick={() => setPane('cart')}>{t('View bill')} · {num(count)} {t('items')} · {money(order.total)}</button>
          : <button className="btn lg block" onClick={() => setPane('menu')}><Icon name="plus" /> {t('Add more dishes')}</button>}
      </div>

      {modal === 'pay' && <PayModal order={order} onClose={() => setModal(null)} onPaid={(o) => { setOrder(o); setModal('print') }} />}
      {modal === 'room' && <RoomModal order={order} onClose={() => setModal(null)} onDone={(o) => { setOrder(o); setModal('print') }} />}
      {modal === 'kot' && kot && (
        <PrintNow onDone={() => setModal(null)}><KotReceipt kot={kot} order={order} copy={again} /></PrintNow>
      )}
      {modal === 'edit' && <MoreModal order={order} isMgr={isMgr} onClose={() => setModal(null)} onSaved={(o) => { setOrder(o); setModal(null); onSlip(o) }} onVoid={() => setModal('cancel')} />}
      {modal === 'cancel' && <CancelBill bill={orderToCancel(order, t)} onClose={() => setModal(null)} onDone={cancelled} />}
      {modal === 'print' && settings && (
        <PrintNow onDone={() => { setModal(null); if (order.status !== 'open') onBack() }}>
          <OrderReceipt order={order} settings={settings} />
        </PrintNow>
      )}
    </>
  )
}

const unsentOf = (order) => order.items.reduce((a, i) => a + Math.max(0, i.qty - i.kot_qty), 0)
const KOT_STATUS = { new: 'Waiting', cooking: 'Cooking', ready: 'Food ready', served: 'Served', printed: 'Sent' }

/** Dishes without a KOT: until they are sent the bill cannot be printed, paid or put on a room (the server refuses it too). */
function UnsentWarning({ order }) {
  const { t } = useT()
  const n = unsentOf(order)
  return n > 0 && <div className="alert mb">{t('{n} on this bill not sent to the kitchen. Print the KOT first: then the bill can be printed and paid.', { n: num(n) })}</div>
}

/** One dish on the menu. Tap adds one; the corner shows how many are already on this bill. */
function MenuCard({ i, inBill, onAdd }) {
  const { t, lang } = useT()
  const out = i.portions_left === 0
  return (
    <button className={'menu-card' + (out ? ' out' : '') + (inBill ? ' in-bill' : '')} onClick={() => onAdd(i)}
      aria-label={`${nameOf(i, lang)}, ${money(i.price)}${inBill ? `, ${num(inBill)} ${t('on the bill')}` : ''}`}>
      {inBill > 0 && <span className="in-bill-qty num" aria-hidden="true">{num(inBill)}</span>}
      <span className="nm">{nameOf(i, lang)}</span>
      <span className="mc-foot">
        <span className="pr num">{money(i.price)}</span>
        {i.portions_left != null && i.portions_left <= 5 && (
          <span className={'stock-left' + (out ? ' none' : '')}>{out ? t('Out of stock') : t('{n} left', { n: num(i.portions_left) })}</span>
        )}
      </span>
    </button>
  )
}

/** One line of the bill: quantity, line total, and a note for the kitchen ("less spicy", "no onion"). */
function CartLine({ i, open, onQty, onNote, onRemove }) {
  const { t, lang } = useT()
  const [noting, setNoting] = useState(false)
  const [note, setNoteText] = useState(i.note || '')
  useEffect(() => setNoteText(i.note || ''), [i.note])
  const save = () => {
    setNoting(false)
    if (note.trim() !== (i.note || '')) onNote(note.trim())
  }
  const name = lang === 'ne' && i.name_ne ? i.name_ne : i.name
  if (!open) {
    return (
      <div className="cart-line closed">
        <div className="nm">{name}{i.note && <div className="line-note">{i.note}</div>}</div>
        <span className="num muted">×{num(i.qty)}</span>
        <b className="num line-total">{money(i.price * i.qty)}</b>
      </div>
    )
  }
  return (
    <div className="cart-line">
      <div className="nm">
        {name}
        <div className="tiny muted num">{money(i.price)} {t('each')}</div>
        {i.note && !noting && <div className="line-note">{i.note}</div>}
      </div>
      <b className="num line-total">{money(i.price * i.qty)}</b>
      <button className="btn ghost sm icon del" onClick={onRemove} aria-label={t('Remove')}><Icon name="trash" /></button>
      <div className="qty">
        <button onClick={() => onQty(i.qty - 1)} aria-label={t('One less')}>−</button>
        <QtyInput value={i.qty} onCommit={onQty} label={t('Quantity')} />
        <button onClick={() => onQty(i.qty + 1)} aria-label={t('One more')}>+</button>
      </div>
      {!noting && <button className="note-btn" onClick={() => setNoting(true)}>{i.note ? t('Change note') : `+ ${t('Note')}`}</button>}
      {noting && (
        <input className="note-input" autoFocus value={note} maxLength={120} placeholder={t('e.g. less spicy, no onion')} aria-label={t('Note for the kitchen')}
          onChange={(e) => setNoteText(e.target.value)} onBlur={save}
          onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur(); if (e.key === 'Escape') { setNoteText(i.note || ''); setNoting(false) } }} />
      )}
    </div>
  )
}

// ------------------------------------------------------------------ payment
function PayModal({ order, onClose, onPaid }) {
  const { t } = useT()
  const run = useRun()
  const total = order.total
  const [by, setBy] = useState(CASH)
  const [tender, setTender] = useState('')
  const [cust, setCust] = useState({ customer: order.customer || '', customer_pan: order.customer_pan || '' })
  const [busy, setBusy] = useState(false)

  const change = Number(tender) > total ? Math.round((Number(tender) - total) * 100) / 100 : 0
  const short = tender !== '' && Number(tender) < total

  const pay = async () => {
    setBusy(true)
    const o = await run(() => api.post(`/orders/${order.id}/pay`, { payments: [{ ...by, amount: total }], ...cust }), 'Payment received')
    setBusy(false)
    if (o && o !== true) onPaid(o)
  }
  const roundUps = [...new Set([Math.ceil(total / 100) * 100, Math.ceil(total / 500) * 500, Math.ceil(total / 1000) * 1000, 2000, 5000].filter((v) => v >= total))].slice(0, 4)

  return (
    <Modal title={`${t('Pay')} · ${money(total)}`} onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>{t('Cancel')}</button>
      <button className="btn primary lg" disabled={busy || unsentOf(order) > 0 || !payReady(by)} onClick={pay}>{t('Confirm payment')}</button>
    </>}>
      <UnsentWarning order={order} />
      <div className="form">
        <PayMethod value={by} onChange={setBy} amount={total} />
        {by.method === 'cash' && <Field label="Cash received (to calculate change)">
          <input type="number" inputMode="decimal" value={tender} onChange={(e) => setTender(e.target.value)} placeholder={String(total)} autoFocus />
          <div className="chips">{roundUps.map((v) => <button key={v} type="button" className={'chip' + (Number(tender) === v ? ' active' : '')} onClick={() => setTender(String(v))}>{num(v)}</button>)}</div>
          {change > 0 && <div className="change-due">{t('Give change')}: <span className="num">{money(change)}</span></div>}
          {short && <div className="alert">{t('That is less than the bill. The bill is {total}.', { total: money(total) })}</div>}
        </Field>}

        <details>
          <summary className="small muted" style={{ cursor: 'pointer' }}>{t('Customer name / PAN on bill (optional)')}</summary>
          <div className="grid2 mt">
            <input placeholder={t('Customer name')} value={cust.customer} onChange={(e) => setCust({ ...cust, customer: e.target.value })} />
            <input placeholder={t('Customer PAN')} value={cust.customer_pan} onChange={(e) => setCust({ ...cust, customer_pan: e.target.value })} />
          </div>
        </details>
      </div>
    </Modal>
  )
}

function RoomModal({ order, onClose, onDone }) {
  const { t } = useT()
  const run = useRun()
  const { data, loading } = useLoad(() => api.get('/stays?status=in'), [], 0, ['rooms'])
  const [sel, setSel] = useState(null)
  const [q, setQ] = useState('')
  const s = q.trim().toLowerCase()
  const list = (data || []).filter((x) => !s || String(x.room_number).toLowerCase().includes(s) || x.guest_name.toLowerCase().includes(s))
  const go = async () => {
    const o = await run(() => api.post(`/orders/${order.id}/charge-room`, { stay_id: sel }), 'Added to room bill')
    if (o && o !== true) onDone(o)
  }
  return (
    <Modal title={t('Charge to room')} onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>{t('Cancel')}</button>
      <button className="btn primary" disabled={!sel || unsentOf(order) > 0} onClick={go}>{t('Add to room bill')} · {money(order.total)}</button>
    </>}>
      <UnsentWarning order={order} />
      {loading && <Loading />}
      {data && data.length === 0 && <div className="empty">{t('No guests are checked in')}</div>}
      {data && data.length > 5 && <div className="mb"><Search value={q} onChange={setQ} placeholder="Find a room or guest" /></div>}
      <div className="col">
        {list.map((x) => (
          <button key={x.id} type="button" className={'card row nowrap pick-row' + (sel === x.id ? ' on' : '')} onClick={() => setSel(x.id)} aria-pressed={sel === x.id}>
            <span className="badge info">{x.room_number}</span><b>{x.guest_name}</b><span className="spacer" />
            {sel === x.id && <Icon name="check" />}
          </button>
        ))}
      </div>
      <p className="small muted">{t('The guest pays this with their room bill at check-out.')}</p>
    </Modal>
  )
}

function MoreModal({ order, isMgr, onClose, onSaved, onVoid }) {
  const { t } = useT()
  const run = useRun()
  const { data: tables } = useLoad(() => api.get('/tables'), [], 0, ['pos', 'settings'])
  const [f, setF] = useState({ discount: order.discount || 0, note: order.note || '', table_id: order.table_id })
  const free = tables?.filter((x) => !x.order || x.id === order.table_id) || []
  const save = async () => {
    const body = { note: f.note }
    if (isMgr) body.discount = Number(f.discount) || 0
    if (f.table_id && f.table_id !== order.table_id) body.table_id = f.table_id
    const o = await run(() => api.patch('/orders/' + order.id, body), 'Saved')
    if (o && o !== true) onSaved(o)
  }
  return (
    <Modal title={t('Bill options')} onClose={onClose} footer={<>
      <button className="btn danger" onClick={onVoid}>{t('Cancel whole bill')}</button><span className="spacer" />
      <button className="btn primary" onClick={save}>{t('Save')}</button>
    </>}>
      <div className="form">
        {isMgr ? (
          <Field label="Discount (Rs, before tax)"><input type="number" inputMode="decimal" value={f.discount} onChange={(e) => setF({ ...f, discount: e.target.value })} /></Field>
        ) : <div className="alert">{t('Only the manager can give a discount')}</div>}
        {order.table_id && (
          <Field label="Move to table">
            <select value={f.table_id || ''} onChange={(e) => setF({ ...f, table_id: Number(e.target.value) })}>
              {free.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </select>
          </Field>
        )}
        <Field label="Note"><input value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} /></Field>
      </div>
    </Modal>
  )
}
