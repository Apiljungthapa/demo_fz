import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { api } from '../api'
import { useAuth } from '../auth'
import KotReceipt from '../components/KotReceipt'
import { PrintNow } from '../components/Receipt'
import { duration, minutesAgo, num, timeStr } from '../format'
import { useT } from '../i18n'
import { OPS } from '../paths'
import { Badge, ErrorBox, Icon, Loading, Tabs, nameOf, useLoad, useRun } from '../ui'

const COLUMNS = [['new', 'New'], ['cooking', 'Cooking'], ['ready', 'Ready']]
const LATE = 15 // minutes waiting: amber
const VERY_LATE = 30 // red
const SOUND = 'ops_kitchen_sound'

let audio
function beep() {
  try {
    audio ||= new AudioContext()
    audio.resume()
    for (const at of [0, 0.25]) {
      const o = audio.createOscillator(), g = audio.createGain()
      o.frequency.value = 880
      g.gain.value = 0.2
      o.connect(g).connect(audio.destination)
      o.start(audio.currentTime + at)
      o.stop(audio.currentTime + at + 0.15)
    }
  } catch { /* no sound on this device */ }
}

export default function Kitchen() {
  const { t } = useT()
  const { settings } = useAuth()
  const paper = settings?.kitchen_screen === '0' // no screen in the kitchen: only the list of printed tickets
  const [tab, setTab] = useState('active')
  const [print, setPrint] = useState(null)
  const [sound, setSound] = useState(() => localStorage.getItem(SOUND) === '1')
  const toggleSound = () => {
    const on = !sound
    setSound(on)
    localStorage.setItem(SOUND, on ? '1' : '0')
    if (on) beep()
  }
  return (
    <>
      <div className="page-head">
        <div><h1>{t('Kitchen')}</h1><p className="sub">{t('Kitchen order tickets (KOT) sent from the bills')}</p></div>
        <span className="spacer" />
        {!paper && <button className="btn" aria-pressed={sound} onClick={toggleSound}>{t(sound ? 'Sound on' : 'Sound off')}</button>}
      </div>
      {paper ? <p className="muted">{t("Today's KOT, the newest first. The kitchen works from the printed tickets; print one again here if it was lost.")}</p> : <Tabs value={tab} onChange={setTab} tabs={[['active', 'KOT to prepare'], ['today', "Today's KOT"]]}
        help={{
          active: 'A ticket appears here when a bill is sent to the kitchen. Start cooking, then mark it ready: the bill then shows that the food is ready.',
          today: 'Every ticket sent today, the newest first, with the time of each step and how long it took.',
        }} />}
      {tab === 'active' && !paper ? <Board sound={sound} onPrint={setPrint} /> : <Today paper={paper} onPrint={setPrint} />}
      {print && (
        <PrintNow onDone={() => setPrint(null)}>
          <KotReceipt kot={print} order={{ ...print, id: print.order_id }} copy={print.status === 'printed'} />
        </PrintNow>
      )}
    </>
  )
}

function Board({ sound, onPrint }) {
  const { t } = useT()
  const { data, error, loading, reload } = useLoad(() => api.get('/kitchen/tickets?view=active'), [], 10000, ['pos'])
  const [, setTick] = useState(0)
  useEffect(() => { const id = setInterval(() => setTick((n) => n + 1), 30000); return () => clearInterval(id) }, [])
  // ring for a ticket that was not there before (not for the ones found when the page opens)
  const last = useRef(null)
  useEffect(() => {
    if (!data) return
    const newest = Math.max(0, ...data.map((k) => k.id))
    if (last.current !== null && newest > last.current && sound) beep()
    last.current = Math.max(newest, last.current ?? 0)
  }, [data, sound])

  if (loading && !data) return <Loading />
  if (!data) return <ErrorBox error={error} retry={reload} />
  return (
    <div className="kot-board">
      {COLUMNS.map(([status, label]) => {
        const list = data.filter((k) => k.status === status)
        return (
          <section key={status}>
            <h2 className="kot-col">{t(label)} <Badge>{num(list.length)}</Badge></h2>
            <div className="col">
              {list.map((k) => <Ticket key={k.id} k={k} onPrint={onPrint} reload={reload} />)}
              {list.length === 0 && <div className="empty">{t('No tickets')}</div>}
            </div>
          </section>
        )
      })}
    </div>
  )
}

