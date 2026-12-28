import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { api } from './api'
import { useOnLive } from './ui'

const Ctx = createContext(null)

/** Who is logged in (from the admin panel's login) and the business settings the screens need. */
export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [settings, setSettings] = useState(null)
  const [ready, setReady] = useState(false)

  const reloadSettings = useCallback(() => api.get('/settings').then(setSettings).catch(() => {}), [])

  useEffect(() => {
    let live = true
    Promise.all([api.get('/me'), api.get('/settings')])
      .then(([u, s]) => { if (live) { setUser(u); setSettings(s) } })
      .catch(() => {})
      .finally(() => live && setReady(true))
    return () => { live = false }
  }, [])
  // changed elsewhere (business details, tax, hotel times; or this person's access): every open screen follows
  useOnLive(['settings'], reloadSettings)
  useOnLive(['staff'], () => api.get('/me').then(setUser).catch(() => {}))

  const isVat = settings?.tax_mode === 'vat' // false = PAN-only business: no VAT anywhere
  return <Ctx.Provider value={{ user, settings, isVat, ready, reloadSettings }}>{children}</Ctx.Provider>
}

export const useAuth = () => useContext(Ctx)
