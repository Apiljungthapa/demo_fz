import { useState } from 'react'
import { api } from '../api'
import { useAuth } from '../auth'
import { addDays, adDate, bsDate, bsMonthName, bsMonthStart, downloadCSV, money, num, qty, todayISO } from '../format'
import OutletFilter from '../components/OutletFilter'
import { PrintReport } from '../components/Receipt'
import { useT } from '../i18n'
import { Badge, ErrorBox, Icon, Loading, Stat, Tabs, payLabel, useLoad } from '../ui'

export default function Reports() {
  const { t } = useT()
  const { isVat } = useAuth()
  const [tab, setTab] = useState('sales')
  const [range, setRange] = useState({ from: todayISO(), to: todayISO() })
  const [one, setOne] = useState(null) // one restaurant, or null for the whole hotel
  const set = (from, to) => setRange({ from, to })
  const today = todayISO()

  return (
    <>
      <div className="page-head"><div><h1>{t('Reports')}</h1><p className="sub">{t('Sales, occupancy, bookings and stock for any period')}</p></div></div>
      <div className="card mb">
        <div className="chips mb">
          <button className="chip" onClick={() => set(today, today)}>{t('Today')}</button>
          <button className="chip" onClick={() => set(addDays(today, -1), addDays(today, -1))}>{t('Yesterday')}</button>
          <button className="chip" onClick={() => set(addDays(today, -6), today)}>{t('Last 7 days')}</button>
          <button className="chip" onClick={() => set(bsMonthStart(), today)}>{t('This month')} ({bsMonthName()})</button>
        </div>
        <div className="row">
          <div className="field"><label>{t('From')}</label><input type="date" value={range.from} max={range.to} onChange={(e) => e.target.value && set(e.target.value, range.to)} /></div>
          <div className="field"><label>{t('To')}</label><input type="date" value={range.to} min={range.from} onChange={(e) => e.target.value && set(range.from, e.target.value)} /></div>
          <div className="muted small" style={{ alignSelf: 'flex-end', paddingBottom: 12 }}>{bsDate(range.from)} → {bsDate(range.to)}</div>
        </div>
        <div className="mt"><OutletFilter value={one} onChange={setOne} /></div>
      </div>
      <Tabs value={tab} onChange={setTab} tabs={[['sales', 'Sales summary'], ['vat', isVat ? 'VAT / sales register' : 'Sales register'], ['stock', 'Stock report'], ['occupancy', 'Occupancy'], ['bookings', 'Bookings']]}
        help={{
          sales: 'Sales totals for the dates you choose, split into restaurant and rooms, with the best-selling items.',
          vat: isVat ? 'Every bill with its taxable amount and VAT, one line per bill. Use it when filing VAT.' : 'Every bill, one line per bill, with the service charge and total.',
          occupancy: 'How many numbered rooms were taken each night (website bookings and walk-in guests), as a share of all rooms.',
          bookings: 'Website bookings whose stay starts in the chosen dates, by state, with their value.',
          stock: 'For each item in the chosen dates: how much was bought, used and wasted, what is left, and its value.',
        }} />
      {tab === 'sales' && <Sales key={one?.key} range={range} one={one} />}
      {tab === 'vat' && <VatBook key={one?.key} range={range} one={one} />}
      {tab === 'stock' && (one ? <OutletStock key={one.key} range={range} one={one} /> : <StockReport range={range} />)}
      {one && (tab === 'occupancy' || tab === 'bookings') && <div className="alert info mb">{t('This report is about rooms, so it is always for the whole hotel.')}</div>}
      {tab === 'occupancy' && <Occupancy range={range} />}
      {tab === 'bookings' && <BookingsReport range={range} />}
    </>
  )
}

const q = (r, one) => `date_from=${r.from}&date_to=${r.to}${one ? `&outlet=${encodeURIComponent(one.key)}` : ''}`
const titled = (title, one) => (one ? `${title} · ${one.name}` : title)
const fileOf = (one) => (one ? '-' + one.name.replace(/[^\p{L}\p{M}\p{N}]+/gu, '-').replace(/^-|-$/g, '') : '') // the cafe's name in the name of the Excel file

