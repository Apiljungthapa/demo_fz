import { useState } from 'react'
import { api } from '../api'
import { useAuth } from '../auth'
import { money, num, todayISO } from '../format'
import { useT } from '../i18n'
import { TaxModeCards } from '../components/TaxMode'
import { KitchenModeCards } from '../components/KitchenMode'
import ChipPicker from '../components/ChipPicker'
import OutletSelect from '../components/OutletSelect'
import MasterList from '../components/MasterList'
import { Badge, ErrorBox, Field, Icon, In, Loading, Modal, Search, Tabs, nameOf, roomType, useLoad, useRun } from '../ui'

export default function Settings() {
  const { t } = useT()
  const [tab, setTab] = useState('business')
  const tabs = [['business', 'Business & tax'], ['rooms', 'Rooms & tables']]
  return (
    <>
      <div className="page-head"><div><h1>{t('Settings')}</h1><p className="sub">{t('Business details, tax, rooms and tables')}</p></div></div>
      <Tabs value={tab} onChange={setTab} tabs={tabs} help={{
        business: 'Your business details, registration type (VAT or PAN), service charge and what is printed on every bill.',
        rooms: 'The numbered rooms, the quick charges for room bills (laundry, extra bed...), and the restaurant tables. Room types, prices and the menu are under Room types, Prices and Menu in the side menu.',
      }} />
      {tab === 'business' && <Business />}
      {tab === 'rooms' && <RoomsAdmin />}
    </>
  )
}

function Business() {
  const { t } = useT()
  const { settings, reloadSettings } = useAuth()
  const run = useRun()
  const [f, setF] = useState(settings)
  if (!f) return <Loading />
  const save = async () => {
    if (f.tax_mode !== settings.tax_mode && !window.confirm(t('Change registration type? It applies to new bills only. Old bills stay as they were.'))) return
    if (f.kitchen_screen === '0' && settings.kitchen_screen !== '0' && !window.confirm(t('Turn off the kitchen screen? Tickets waiting on it now leave the screen, and the kitchen works on from the printed KOT.'))) return
    if (await run(() => api.put('/settings', f), 'Saved')) reloadSettings()
  }
  const vat = f.tax_mode === 'vat'
  const flag = (k) => (
    <label className="check"><input type="checkbox" checked={f[k] === '1'} onChange={(e) => setF({ ...f, [k]: e.target.checked ? '1' : '0' })} /> {t(k === 'restaurant_service' ? 'Add service charge on restaurant bills' : 'Add service charge on room bills')}</label>
  )
  const dirty = JSON.stringify(f) !== JSON.stringify(settings)
  return (
    <div className="col" style={{ maxWidth: 760 }}>
      <section className="card form">
        <h2 className="sec">{t('Registration type')}</h2>
        <TaxModeCards value={f.tax_mode} onChange={(m) => setF({ ...f, tax_mode: m })} />
      </section>

      <section className="card form">
        <h2 className="sec">{t('Business details')}</h2>
        <p className="sec-sub">{t('Printed at the top of every bill.')}</p>
        <div className="grid2"><Field required label="Business name"><In form={f} set={setF} k="business_name" /></Field><Field label="Business name in Nepali"><In form={f} set={setF} k="business_name_ne" /></Field></div>
        <div className="grid3"><Field label="Address"><In form={f} set={setF} k="address" /></Field><Field label="Phone"><In form={f} set={setF} k="phone" /></Field><Field label={vat ? 'VAT number (same as your PAN)' : 'PAN number'} hint="Printed on every bill"><In form={f} set={setF} k="pan" /></Field></div>
      </section>

      <Outlets />

      <section className="card form">
        <h2 className="sec">{t('Tax & service charge')}</h2>
        <div className="grid3">
          {vat && <Field label="VAT %"><In form={f} set={setF} k="vat_rate" type="number" /></Field>}
          <Field label="Service charge %"><In form={f} set={setF} k="service_rate" type="number" /></Field>
          <Field label="Fiscal year" hint="Change on Shrawan 1 – bill numbers restart"><In form={f} set={setF} k="fiscal_year" placeholder="2083/84" /></Field>
        </div>
        <div className="col" style={{ gap: 6 }}>{flag('restaurant_service')}{flag('room_service')}</div>
        <div className="alert">{vat
          ? t('Tax is calculated as: service charge on the amount, then VAT on (amount + service charge). Check with your accountant that this matches how you file.')
          : t('No VAT is added to any bill. Service charge (if switched on above) is added to the amount. Switch to "VAT registered" if you get a VAT number.')}</div>
      </section>

      <section className="card form">
        <h2 className="sec">{t('Guest check-in and check-out')}</h2>
        <p className="sec-sub">{t('Shown on the website and at the front desk. A guest leaving on a day must be out of the room by the check-out time.')}</p>
        <div className="grid2">
          <Field label="Check-in from"><input type="time" value={f.checkin_time || '14:00'} onChange={(e) => setF({ ...f, checkin_time: e.target.value })} /></Field>
          <Field label="Check-out by"><input type="time" value={f.checkout_time || '12:00'} onChange={(e) => setF({ ...f, checkout_time: e.target.value })} /></Field>
        </div>
      </section>

      <section className="card form">
        <h2 className="sec">{t('Kitchen')}</h2>
        <p className="sec-sub">{t('How orders reach the kitchen. The KOT is printed either way.')}</p>
        <KitchenModeCards value={f.kitchen_screen === '0' ? '0' : '1'} onChange={(k) => setF({ ...f, kitchen_screen: k })} />
      </section>

      <section className="card form">
        <h2 className="sec">{t('Bill')}</h2>
        <p className="sec-sub">{t('Bills can be paid by cash, Fonepay, eSewa, Khalti or another source.')}</p>
        <Field label="Bill footer message"><In form={f} set={setF} k="bill_footer" /></Field>
      </section>

      <div className="savebar">
        <span className={'state' + (dirty ? ' dirty' : '')}>{dirty ? t('You have unsaved changes') : t('All changes saved')}</span>
        <button className="btn primary lg" onClick={save}>{t('Save settings')}</button>
      </div>
    </div>
  )
}

