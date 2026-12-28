// "Is there a screen in the kitchen?" – chosen in Settings -> Business & tax.
import { useT } from '../i18n'

const OPTIONS = [
  ['1', 'Kitchen screen and printed KOT', ['The kitchen has a tablet or computer', 'The cook marks food as cooking and ready', 'The bill shows when food is ready']],
  ['0', 'Printed KOT only (no screen)', ['The kitchen works from the printed ticket', 'No cooking or ready buttons anywhere', 'A slip is printed when a dish is cancelled or changed']],
]

export function KitchenModeCards({ value, onChange }) {
  const { t } = useT()
  return (
    <div className="choices" role="radiogroup" aria-label={t('Kitchen')}>
      {OPTIONS.map(([k, title, points]) => (
        <button key={k} type="button" role="radio" aria-checked={value === k} className={'choice' + (value === k ? ' on' : '')} onClick={() => onChange(k)}>
          <span className="ttl"><span className="radio" />{t(title)}</span>
          <ul>{points.map((p) => <li key={p}>{t(p)}</li>)}</ul>
        </button>
      ))}
    </div>
  )
}