function Ticket({ k, onPrint, reload }) {
  const { t, lang } = useT()
  const { user } = useAuth()
  const navigate = useNavigate()
  const run = useRun()
  const [busy, setBusy] = useState(false)
  const move = async (status) => {
    setBusy(true)
    await run(() => api.put(`/kitchen/tickets/${k.id}/status`, { status }))
    await reload(true)
    setBusy(false)
  }
  const mins = minutesAgo(k.created_at)
  const late = k.status === 'ready' || !k.live ? '' : mins >= VERY_LATE ? ' vlate' : mins >= LATE ? ' late' : ''
  const next = { new: ['cooking', 'Start cooking'], cooking: ['ready', 'Food is ready'], ready: ['served', 'Served'] }[k.status]
  const back = { cooking: 'new', ready: 'cooking' }[k.status]
  return (
    <article className={'ticket' + late}>
      <div className="ticket-head">
        <div>
          <b className="kot-where">{k.table_name ? `${t('Table')} ${k.table_name}` : `${t('Takeaway')} #${k.order_id}`}</b>
          <div className="muted small">KOT {num(k.number)} · {timeStr(k.created_at)} · {duration(mins, t)}</div>
          <div className="muted small">{[k.outlet_name, k.sent_by, k.customer, k.room_number && `${t('Room')} ${k.room_number}`].filter(Boolean).join(' · ')}</div>
        </div>
        {!k.live ? <Badge kind="bad">{t('Cancelled')}</Badge> : k.bill_status !== 'open' && <Badge kind="ok">{t(k.bill_status === 'charged' ? 'Room' : 'Paid')}</Badge>}
      </div>
      {k.lines.map((l) => (
        <div key={l.id} className="ticket-item">
          <span className="q num">{l.qty > 0 ? num(l.qty) : <s>{num(l.cancelled_qty)}</s>}</span>
          <div>
            <b>{l.qty > 0 ? nameOf(l, lang) : <s>{nameOf(l, lang)}</s>}</b>
            {l.note && l.qty > 0 && <div className="kot-note">{l.note}</div>}
            {l.cancelled_qty > 0 && <div className="kot-cancel">{t('Cancelled')}: {num(l.cancelled_qty)}</div>}
          </div>
        </div>
      ))}
      <div className="kot-actions">
        {k.live
          ? <button className="btn primary block" disabled={busy} onClick={() => move(next[0])}>{t(next[1])}</button>
          : <button className="btn danger block" disabled={busy} onClick={() => move('cancelled')}>{t('OK, clear it')}</button>}
        <div className="row tight">
          <button className="btn sm" onClick={() => onPrint(k)}><Icon name="print" /> {t('Print KOT')}</button>
          {user.modules.includes('pos') && <button className="btn sm" onClick={() => navigate(`${OPS.pos}?order=${k.order_id}`)}><Icon name="pos" /> {t('Open bill')}</button>}
          {back && k.live && <button className="btn sm" disabled={busy} onClick={() => move(back)}>← {t('Back')}</button>}
        </div>
      </div>
    </article>
  )
}

const LABEL = { new: 'New', cooking: 'Cooking', ready: 'Ready', served: 'Served', cancelled: 'Cancelled', printed: 'Sent' }
const KIND = { new: 'warn', cooking: 'info', ready: 'ok', served: '', cancelled: 'bad', printed: 'info' }

/** The time a step was reached, and under it how long that took since the step before. */
function StepTime({ at, since }) {
  const { t } = useT()
  if (!at) return <td className="muted">—</td>
  const mins = since ? Math.max(0, Math.round((new Date(at) - new Date(since)) / 60000)) : null
  return (
    <td className="nowrap">
      {timeStr(at)}
      {mins !== null && <div className="tiny muted">{mins < 1 ? t('under 1 min') : duration(mins, t)}</div>}
    </td>
  )
}

function Today({ paper, onPrint }) {
  const { t, lang } = useT()
  const { data, error, loading, reload } = useLoad(() => api.get('/kitchen/tickets?view=today'), [], 0, ['pos'])
  if (loading && !data) return <Loading />
  if (!data) return <ErrorBox error={error} retry={reload} />
  return (
    <div className="card flush table-wrap">
      <table className="table">
        <thead><tr><th>KOT</th><th>{t('Table')}</th><th>{t('Dishes')}</th><th>{t('Sent')}</th>{!paper && <><th>{t('Cooking')}</th><th>{t('Ready')}</th><th>{t('Served')}</th></>}<th>{t('Status')}</th><th /></tr></thead>
        <tbody>
          {data.map((k) => {
            const status = k.live ? k.status : 'cancelled'
            return (
              <tr key={k.id}>
                <td className="num">{num(k.number)}</td>
                <td>{k.table_name || `${t('Takeaway')} #${k.order_id}`}{k.outlet_name && <div className="tiny muted">{k.outlet_name}</div>}</td>
                <td>{k.lines.map((l) => `${num(l.qty || l.cancelled_qty)} × ${nameOf(l, lang)}`).join(', ')}</td>
                <StepTime at={k.created_at} />
                {!paper && <>
                  <StepTime at={k.cooking_at} since={k.created_at} />
                  <StepTime at={k.ready_at} since={k.cooking_at || k.created_at} />
                  <StepTime at={k.served_at} since={k.ready_at} />
                </>}
                <td><Badge kind={KIND[status]}>{t(LABEL[status])}</Badge></td>
                <td className="right"><button className="btn sm" onClick={() => onPrint(k)} aria-label={t('Print KOT')}><Icon name="print" /></button></td>
              </tr>
            )
          })}
          {data.length === 0 && <tr><td colSpan={paper ? 6 : 9} className="empty">{t('No tickets')}</td></tr>}
        </tbody>
      </table>
    </div>
  )
}