/** The restaurants and cafes of the hotel. Saved at once, unlike the form around it. */
function Outlets() {
  const outlets = useLoad(() => api.get('/outlets'), [], 0, ['settings'])
  if (!outlets.data) return outlets.error ? <ErrorBox error={outlets.error} retry={outlets.reload} /> : <Loading />
  return <MasterList title="Restaurants and cafes" noun="restaurant" addLabel="Add restaurant" endpoint="/outlets" items={outlets.data} onChange={() => outlets.reload(true)}
    hint="For a hotel with more than one restaurant. Each bill then shows the restaurant's name, with the hotel's name and PAN. Bill numbers stay one series. Set the restaurant of each table under Rooms & tables." />
}

// ------------------------------------------------------------------ menu
// ------------------------------------------------------------------ rooms & tables
function RoomsAdmin() {
  const { t, lang } = useT()
  const run = useRun()
  const rooms = useLoad(() => api.get('/rooms'), [], 0, ['rooms', 'settings'])
  const types = useLoad(() => api.get('/room-types'), [], 0, ['roomtypes'])
  const charges = useLoad(() => api.get('/room-charges'), [], 0, ['settings'])
  const tables = useLoad(() => api.get('/tables'), [], 0, ['pos', 'settings'])
  const outlets = useLoad(() => api.get('/outlets'), [], 0, ['settings']).data || []
  const typeList = types.data || []
  const [room, setRoom] = useState(null)
  const [table, setTable] = useState(null)
  const [part, setPart] = useState('rooms')
  const saveRoom = async () => {
    const b = { number: room.number, room_type_id: Number(room.room_type_id), floor: Number(room.floor) || 1, notes: room.notes || '' }
    if (await run(() => (room.id ? api.put('/rooms/' + room.id, b) : api.post('/rooms', b)), 'Saved')) { setRoom(null); rooms.reload(true); types.reload(true) }
  }
  const removeRoom = async () => {
    if (!window.confirm(t('Delete this room?'))) return
    if (await run(() => api.del('/rooms/' + room.id), 'Deleted')) { setRoom(null); rooms.reload(true); types.reload(true) }
  }
  const saveTable = async () => {
    const b = { name: table.name, seats: Number(table.seats) || 4, active: true, outlet_id: table.outlet_id || null }
    if (await run(() => (table.id ? api.put('/tables/' + table.id, b) : api.post('/tables', b)), 'Saved')) { setTable(null); tables.reload(true) }
  }
  const roomList = rooms.data || []
  const floors = [...new Set(roomList.map((r) => r.floor))].sort((x, y) => x - y)
  const newRoom = () => setRoom({ number: '', room_type_id: typeList[0]?.id || '', floor: 1, notes: '' })
  return (
    <div className="col">
      <div className="chips" role="tablist">
        {[['rooms', 'Rooms', roomList.length], ['charges', 'Room bill charges', (charges.data || []).length], ['tables', 'Restaurant tables', (tables.data || []).length]].map(([k, l, n]) => (
          <button key={k} role="tab" aria-selected={part === k} className={'chip' + (part === k ? ' active' : '')} onClick={() => setPart(k)}>{t(l)} ({num(n)})</button>
        ))}
      </div>

      {part === 'rooms' && (
        <section className="card">
          <div className="card-head">
            <div><h2>{t('Rooms')}</h2><div className="small muted">{t('Each numbered room belongs to a room type. Types and nightly prices are edited under Room types in the side menu; the website sells as many rooms of a type as are listed here.')}</div></div>
            <span className="spacer" /><button className="btn primary" disabled={!typeList.length} onClick={newRoom}><Icon name="plus" /> {t('Add room')}</button>
          </div>
          {!rooms.data && <Loading />}
          {rooms.data && !typeList.length && <div className="alert info small">{t('Add a room type first (Rooms in the side menu).')}</div>}
          {floors.map((fl) => {
            const list = roomList.filter((r) => r.floor === fl)
            return (
              <div key={fl} className="floor-block">
                <div className="floor-head"><b>{t('Floor')} {num(fl)}</b><span className="muted small">{num(list.length)} {t(list.length === 1 ? 'room' : 'rooms')}</span></div>
                <div className="tile-grid">
                  {list.map((r) => (
                    <button key={r.id} className="tile" onClick={() => setRoom(r)} aria-label={`${t('Room')} ${r.number}, ${t('Edit')}`}>
                      <span className="no">{r.number}</span>
                      <span className="small muted">{roomType(r, lang, t)}</span>
                      <span className="num bold small">{money(r.rate, { round: true })}</span>
                    </button>
                  ))}
                </div>
              </div>
            )
          })}
        </section>
      )}

      {part === 'charges' && (
        <>
          <div className="alert info small">{t('These quick buttons appear when staff add a charge to a room bill (Rooms → guest → Add charge). They are the same for every room.')}</div>
          {charges.data
            ? <MasterList title="Room bill charges" noun="charge" addLabel="Add charge" endpoint="/room-charges" items={charges.data} onChange={() => charges.reload(true)} withPrice />
            : charges.error ? <ErrorBox error={charges.error} retry={charges.reload} /> : <Loading />}
        </>
      )}

      {part === 'tables' && (
        <section className="card">
          <div className="card-head">
            <div><h2>{t('Restaurant tables')}</h2><div className="small muted">{t('These appear on the Restaurant screen. Tap a table to change it.')}</div></div>
            <span className="spacer" /><button className="btn primary" onClick={() => setTable({ name: '', seats: 4 })}><Icon name="plus" /> {t('Add table')}</button>
          </div>
          {!tables.data && <Loading />}
          <div className="tile-grid">
            {tables.data?.map((x) => (
              <button key={x.id} className="tile" onClick={() => setTable(x)} aria-label={`${x.name}, ${t('Edit')}`}>
                <span className="no">{x.name}</span>
                <span className="small muted">{num(x.seats)} {t('seats')}{x.outlet_id ? ` · ${outlets.find((o) => o.id === x.outlet_id)?.name || ''}` : ''}</span>
              </button>
            ))}
          </div>
        </section>
      )}

      {room && (
        <Modal title={room.id ? `${t('Room')} ${room.number}` : t('Add room')} onClose={() => setRoom(null)} footer={<>
          {room.id && <button className="btn danger" onClick={removeRoom}><Icon name="trash" /> {t('Delete')}</button>}
          <span className="spacer" />
          <button className="btn" onClick={() => setRoom(null)}>{t('Cancel')}</button>
          <button className="btn primary" disabled={!room.number || !room.room_type_id} onClick={saveRoom}>{t('Save')}</button></>}>
          <div className="form">
            <div className="grid2"><Field label="Room number" required><In form={room} set={setRoom} k="number" autoFocus /></Field><Field label="Floor"><In form={room} set={setRoom} k="floor" type="number" /></Field></div>
            <Field label="Room type" required hint="The price per night comes from the room type">
              <select value={room.room_type_id} onChange={(e) => setRoom({ ...room, room_type_id: e.target.value })}>
                {typeList.map((x) => <option key={x.id} value={x.id}>{x.name} · {money(x.rate, { round: true })}</option>)}
              </select>
            </Field>
            <Field label="Notes"><In form={room} set={setRoom} k="notes" /></Field>
          </div>
        </Modal>
      )}
      {table && (
        <Modal title={table.id ? t('Edit table') : t('Add table')} onClose={() => setTable(null)} footer={<><button className="btn" onClick={() => setTable(null)}>{t('Cancel')}</button><button className="btn primary" disabled={!table.name} onClick={saveTable}>{t('Save')}</button></>}>
          <div className="form"><Field label="Table name" required><In form={table} set={setTable} k="name" autoFocus /></Field><Field label="Seats"><In form={table} set={setTable} k="seats" type="number" /></Field>
            {outlets.length > 0 && <Field label="Restaurant"><OutletSelect outlets={outlets} value={table.outlet_id} onChange={(id) => setTable({ ...table, outlet_id: id })} /></Field>}</div>
        </Modal>
      )}
    </div>
  )
}
