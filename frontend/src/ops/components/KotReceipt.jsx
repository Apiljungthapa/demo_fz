import { Fragment } from 'react'
import { bsDate, num, timeStr } from '../format'
import { useT } from '../i18n'

const big = { fontSize: '1.35em', fontWeight: 700 }
const whereOf = (order, t) => (order.table_name ? `${t('Table')} ${order.table_name}` : `${t('Takeaway')} #${order.id}`)

/** The kitchen order ticket: big dish names and notes, no prices. Plain blocks, so it prints on the receipt printer too.
 * `copy`: printed again for a kitchen that works from paper, so it must not be cooked a second time. */
export default function KotReceipt({ kot, order, copy = false }) {
  const { t } = useT()
  const where = whereOf(order, t)
  return (
    <>
      <h3>KOT {num(kot.number)}</h3>
      {order.outlet_name && <div className="c b">{order.outlet_name}</div>}
      {copy && <div className="c b">*** {t('COPY - do not cook again')} ***</div>}
      <div className="c b" style={big}>{where}</div>
      <div className="c">{bsDate(kot.created_at)} {timeStr(kot.created_at)}</div>
      {order.customer && <div className="c">{order.customer}</div>}
      <hr />
      {kot.lines.map((l) => (
        <Fragment key={l.id}>
          {l.qty > 0 && <div style={big}>{num(l.qty)} × {l.name}</div>}
          {l.qty > 0 && l.note && <div className="b">* {l.note}</div>}
          {l.cancelled_qty > 0 && <div className="b">{t('CANCELLED')} {num(l.cancelled_qty)} × {l.name}</div>}
        </Fragment>
      ))}
      <hr />
    </>
  )
}

/** For a kitchen without a screen: what changed on the bill after its ticket was printed. `slip` is the server's kitchen_slip. */
export function KitchenSlip({ slip, order }) {
  const { t } = useT()
  const now = new Date()
  return (
    <>
      <h3>{t('KOT CHANGE')}</h3>
      {order.outlet_name && <div className="c b">{order.outlet_name}</div>}
      <div className="c b" style={big}>{whereOf(order, t)}</div>
      <div className="c">{bsDate(now)} {timeStr(now)}</div>
      <hr />
      {slip.moved_from && <div style={big}>{t('Table')} {slip.moved_from} → {order.table_name}</div>}
      {slip.lines.map((l, i) => (
        <Fragment key={i}>
          <div style={big}>{l.kind === 'cancel' && `${t('CANCELLED')} `}{num(l.qty)} × {l.name}</div>
          {l.kind === 'cancel'
            ? <div className="b">KOT {num(l.kot)} · {t('Still to make')}: {num(l.left)}</div>
            : <div className="b">KOT {num(l.kot)} · {t('New note')}: {l.note || t('none')}</div>}
        </Fragment>
      ))}
      <hr />
    </>
  )
}
