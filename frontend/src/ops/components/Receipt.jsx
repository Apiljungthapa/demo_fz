// Printable bills for the 80mm receipt printer. Put one inside <PrintNow> to print it.
import { Fragment, useEffect, useRef, useState } from 'react'
import { adDate, bsDate, money, num, qty, timeStr } from '../format'
import { useT } from '../i18n'
import { printBill } from '../printBill'
import { Icon, methodLabel, payLabel, useToast } from '../ui'

/** Shows nothing: prints its children once, as soon as it appears, then calls onDone. */
export function PrintNow({ onDone, children }) {
  const { t } = useT()
  const toast = useToast()
  const paper = useRef(null)
  const started = useRef(false)
  useEffect(() => {
    if (started.current) return
    started.current = true
    try {
      toast(t(printBill(paper.current.innerHTML) ? 'Printing' : 'Already printing this bill'))
    } catch {
      toast(t('Could not print. Try again.'), true)
    }
    onDone()
  }, [])
  return <div hidden ref={paper}>{children}</div>
}

// A report laid out like a bill, so it prints the same way.
// blocks: { h: 'Heading' } | { hr: true } | { text } | { kv: [label, value, bold?] } | { it: [name, detail, amount, bold?] }
export function ReportReceipt({ title, range, settings: s, blocks }) {
  const { t } = useT()
  const period = range.from === range.to ? bsDate(range.from) : `${bsDate(range.from)} - ${bsDate(range.to)}`
  const now = new Date()
  return (
    <>
      <h3>{s.business_name}</h3>
      <div className="c">{s.address}{s.phone ? ' · ' + s.phone : ''}</div>
      <hr />
      <div className="c b">{title}</div>
      <div className="c">{period}</div>
      <div className="c">{t('Printed')}: {bsDate(now)} {timeStr(now)}</div>
      <hr />
      {blocks.map((b, i) => {
        if (b.hr) return <hr key={i} />
        if (b.h) return <div key={i} className="c b" style={{ marginTop: 4 }}>{b.h}</div>
        if (b.kv) return <div key={i} className={'ln' + (b.kv[2] ? ' b' : '')}><span>{b.kv[0]}</span><span>{b.kv[1]}</span></div>
        if (b.it) return <div key={i} className={'it' + (b.it[3] ? ' b' : '')}><span>{b.it[0]}</span><span>{b.it[1]}</span><span>{b.it[2]}</span></div>
        return <div key={i}>{b.text}</div>
      })}
    </>
  )
}

// "Print" button for a report: prints like the bills. `build` returns the blocks when clicked.
export function PrintReport({ title, range, settings, build }) {
  const { t } = useT()
  const [printing, setPrinting] = useState(false)
  return (
    <>
      <button className="btn" disabled={!settings || printing} onClick={() => setPrinting(true)}><Icon name="print" /> {t('Print')}</button>
      {printing && settings && (
        <PrintNow onDone={() => setPrinting(false)}>
          <ReportReceipt title={title} range={range} settings={settings} blocks={build()} />
        </PrintNow>
      )}
    </>
  )
}

/** `outlet`: the cafe the bill is from. The seller stays the hotel: its name, address and PAN are always on the bill. */
function Header({ s, title, billNo, at, outlet = '' }) {
  const { t } = useT()
  return (
    <>
      <h3>{outlet || s.business_name}</h3>
      {outlet && <div className="c b">{t('A unit of {hotel}', { hotel: s.business_name })}</div>}
      <div className="c">{s.address}{s.phone ? ' · ' + s.phone : ''}</div>
      {s.pan && <div className="c b">{t(s.tax_mode === 'vat' ? 'VAT / PAN No.' : 'PAN')}: {s.pan}</div>}
      <hr />
      <div className="c b">{title}</div>
      <div className="ln"><span>{t('Bill no.')}: {billNo || '—'}</span></div>
      {at && <><div>{t('Date')}: {bsDate(at)} ({adDate(at)})</div><div>{t('Time')}: {timeStr(at)}</div></>}
    </>
  )
}

function Totals({ rows }) {
  return rows.filter(Boolean).map(([k, v, bold], i) => (
    <div key={i} className={'ln' + (bold ? ' b total' : '')}><span>{k}</span><span>{v}</span></div>
  ))
}

function CreatedBy({ name }) {
  const { t } = useT()
  return name ? <div>{t('Created by')}: {name}</div> : null
}

/** So a reprinted cancelled bill can never pass for a valid one. */
function CancelledMark() {
  const { t } = useT()
  return <div className="c b">*** {t('CANCELLED - NOT VALID')} ***</div>
}

