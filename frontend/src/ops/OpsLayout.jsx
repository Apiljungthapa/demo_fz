import { useEffect, useState } from 'react'
import { Outlet } from 'react-router'
import './ops.css'
import './ops-theme.css'
import { AuthProvider, useAuth } from './auth'
import { adDate, bsDate, nowNPT, timeStr } from './format'
import { LangProvider, useT } from './i18n'
import { Loading, ToastProvider } from './ui'

function Clock() {
  const [n, setN] = useState(nowNPT())
  useEffect(() => { const id = setInterval(() => setN(nowNPT()), 20000); return () => clearInterval(id) }, [])
  return (
    <div className="date">
      <div className="bold">{bsDate(n)}</div>
      <div><span className="ad">{adDate(n)} · </span>{timeStr(n)}</div>
    </div>
  )
}

function Bar() {
  const { lang, setLang } = useT()
  return (
    <div className="ops-bar">
      <Clock />
      <div className="langtoggle" role="group" aria-label="Language">
        <button className={lang === 'en' ? 'on' : ''} onClick={() => setLang('en')}>EN</button>
        <button className={lang === 'ne' ? 'on' : ''} onClick={() => setLang('ne')}>नेपाली</button>
      </div>
    </div>
  )
}

function Body() {
  const { ready, user } = useAuth()
  if (!ready) return <Loading />
  if (!user) return <div className="alert bad">Your login could not be checked. Reload the page.</div>
  return (
    <>
      <Bar />
      <Outlet />
    </>
  )
}

/** Wraps the restaurant, front-desk, stock and payroll screens: their own styles, language and toasts, the admin panel's login. */
export default function OpsLayout() {
  return (
    <div className="ops">
      <LangProvider>
        <ToastProvider>
          <AuthProvider>
            <Body />
          </AuthProvider>
        </ToastProvider>
      </LangProvider>
    </div>
  )
}