function Sales({ range, one }) {
  const { t } = useT()
  const { isVat, settings } = useAuth()
  const { data: d, error, loading, reload } = useLoad(() => api.get('/reports/sales?' + q(range, one)), [range.from, range.to], 0, ['pos', 'rooms'])
  if (loading && !d) return <Loading />
  if (!d) return <ErrorBox error={error} retry={reload} />
  const tot = d.totals
  const exportCsv = () => downloadCSV(`sales-${d.from}-${d.to}${fileOf(one)}.csv`, [
    ['Date (AD)', 'Date (BS)', 'Bills', 'Restaurant', 'Rooms', 'Service charge', ...(isVat ? ['VAT'] : []), 'Total'],
    ...d.days.map((x) => [x.date, bsDate(x.date), x.bills, x.restaurant, x.rooms, x.service_charge, ...(isVat ? [x.vat] : []), x.total]),
    ['Total', '', tot.bills, tot.restaurant, tot.rooms, tot.service_charge, ...(isVat ? [tot.vat] : []), tot.total],
  ])
  const buildPrint = () => [
    { kv: [t('Total sales'), money(tot.total), true] },
    { kv: [t('Bills'), num(tot.bills)] },
    ...(one ? [] : [{ kv: [t('Restaurant'), money(tot.restaurant)] }, { kv: [t('Rooms'), money(tot.rooms)] }]),
    { kv: [t('Service charge'), money(tot.service_charge)] },
    ...(isVat ? [{ kv: [t('VAT'), money(tot.vat)] }] : []),
    { hr: true },
    { it: [t('Date'), t('Bills'), t('Total'), true] },
    ...d.days.map((x) => ({ it: [bsDate(x.date), num(x.bills), num(x.total, 2)] })),
    { hr: true },
    { h: t('Money received by method') },
    ...(one && d.on_room.count ? [{ kv: [`${t('Put on room bills')} (${num(d.on_room.count)}×)`, money(d.on_room.amount)] }] : []),
    ...d.by_method.map((m) => ({ kv: [`${payLabel(m)} (${num(m.count)}×)`, money(m.amount)] })),
    ...(d.by_method.length ? [] : [{ text: t('No payments') }]),
    ...(byOutlet.length ? [{ hr: true }, { h: t('Sales by restaurant') }, ...byOutlet.map((o) => ({ kv: [`${o.name || settings?.business_name} (${num(o.bills)}×)`, money(o.amount)] }))] : []),
    { hr: true },
    { h: t('Restaurant sales by category') },
    ...d.by_category.map((c) => ({ kv: [c.category, money(c.amount)] })),
    ...(d.by_category.length ? [] : [{ text: t('No sales') }]),
    { hr: true },
    { h: t('Most sold items') },
    ...d.top_items.map((i) => ({ it: [i.name, `${num(i.qty)} ×`, money(i.amount)] })),
    ...(d.top_items.length ? [] : [{ text: t('No sales') }]),
  ]
  const byOutlet = !one && d.by_outlet?.some((o) => o.name) ? d.by_outlet : [] // only for a hotel with more than one restaurant
  const maxCat = Math.max(...d.by_category.map((c) => c.amount), 1)
  return (
    <div className="col" style={{ gap: 14 }}>
      <div className="stats">
        <Stat hero k="Total sales" v={money(tot.total, { round: true })} s={`${num(tot.bills)} ${t(tot.bills === 1 ? 'bill' : 'bills')}`} />
        {one
          ? <Stat k="Put on room bills" v={money(d.on_room.amount, { round: true })} s={`${num(d.on_room.count)} ${t(d.on_room.count === 1 ? 'bill' : 'bills')} · ${t('paid at check-out')}`} />
          : <><Stat k="Restaurant" v={money(tot.restaurant, { round: true })} />
            <Stat k="Rooms" v={money(tot.rooms, { round: true })} /></>}
        {isVat
          ? <Stat k="VAT collected" v={money(tot.vat, { round: true })} s={`${t('Service charge')}: ${money(tot.service_charge, { round: true })}`} />
          : <Stat k="Service charge collected" v={money(tot.service_charge, { round: true })} />}
      </div>
      <div className="row"><span className="spacer" /><button className="btn" onClick={exportCsv}><Icon name="download" /> {t('Download Excel (CSV)')}</button>
        <PrintReport title={titled(t('Sales summary'), one)} range={range} settings={settings} build={buildPrint} /></div>

      <div className="card flush table-wrap">
        <table className="table">
          <thead><tr><th>{t('Date')}</th><th className="right">{t('Bills')}</th>{!one && <><th className="right">{t('Restaurant')}</th><th className="right">{t('Rooms')}</th></>}{isVat && <th className="right hide-sm">{t('VAT')}</th>}<th className="right">{t('Total')}</th></tr></thead>
          <tbody>{d.days.map((x) => (
            <tr key={x.date}><td className="nowrap">{bsDate(x.date)} <span className="tiny muted">{adDate(x.date)}</span></td><td className="right num">{num(x.bills)}</td>
              {!one && <><td className="right num">{num(x.restaurant, 2)}</td><td className="right num">{num(x.rooms, 2)}</td></>}{isVat && <td className="right num hide-sm">{num(x.vat, 2)}</td>}<td className="right num bold">{num(x.total, 2)}</td></tr>))}</tbody>
          <tfoot><tr><td>{t('Total')}</td><td className="right num">{num(tot.bills)}</td>{!one && <><td className="right num">{num(tot.restaurant, 2)}</td><td className="right num">{num(tot.rooms, 2)}</td></>}{isVat && <td className="right num hide-sm">{num(tot.vat, 2)}</td>}<td className="right num">{num(tot.total, 2)}</td></tr></tfoot>
        </table>
      </div>

      <div className="grid2" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 340px), 1fr))' }}>
        <section className="card">
          <h2 className="mb">{t('Money received by method')}</h2>
          {d.by_method.length === 0 && <div className="empty">{t('No payments')}</div>}
          {one && d.on_room.count > 0 && <div className="tiny muted mb">{t('Bills put on a room are not in here: the guest pays them at check-out.')}</div>}
          {d.by_method.map((m) => <div className="list-row" key={m.method + (m.reference || '')}><b>{payLabel(m)}</b><span className="muted small">{num(m.count)}×</span><span className="spacer" /><span className="num">{money(m.amount)}</span></div>)}
        </section>
        {byOutlet.length > 0 && <section className="card">
          <h2 className="mb">{t('Sales by restaurant')}</h2>
          {byOutlet.map((o) => <div className="list-row" key={o.name}><b>{o.name || settings?.business_name}</b><span className="muted small">{num(o.bills)}×</span><span className="spacer" /><span className="num">{money(o.amount)}</span></div>)}
        </section>}
        <section className="card">
          <h2 className="mb">{t('Restaurant sales by category')}</h2>
          {d.by_category.length === 0 && <div className="empty">{t('No sales')}</div>}
          {d.by_category.map((c) => (
            <div className="hbar" key={c.category}><span>{c.category}</span><div className="track"><div className="fill" style={{ width: (c.amount / maxCat) * 100 + '%' }} /></div><span className="num small">{money(c.amount, { round: true })}</span></div>
          ))}
          <div className="tiny muted mt">{t(isVat ? 'Item sales before discount, service charge and VAT.' : 'Item sales before discount and service charge.')}</div>
        </section>
      </div>

      <section className="card flush table-wrap">
        <div style={{ padding: '14px 16px 0' }}><h2>{t('Most sold items')}</h2></div>
        <table className="table">
          <thead><tr><th>{t('Item')}</th><th className="right">{t('Qty')}</th><th className="right">{t('Amount')}</th></tr></thead>
          <tbody>{d.top_items.map((i) => <tr key={i.name}><td>{i.name}</td><td className="right num">{num(i.qty)}</td><td className="right num">{money(i.amount, { round: true })}</td></tr>)}
            {d.top_items.length === 0 && <tr><td colSpan="3" className="empty">{t('No sales')}</td></tr>}</tbody>
        </table>
      </section>
    </div>
  )
}

