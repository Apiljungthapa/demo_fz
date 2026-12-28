// "Whole hotel, or one restaurant" above the dashboard and the reports. Not shown in a hotel with only one restaurant.
import { api } from '../api'
import { useAuth } from '../auth'
import { useT } from '../i18n'
import { nameOf, useLoad } from '../ui'

/** `value`: null = the whole hotel, or { key, name } of one restaurant. `key` goes to the server as `outlet`. */
export default function OutletFilter({ value, onChange }) {
  const { t, lang } = useT()
  const { settings } = useAuth()
  const { data } = useLoad(() => api.get('/reports/outlets'), [], 0, ['settings'])
  if (!data?.length && !value) return null
  const label = (o) => (o.key === 'hotel' ? t('{hotel} (own bills)', { hotel: settings?.business_name }) : nameOf(o, lang) + (o.deleted ? ` (${t('Deleted')})` : ''))
  const chip = (o, text) => (
    <button key={o ? o.key : ''} type="button" aria-pressed={(value?.key || '') === (o?.key || '')} className={'chip' + ((value?.key || '') === (o?.key || '') ? ' active' : '')}
      onClick={() => onChange(o && { key: o.key, name: text })}>{text}</button>
  )
  return (
    <div className="chips" role="group" aria-label={t('Restaurant')}>
      {chip(null, t('Whole hotel'))}
      {(data || []).map((o) => chip(o, label(o)))}
    </div>
  )
}
