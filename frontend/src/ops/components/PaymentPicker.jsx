// How the guest pays: cash, a wallet, or another source that is typed in. Used for restaurant bills and room bills.
import { useEffect, useState } from 'react'
import { money } from '../format'
import { useT } from '../i18n'
import { Field, METHODS } from '../ui'

export const CASH = { method: 'cash', reference: '' }
/** "Others" needs its source before the payment can be taken. */
export const payReady = (pay) => pay.method !== 'other' || !!pay.reference.trim()

/** The buttons. `value` is { method, reference }. `amount`: also remind staff to check that a wallet payment has arrived. */
export function PayMethod({ value, onChange, amount = 0 }) {
  const { t } = useT()
  return (
    <>
      <div className="chips pay-methods" role="radiogroup" aria-label={t('Paid by')}>
        {METHODS.map(([k, label]) => (
          <button key={k} type="button" role="radio" aria-checked={value.method === k} className={'chip' + (value.method === k ? ' active' : '')}
            onClick={() => value.method !== k && onChange({ method: k, reference: '' })}>{t(label)}</button>
        ))}
      </div>
      {value.method === 'other' && (
        <Field label="Paid from" required>
          <input value={value.reference} maxLength={60} autoFocus placeholder={t('e.g. IME Pay, bank transfer, card')}
            onChange={(e) => onChange({ ...value, reference: e.target.value })} />
        </Field>
      )}
      {amount > 0 && value.method !== 'cash' && <div className="alert">{t('Check that {total} has arrived before you confirm.', { total: money(amount) })}</div>}
    </>
  )
}

/** One payment for the whole amount. Reports it to the parent, and whether it can be taken. */
export default function PaymentPicker({ total, onChange }) {
  const { t } = useT()
  const [pay, setPay] = useState(CASH)
  useEffect(() => { onChange([{ ...pay, amount: Number(total) }], Number(total) > 0 && payReady(pay)) }, [total, pay]) // eslint-disable-line
  return (
    <>
      <PayMethod value={pay} onChange={setPay} amount={Number(total)} />
      {pay.method === 'cash' && <div className="alert">{t('Take the payment in cash')}: <b>{money(total)}</b></div>}
    </>
  )
}