function VatBook({ range, one }) {
  const { t } = useT()
  const { isVat, settings } = useAuth()
  const { data, error, loading, reload } = useLoad(() => api.get('/reports/sales-book?' + q(range, one)), [range.from, range.to], 0, ['pos', 'rooms'])
  if (loading && !data) return <Loading />
  if (!data) return <ErrorBox error={error} retry={reload} />
  const sum = (k) => data.reduce((a, r) => a + r[k], 0)
  const gone = data.filter((r) => r.cancelled).length // listed with their number, counted for nothing
  const exportCsv = () => downloadCSV(`sales-register-${range.from}-${range.to}${fileOf(one)}.csv`, [
    ['Bill no', 'Date (AD)', 'Date (BS)', 'Type', 'Restaurant', 'Customer', 'Customer PAN', 'Item', 'Qty', 'Rate', 'Item amount', 'Sales', 'Discount', 'Service charge', ...(isVat ? ['Taxable amount', 'VAT'] : []), 'Total', 'Status', 'Cancelled amount'],
    ...data.flatMap((r) => {
      const items = r.items?.length ? r.items : [null]
      return items.map((it, n) => [r.bill_no, r.date.slice(0, 10), bsDate(r.date), r.type, r.outlet || '', r.customer, r.pan,
        it ? it.name : '', it ? it.qty : '', it ? it.price : '', it ? it.amount : '',
        ...(n === 0 ? [r.sales, r.discount, r.service_charge, ...(isVat ? [r.taxable, r.vat] : []), r.total] : ['', '', '', ...(isVat ? ['', ''] : []), '']),
        n === 0 && r.cancelled ? 'Cancelled' : '', n === 0 && r.cancelled ? r.cancelled_total : '',
      ])
    }),
    ['Total', '', '', '', '', '', '', '', '', '', '', sum('sales'), sum('discount'), sum('service_charge'), ...(isVat ? [sum('taxable'), sum('vat')] : []), sum('total')],
  ])
  const buildPrint = () => [
    ...data.flatMap((r) => [
      { it: [r.bill_no, `${r.cancelled ? `${t('CANCELLED')} · ` : ''}${bsDate(r.date)} · ${t(r.type)}${r.charged_to_room ? ' (' + t('Room') + ')' : ''}${r.customer ? ' · ' + r.customer : ''}`, num(r.total, 2), true] },
      ...(r.items || []).map((i) => ({ kv: [`  ${qty(i.qty)} × ${i.name}`, num(i.amount, 2)] })),
      ...(isVat ? [{ kv: [`  ${t('Taxable')} ${num(r.taxable, 2)}`, `${t('VAT')} ${num(r.vat, 2)}`] }] : []),
    ]),
    ...(data.length ? [] : [{ text: t('No bills in this period') }]),
    { hr: true },
    { kv: [t('Sales'), num(sum('sales'), 2)] },
    { kv: [t('Service charge'), num(sum('service_charge'), 2)] },
    ...(isVat ? [{ kv: [t('Taxable'), num(sum('taxable'), 2)] }, { kv: [t('VAT'), num(sum('vat'), 2)] }] : []),
    ...(gone ? [{ kv: [t('Cancelled bills'), num(gone)] }] : []),
    { kv: [`${t('Total')} (${num(data.length - gone)} ${t(data.length - gone === 1 ? 'bill' : 'bills')})`, money(sum('total')), true] },
  ]
  return (
    <div className="col">
      {one && <div className="alert mb">{t('Only the bills of {name}. For filing tax, use the whole hotel: all restaurants share one PAN.', { name: one.name })}</div>}
      {isVat && !one && <div className="alert">{t('Room bills show room charges only. Restaurant bills charged to a room are listed on their own, so nothing is counted twice.')}</div>}
      <div className="row"><span className="spacer" /><button className="btn" onClick={exportCsv}><Icon name="download" /> {t('Download Excel (CSV)')}</button>
        <PrintReport title={titled(t(isVat ? 'VAT / sales register' : 'Sales register'), one)} range={range} settings={settings} build={buildPrint} /></div>
      <div className="card flush table-wrap">
        <table className="table">
          <thead><tr><th>{t('Bill no.')}</th><th>{t('Date')}</th><th>{t('Type')}</th><th>{t('Customer')}</th><th>{t('Items')}</th><th className="right">{t('Sales')}</th><th className="right">{t('Service charge')}</th>{isVat && <><th className="right">{t('Taxable')}</th><th className="right">{t('VAT')}</th></>}<th className="right">{t('Total')}</th></tr></thead>
          <tbody>
            {data.map((r) => (
              <tr key={r.bill_no}><td className="nowrap">{r.bill_no}</td><td className="nowrap">{bsDate(r.date)}</td><td>{t(r.type)}{r.charged_to_room && <> <Badge kind="info">{t('Room')}</Badge></>}{r.cancelled && <> <Badge kind="bad">{t('Cancelled')}</Badge><div className="tiny muted">{money(r.cancelled_total)}</div></>}{r.outlet && <div className="tiny muted">{r.outlet}</div>}</td>
                <td>{r.customer}{r.pan && <div className="tiny muted">PAN {r.pan}</div>}</td>
                <td>{(r.items || []).map((i, n) => <div key={n} className="small">{qty(i.qty)} × {i.name} <span className="tiny muted">{num(i.amount, 2)}</span></div>)}</td>
                <td className="right num">{num(r.sales, 2)}</td><td className="right num">{num(r.service_charge, 2)}</td>{isVat && <><td className="right num">{num(r.taxable, 2)}</td><td className="right num">{num(r.vat, 2)}</td></>}<td className="right num bold">{num(r.total, 2)}</td></tr>
            ))}
            {data.length === 0 && <tr><td colSpan={isVat ? 10 : 8} className="empty">{t('No bills in this period')}</td></tr>}
          </tbody>
          <tfoot><tr><td colSpan="5">{t('Total')}</td>{['sales', 'service_charge', ...(isVat ? ['taxable', 'vat'] : []), 'total'].map((k) => <td key={k} className="right num">{num(sum(k), 2)}</td>)}</tr></tfoot>
        </table>
      </div>
    </div>
  )
}

