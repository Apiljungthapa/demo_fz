import { useState } from 'react'
import { api } from '../api'
import { AnswerCancel, CancelBill } from '../components/CancelBill'
import { KitchenSlip } from '../components/KotReceipt'
import { PrintNow } from '../components/Receipt'
import { dateBoth, money, num, timeStr } from '../format'
import { useT } from '../i18n'
import { Badge, ErrorBox, Icon, Loading, Modal, useLoad, useRun } from '../ui'

const STATUS = { approved: ['bad', 'Cancelled'], rejected: ['ok', 'Rejected: bill kept'], withdrawn: ['', 'Taken back'] }
const when = (at) => `${dateBoth(at)} ${timeStr(at)}`

/** Bills somebody asked to cancel: the admin approves or rejects them here, and everyone sees what was decided. */
export default function BillCancels() {
  const { t } = useT()
  const run = useRun()
  const { data, error, loading, reload } = useLoad(() => api.get('/bill-cancels'), [], 30000, ['pos', 'rooms'])
  const [answer, setAnswer] = useState(null) // { req, approve }
  const [stop, setStop] = useState(null) // the bill whose food a kitchen without a screen must stop making

  const takeBack = async (r) => { if (await run(() => api.post(`/bill-cancels/${r.id}/withdraw`), 'Request taken back')) reload(true) }
  const done = async (r) => {
    setAnswer(null)
    reload(true)
    if (r.kitchen_slip) {
      const order = await run(() => api.get('/orders/' + r.ref_id))
      if (order) setStop({ ...order, kitchen_slip: r.kitchen_slip })
    }
  }

  return (
    <>
      <div className="page-head"><div><h1>{t('Bill cancellations')}</h1><p className="sub">{t('Staff ask to cancel a bill. It is cancelled only when the admin approves.')}</p></div></div>
      {loading && !data && <Loading />}
      {error && !data && <ErrorBox error={error} retry={reload} />}
      {data && (
        <div className="col" style={{ gap: 18 }}>
          <section>
            <h2 className="mb">{t('Waiting for approval')} {data.pending.length > 0 && <Badge kind="warn">{num(data.pending.length)}</Badge>}</h2>
            {data.pending.length === 0 && <div className="card empty">{t('No bill is waiting')}</div>}
            <div className="col">
              {data.pending.map((r) => (
                <div key={r.id} className="card">
                  <div className="row">
                    <div style={{ minWidth: 0 }}>
                      <b>{r.bill_no ? `${r.bill_no} · ` : ''}{r.label}</b> <Badge kind="info">{t(r.kind === 'stay' ? 'Room bill' : 'Restaurant bill')}</Badge>
                      <div>{t('Reason')}: {r.reason}</div>
                      <div className="small muted">{t('Asked by')} {r.requested_name} · {when(r.requested_at)}</div>
                    </div>
                    <span className="spacer" />
                    <b className="num">{money(r.amount)}</b>
                    {data.can_approve ? <>
                      <button className="btn" onClick={() => setAnswer({ req: r, approve: false })}>{t('Reject')}</button>
                      <button className="btn danger" onClick={() => setAnswer({ req: r, approve: true })}><Icon name="check" /> {t('Approve')}</button>
                    </> : <button className="btn" onClick={() => takeBack(r)}>{t('Take the request back')}</button>}
                  </div>
                </div>
              ))}
            </div>
          </section>

          <FindBill onDone={done} />

          <section>
            <h2 className="mb">{t('Decided')}</h2>
            <div className="card flush table-wrap">
              <table className="table">
                <thead><tr><th>{t('Bill')}</th><th>{t('Reason')}</th><th>{t('Asked by')}</th><th>{t('Decision')}</th><th className="right">{t('Total')}</th><th className="right">{t('Given back')}</th></tr></thead>
                <tbody>
                  {data.done.map((r) => (
                    <tr key={r.id}>
                      <td><div className="bold nowrap">{r.bill_no || '—'}</div><div className="tiny muted">{r.label}</div>{r.with_bill && <div className="tiny muted">{t('with room bill')} {r.with_bill}</div>}</td>
                      <td>{r.reason}{r.restocked && <div className="tiny muted">{t('Items put back into stock')}</div>}</td>
                      <td>{r.requested_name}<div className="tiny muted">{when(r.requested_at)}</div></td>
                      <td><Badge kind={STATUS[r.status][0]}>{t(STATUS[r.status][1])}</Badge><div className="tiny muted">{r.decided_name} · {when(r.decided_at)}</div>{r.decision_note && <div className="tiny">{r.decision_note}</div>}</td>
                      <td className="right num">{money(r.amount)}</td>
                      <td className="right num">{r.refund ? money(r.refund) : '—'}</td>
                    </tr>
                  ))}
                  {data.done.length === 0 && <tr><td colSpan="6" className="empty">{t('No bill was cancelled yet')}</td></tr>}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      )}
      {answer && <AnswerCancel {...answer} onClose={() => setAnswer(null)} onDone={done} />}
      {stop && <StopKitchen order={stop} onClose={() => setStop(null)} />}
    </>
  )
}

/** A finished bill of any day, by the number printed on it. */
function FindBill({ onDone }) {
  const { t } = useT()
  const run = useRun()
  const [no, setNo] = useState('')
  const [bill, setBill] = useState(null)
  const [asking, setAsking] = useState(false)
  const find = async (e) => {
    e.preventDefault()
    setBill((await run(() => api.get('/bill-cancels/find?bill_no=' + encodeURIComponent(no.trim())))) || null)
  }
  return (
    <section className="card">
      <h2 className="mb">{t('Cancel a finished bill')}</h2>
      <form className="row" onSubmit={find}>
        <input style={{ flex: '1 1 200px' }} value={no} onChange={(e) => { setNo(e.target.value); setBill(null) }} placeholder={t('Bill no. as printed on the bill')} aria-label={t('Bill no.')} />
        <button className="btn" disabled={!no.trim()}><Icon name="search" /> {t('Find')}</button>
      </form>
      {bill && (
        <div className="row mt">
          <div><b>{bill.bill_no} · {bill.label}</b><div className="small muted">{when(bill.date)}</div>{bill.blocked && <div className="small">{t(bill.blocked)}</div>}</div>
          <span className="spacer" /><b className="num">{money(bill.amount)}</b>
          <button className="btn danger" disabled={!!bill.blocked} onClick={() => setAsking(true)}>{t('Cancel bill')}</button>
        </div>
      )}
      {asking && bill && <CancelBill bill={bill} onClose={() => setAsking(false)} onDone={(r) => { setAsking(false); setBill(null); setNo(''); onDone(r) }} />}
    </section>
  )
}

/** The kitchen works from paper: nobody there knows yet. Printed only on request, as the admin may be on a phone. */
function StopKitchen({ order, onClose }) {
  const { t } = useT()
  const [printing, setPrinting] = useState(false)
  return (
    <Modal title={t('Tell the kitchen to stop')} onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>{t('Done')}</button>
      <button className="btn primary" disabled={printing} onClick={() => setPrinting(true)}><Icon name="print" /> {t('Print slip for the kitchen')}</button>
    </>}>
      <p>{t('These dishes were already sent to the kitchen on paper:')}</p>
      <ul>{order.kitchen_slip.lines.map((l, i) => <li key={i}>KOT {num(l.kot)}: {num(l.qty)} × {l.name}</li>)}</ul>
      {printing && <PrintNow onDone={onClose}><KitchenSlip slip={order.kitchen_slip} order={order} /></PrintNow>}
    </Modal>
  )
}