export function OrderReceipt({ order, settings: s }) {
  const { t } = useT()
  const vat = Number(s.vat_rate), sc = Number(s.service_rate)
  const paid = order.status === 'paid'
  const cancelled = order.status === 'void'
  const showVat = s.tax_mode === 'vat' || order.vat > 0 // old VAT bills still reprint with VAT
  return (
    <>
      <Header s={s} outlet={order.outlet_name} billNo={order.bill_no} at={order.closed_at || order.created_at}
        title={order.status === 'void' ? t('CANCELLED BILL') : order.status === 'open' ? t(s.tax_mode === 'vat' ? 'PROVISIONAL BILL (not a tax invoice)' : 'PROVISIONAL BILL') : t(order.vat > 0 ? 'TAX INVOICE' : 'INVOICE')} />
      <div className="ln"><span>{order.table_name ? `${t('Table')}: ${order.table_name}` : t('Takeaway')}</span>
        {order.room_number && <span>{t('Room')} {order.room_number}</span>}</div>
      {order.customer && <div>{t('Customer')}: {order.customer}</div>}
      {order.customer_pan && <div>{t('Customer PAN')}: {order.customer_pan}</div>}
      <hr />
      <div className="it b"><span>{t('Item')}</span><span>{t('Qty')}</span><span>{t('Amount')}</span></div>
      {order.items.map((i) => (
        <Fragment key={i.id}>
          <div className="it"><span>{i.name}</span><span>{qty(i.qty)} × {num(i.price)}</span><span>{num(i.price * i.qty, 2)}</span></div>
          {/* the kitchen's note ("less spicy") on the provisional bill only; the final bill stays clean */}
          {order.status === 'open' && i.note && <div className="note">   * {i.note}</div>}
        </Fragment>
      ))}
      <hr />
      <Totals rows={[
        [t('Subtotal'), num(order.subtotal, 2)],
        order.discount > 0 && [t('Discount'), '-' + num(order.discount, 2)],
        order.service_charge > 0 && [`${t('Service charge')} ${num(sc)}%`, num(order.service_charge, 2)],
        showVat && [`${t('VAT')} ${num(vat)}%`, num(order.vat, 2)],
        [t('TOTAL'), money(order.total), true],
      ]} />
      <hr />
      {(paid || cancelled) && order.payments.map((p) => (
        <div className="ln" key={p.id}><span>{p.kind === 'refund' ? `${t('Given back')} – ` : ''}{methodLabel(p.method)}{p.reference ? ` (${p.reference})` : ''}</span><span>{num(p.amount, 2)}</span></div>
      ))}
      {cancelled && <CancelledMark />}
      {order.status === 'charged' && <div className="c b">{t('Charged to Room')} {order.room_number} — {order.guest_name}</div>}
      <CreatedBy name={order.created_by_name} />
      <hr />
      <div className="c">{s.bill_footer}</div>
    </>
  )
}

export function StayInvoice({ stay, settings: s }) {
  const { t } = useT()
  const b = stay.bill
  const cancelled = stay.status === 'cancelled'
  const showVat = s.tax_mode === 'vat' || b.vat > 0
  const vat = Number(s.vat_rate), sc = Number(s.service_rate)
  return (
    <>
      <Header s={s} billNo={stay.bill_no} at={stay.checkout_at || new Date()}
        title={cancelled ? t('CANCELLED BILL') : stay.status === 'out' ? t(b.vat > 0 ? 'TAX INVOICE – ROOM' : 'INVOICE – ROOM') : t(s.tax_mode === 'vat' ? 'PROVISIONAL BILL (not a tax invoice)' : 'PROVISIONAL BILL')} />
      <hr />
      <div>{t('Guest')}: <b>{stay.guest_name}</b></div>
      {stay.customer_pan && <div>{t('Customer PAN')}: {stay.customer_pan}</div>}
      <div>{t('Room')}: {stay.room_number} ({stay.room_type})</div>
      <div>{t('Check-in')}: {bsDate(stay.checkin_at)} ({adDate(stay.checkin_at)})</div>
      <div>{t('Check-out')}: {stay.checkout_at ? `${bsDate(stay.checkout_at)} (${adDate(stay.checkout_at)})` : '—'}</div>
      <hr />
      <div className="ln"><span>{t('Room charge')}</span><span>{num(b.room_charge, 2)}</span></div>
      <div>&nbsp;&nbsp;{num(b.nights)} {t('night(s)')} × {num(stay.rate)}</div>
      {stay.folio.map((f) => <div className="ln" key={f.id}><span>{f.description} {f.qty !== 1 ? `× ${qty(f.qty)}` : ''}</span><span>{num(f.qty * f.price, 2)}</span></div>)}
      <hr />
      <Totals rows={[
        b.discount > 0 && [t('Discount'), '-' + num(b.discount, 2)],
        [t('Room subtotal'), num(b.subtotal, 2)],
        b.service_charge > 0 && [`${t('Service charge')} ${num(sc)}%`, num(b.service_charge, 2)],
        showVat && [`${t('VAT')} ${num(vat)}%`, num(b.vat, 2)],
        [t('Room total'), num(b.room_total, 2), true],
      ]} />
      {b.restaurant_orders.length > 0 && <>
        <hr />
        <div className="b">{t('Restaurant bills')}</div>
        {b.restaurant_orders.map((o) => <div className="ln" key={o.id}><span>{o.bill_no}{o.outlet_name ? ` · ${o.outlet_name}` : ''}</span><span>{num(o.total, 2)}</span></div>)}
        <div className="ln b"><span>{t('Restaurant total')}</span><span>{num(b.restaurant_total, 2)}</span></div>
      </>}
      <hr />
      <Totals rows={[
        [t('GRAND TOTAL'), money(b.grand_total), true],
        ...b.payments.map((p) => [`${t(p.kind === 'advance' ? 'Advance' : p.kind === 'refund' ? 'Given back' : 'Paid')} – ${payLabel(p)}`, p.amount < 0 ? num(-p.amount, 2) : '-' + num(p.amount, 2)]),
        !cancelled && [t('Balance due'), money(b.due), true],
      ]} />
      {cancelled && <CancelledMark />}
      <CreatedBy name={stay.created_by_name} />
      <hr />
      <div className="c">{s.bill_footer}</div>
    </>
  )
}
