// Cancelling a bill: anyone at the till may ask, only the admin and the people the admin chose decide (the server checks both).
import { useState } from 'react'
import { api } from '../api'
import { useAuth } from '../auth'
import { dateBoth, money, timeStr } from '../format'
import { useT } from '../i18n'
import { Field, Icon, Modal, useLoad, useRun } from '../ui'

const useMayCancel = () => useAuth().user.permissions.includes('cancelbills')

/** A bill as this window needs it. `open`: not paid yet, so nothing was taken from stock and there is no number. */
export const orderToCancel = (o, t) => ({
  kind: 'order', id: o.id, bill_no: o.bill_no, amount: o.total, open: o.status === 'open', with_bills: [],
  label: o.table_name ? `${t('Table')} ${o.table_name}` : `${t('Takeaway')} #${o.id}`,
  paid: o.payments.reduce((a, p) => a + p.amount, 0),
})
export const stayToCancel = (s, t) => ({
  kind: 'stay', id: s.id, bill_no: s.bill_no, amount: s.bill.grand_total, paid: s.bill.paid, open: false,
  label: `${t('Room')} ${s.room_number} · ${s.guest_name}`, with_bills: s.bill.restaurant_orders.map((o) => o.bill_no),
})

function Restock({ value, onChange }) {
  const { t } = useT()
  return (
    <label className="check"><input type="checkbox" checked={value} onChange={(e) => onChange(e.target.checked)} /> {t('Put the items back into stock (only if the food was not made)')}</label>
  )
}

function Facts({ bill }) {
  const { t } = useT()
  return (
    <dl className="kv">
      <dt>{t('Bill')}</dt><dd>{bill.bill_no ? `${bill.bill_no} · ` : ''}{bill.label}</dd>
      <dt>{t('Total')}</dt><dd className="num">{money(bill.amount)}</dd>
      {bill.paid > 0 && <><dt>{t('Money to give back')}</dt><dd className="num">{money(bill.paid)}</dd></>}
      {bill.with_bills?.length > 0 && <><dt>{t('Restaurant bills cancelled with it')}</dt><dd>{bill.with_bills.join(', ')}</dd></>}
    </dl>
  )
}

/** `onDone(request)`: approved = cancelled now (the admin's own), pending = waiting for the admin. */
export function CancelBill({ bill, onClose, onDone }) {
  const { t } = useT()
  const run = useRun()
  const admin = useMayCancel()
  const [reason, setReason] = useState('')
  const [restock, setRestock] = useState(false)
  const [busy, setBusy] = useState(false)
  const go = async () => {
    setBusy(true)
    const r = await run(() => api.post('/bill-cancels', { kind: bill.kind, id: bill.id, reason, restock: admin && restock }),
      admin ? 'Bill cancelled' : 'Sent to the admin for approval')
    setBusy(false)
    if (r) onDone(r)
  }
  return (
    <Modal title={t('Cancel this bill?')} onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>{t('No, keep the bill')}</button>
      <button className="btn danger" disabled={busy || reason.trim().length < 3} onClick={go}>{t(admin ? 'Yes, cancel the bill' : 'Ask the admin to cancel')}</button>
    </>}>
      <div className="form">
        <Facts bill={bill} />
        <div className={'alert' + (admin ? ' bad' : ' info')}>
          {t(admin ? 'The bill is cancelled at once and cannot be brought back. It keeps its number in the sales register, with no sale.'
            : 'The bill is cancelled only after the admin approves it. Until then it cannot be changed or paid.')}
        </div>
        <Field label="Reason" required>
          <input value={reason} maxLength={200} autoFocus onChange={(e) => setReason(e.target.value)} placeholder={t('e.g. wrong items, guest left, billed twice')} />
        </Field>
        {admin && !bill.open && <Restock value={restock} onChange={setRestock} />}
      </div>
    </Modal>
  )
}

/** The admin's answer to one request. `approve`: yes or no. */
export function AnswerCancel({ req, approve, onClose, onDone }) {
  const { t } = useT()
  const run = useRun()
  const [note, setNote] = useState('')
  const [restock, setRestock] = useState(false)
  const [busy, setBusy] = useState(false)
  const go = async () => {
    setBusy(true)
    const r = await run(() => api.post(`/bill-cancels/${req.id}/${approve ? 'approve' : 'reject'}`, { note, restock: approve && restock }),
      approve ? 'Bill cancelled' : 'Request rejected')
    setBusy(false)
    if (r) onDone(r)
  }
  return (
    <Modal title={t(approve ? 'Approve and cancel this bill?' : 'Reject this request?')} onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>{t('Back')}</button>
      <button className={'btn ' + (approve ? 'danger' : 'primary')} disabled={busy} onClick={go}>{t(approve ? 'Yes, cancel the bill' : 'Reject: keep the bill')}</button>
    </>}>
      <div className="form">
        <Facts bill={req} />
        <div className="alert">{t('Reason')}: {req.reason} — {req.requested_name}</div>
        {approve && <div className="small muted">{t('Money already received is recorded as given back, the same way it was paid. A room bill is cancelled together with its restaurant bills.')}</div>}
        {/* an open bill has no number yet and took nothing from stock */}
        {approve && req.bill_no && <Restock value={restock} onChange={setRestock} />}
        <Field label="Note (optional)"><input value={note} maxLength={200} onChange={(e) => setNote(e.target.value)} /></Field>
      </div>
    </Modal>
  )
}

/** On a bill that waits for the admin: who asked and why, and what this person can do about it. */
export function WaitingCancel({ kind, id, onDone }) {
  const { t } = useT()
  const run = useRun()
  const { data } = useLoad(() => api.get('/bill-cancels'), [kind, id], 0, ['pos', 'rooms'])
  const [answer, setAnswer] = useState(null) // true: approve, false: reject
  const req = data?.pending.find((r) => r.kind === kind && r.ref_id === id)
  const takeBack = async () => { const r = await run(() => api.post(`/bill-cancels/${req.id}/withdraw`), 'Request taken back'); if (r) onDone(r) }
  return (
    <div className="alert mb">
      <b>{t('Waiting for the admin to approve the cancellation.')}</b>
      {req && <>
        <div>{t('Reason')}: {req.reason} — {req.requested_name}, {dateBoth(req.requested_at)} {timeStr(req.requested_at)}</div>
        <div className="row mt">
          {data.can_approve && <button className="btn sm danger" onClick={() => setAnswer(true)}><Icon name="check" /> {t('Approve')}</button>}
          {data.can_approve
            ? <button className="btn sm" onClick={() => setAnswer(false)}>{t('Reject')}</button>
            : <button className="btn sm" onClick={takeBack}>{t('Take the request back')}</button>}
        </div>
        {answer !== null && <AnswerCancel req={req} approve={answer} onClose={() => setAnswer(null)} onDone={(r) => { setAnswer(null); onDone(r) }} />}
      </>}
    </div>
  )
}
