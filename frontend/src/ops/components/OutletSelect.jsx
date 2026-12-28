// Which restaurant or cafe of the hotel. The first choice (null) is the hotel in its own name.
import { useAuth } from '../auth'
import { useT } from '../i18n'
import { nameOf } from '../ui'

export default function OutletSelect({ outlets, value, onChange }) {
  const { t, lang } = useT()
  const { settings } = useAuth()
  return (
    <select value={value || ''} onChange={(e) => onChange(Number(e.target.value) || null)} aria-label={t('Restaurant')}>
      <option value="">{settings?.business_name || t('Hotel')}</option>
      {outlets.map((o) => <option key={o.id} value={o.id}>{nameOf(o, lang)}</option>)}
    </select>
  )
}