/** What one restaurant's bills used. The store itself is shared, so what was bought, wasted or is left has no restaurant. */
function OutletStock({ range, one }) {
  const { t } = useT()
  const { settings } = useAuth()
  const { data, error, loading, reload } = useLoad(() => api.get('/reports/stock?' + q(range, one)), [range.from, range.to], 0, ['stock', 'pos'])
  if (loading && !data) return <Loading />
  if (!data) return <ErrorBox error={error} retry={reload} />
  const total = data.items.reduce((a, i) => a + i.cost, 0)
  const exportCsv = () => downloadCSV(`stock-used-${range.from}-${range.to}${fileOf(one)}.csv`, [
    ['Item', 'Category', 'Unit', 'Used', 'Cost'], ...data.items.map((i) => [i.name, i.category, i.unit, i.used, i.cost]), ['Total', '', '', '', total],
  ])
  const buildPrint = () => [
    { kv: [t('Cost of stock used'), money(total), true] },
    { hr: true },
    { it: [t('Item'), t('Used'), t('Cost'), true] },
    ...data.items.map((i) => ({ it: [`${i.name} (${i.unit})`, qty(i.used), num(i.cost, 2)] })),
  ]
  return (
    <div className="col" style={{ gap: 14 }}>
      <div className="stats"><Stat hero k="Cost of stock used" v={money(total, { round: true })} s={one.name} /></div>
      <div className="alert info">{t('What the dishes sold here used, from the ingredients set for each dish. The store is shared: choose Whole hotel for what was bought, wasted and is left.')}</div>
      <div className="row"><span className="spacer" /><button className="btn" onClick={exportCsv}><Icon name="download" /> {t('Download Excel (CSV)')}</button>
        <PrintReport title={titled(t('Stock report'), one)} range={range} settings={settings} build={buildPrint} /></div>
      <div className="card flush table-wrap">
        <table className="table">
          <thead><tr><th>{t('Item')}</th><th className="right">{t('Used')}</th><th className="right">{t('Cost')}</th></tr></thead>
          <tbody>
            {data.items.map((i) => <tr key={i.id}><td>{i.name} <span className="tiny muted">{i.unit}</span></td><td className="right num bold">{qty(i.used)}</td><td className="right num">{money(i.cost)}</td></tr>)}
            {data.items.length === 0 && <tr><td colSpan="3" className="empty">{t('No stock used in this period')}</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function StockReport({ range }) {
  const { t } = useT()
  const { settings } = useAuth()
  const { data, error, loading, reload } = useLoad(() => api.get('/reports/stock?' + q(range)), [range.from, range.to], 0, ['stock'])
  if (loading && !data) return <Loading />
  if (!data) return <ErrorBox error={error} retry={reload} />
  const exportCsv = () => downloadCSV(`stock-${range.from}-${range.to}.csv`, [
    ['Item', 'Category', 'Unit', 'In stock', 'Cost', 'Value', 'Bought', 'Used', 'Wasted', 'Adjusted'],
    ...data.items.map((i) => [i.name, i.category, i.unit, i.stock, i.cost, i.value, i.purchased, i.used, i.wasted, i.adjusted]),
  ])
  const buildPrint = () => [
    { kv: [t('Stock value now'), money(data.total_value), true] },
    { kv: [`${t('Waste in period')} (${t('at cost')})`, money(data.waste_value)] },
    { hr: true },
    { it: [t('Item'), t('In stock'), '', true] },
    ...data.items.flatMap((i) => [
      { it: [`${i.name} (${i.unit})`, '', qty(i.stock), true] },
      { kv: [`   ${t('Bought')} ${qty(i.purchased)} · ${t('Used')} ${qty(i.used)} · ${t('Wasted')} ${qty(i.wasted)}`, money(i.value, { round: true })] },
    ]),
  ]
  return (
    <div className="col" style={{ gap: 14 }}>
      <div className="stats">
        <Stat hero k="Stock value now" v={money(data.total_value, { round: true })} />
        <Stat k="Waste in period" v={money(data.waste_value, { round: true })} s={t('at cost')} />
      </div>
      <div className="row"><span className="spacer" /><button className="btn" onClick={exportCsv}><Icon name="download" /> {t('Download Excel (CSV)')}</button>
        <PrintReport title={t('Stock report')} range={range} settings={settings} build={buildPrint} /></div>
      <div className="card flush table-wrap">
        <table className="table">
          <thead><tr><th>{t('Item')}</th><th className="right">{t('Bought')}</th><th className="right">{t('Used')}</th><th className="right">{t('Wasted')}</th><th className="right">{t('In stock')}</th><th className="right hide-sm">{t('Value')}</th></tr></thead>
          <tbody>{data.items.map((i) => (
            <tr key={i.id}><td>{i.name} <span className="tiny muted">{i.unit}</span></td><td className="right num">{qty(i.purchased)}</td><td className="right num">{qty(i.used)}</td>
              <td className="right num" style={i.wasted > 0 ? { color: 'var(--red)' } : undefined}>{qty(i.wasted)}</td><td className="right num bold">{qty(i.stock)}</td><td className="right num hide-sm">{money(i.value, { round: true })}</td></tr>))}</tbody>
        </table>
      </div>
    </div>
  )
}


function Occupancy({ range }) {
  const { t } = useT()
  const { settings } = useAuth()
  const { data, error, loading, reload } = useLoad(() => api.get('/reports/occupancy?' + q(range)), [range.from, range.to], 0, ['rooms', 'bookings'])
  if (loading && !data) return <Loading />
  if (!data) return <ErrorBox error={error} retry={reload} />
  const exportCsv = () => downloadCSV(`occupancy-${range.from}-${range.to}.csv`, [
    ['Date', 'Rooms', 'Occupied', 'Occupancy %'], ...data.days.map((d) => [d.date, d.rooms, d.occupied, d.occupancy_pct]),
  ])
  const buildPrint = () => [
    { kv: [t('Average occupancy'), `${num(data.average_pct)}%`, true] },
    { hr: true },
    { it: [t('Date'), t('Occupied'), t('Occupancy'), true] },
    ...data.days.map((d) => ({ it: [bsDate(d.date), `${num(d.occupied)}/${num(d.rooms)}`, `${num(d.occupancy_pct)}%`] })),
  ]
  return (
    <div className="col" style={{ gap: 14 }}>
      <div className="stats"><Stat hero k="Average occupancy" v={`${num(data.average_pct)}%`} s={`${bsDate(data.from)} → ${bsDate(data.to)}`} /></div>
      <div className="row"><span className="spacer" /><button className="btn" onClick={exportCsv}><Icon name="download" /> {t('Download Excel (CSV)')}</button>
        <PrintReport title={t('Occupancy')} range={range} settings={settings} build={buildPrint} /></div>
      <div className="card flush table-wrap">
        <table className="table">
          <thead><tr><th>{t('Date')}</th><th className="right">{t('Rooms')}</th><th className="right">{t('Occupied')}</th><th className="right">{t('Occupancy')}</th></tr></thead>
          <tbody>{data.days.map((d) => <tr key={d.date}><td>{bsDate(d.date)} <span className="tiny muted">{d.date}</span></td><td className="right num">{num(d.rooms)}</td><td className="right num">{num(d.occupied)}</td><td className="right num bold">{num(d.occupancy_pct)}%</td></tr>)}</tbody>
        </table>
      </div>
    </div>
  )
}

function BookingsReport({ range }) {
  const { t } = useT()
  const { settings } = useAuth()
  const { data, error, loading, reload } = useLoad(() => api.get('/reports/bookings?' + q(range)), [range.from, range.to], 0, ['bookings'])
  if (loading && !data) return <Loading />
  if (!data) return <ErrorBox error={error} retry={reload} />
  const rows = Object.entries(data.by_status)
  const buildPrint = () => [
    { kv: [t('Booked value'), money(data.booked_value), true] },
    { hr: true },
    { it: [t('Status'), t('Bookings'), t('Value'), true] },
    ...rows.map(([k, v]) => ({ it: [t(k.replace('_', ' ')), num(v.count), money(v.amount)] })),
  ]
  return (
    <div className="col" style={{ gap: 14 }}>
      <div className="stats"><Stat hero k="Booked value (confirmed, checked in, checked out)" v={money(data.booked_value, { round: true })} /></div>
      <div className="row"><span className="spacer" /><PrintReport title={t('Bookings')} range={range} settings={settings} build={buildPrint} /></div>
      <div className="card flush table-wrap">
        <table className="table">
          <thead><tr><th>{t('Status')}</th><th className="right">{t('Bookings')}</th><th className="right">{t('Value')}</th></tr></thead>
          <tbody>{rows.map(([k, v]) => <tr key={k}><td className="cap">{t(k.replace('_', ' '))}</td><td className="right num">{num(v.count)}</td><td className="right num">{money(v.amount, { round: true })}</td></tr>)}</tbody>
        </table>
      </div>
    </div>
  )
}
