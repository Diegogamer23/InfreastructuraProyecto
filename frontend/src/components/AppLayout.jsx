import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import {
  IconArrowsExchange,
  IconChartBar,
  IconCreditCard,
  IconLayoutDashboard,
  IconLogout,
  IconSparkles,
} from '@tabler/icons-react'
import { useAuth } from '../auth/useAuth.js'

const navigation = [
  { to: '/app/dashboard', label: 'Resumen', icon: IconLayoutDashboard },
  { to: '/app/movements', label: 'Movimientos', icon: IconArrowsExchange },
  { to: '/app/budgets', label: 'Presupuestos', icon: IconChartBar },
  { to: '/app/cards', label: 'Tarjetas', icon: IconCreditCard },
]

export default function AppLayout() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const email = user?.signInDetails?.loginId || user?.username || 'Mi cuenta'

  async function handleLogout() {
    await logout()
    navigate('/login', { replace: true })
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand-lockup sidebar-brand">
          <div className="brand-mark">F</div>
          <span>Finanzas <strong>Claras</strong></span>
        </div>
        <p className="nav-label">TU ESPACIO</p>
        <nav className="side-navigation" aria-label="Secciones de la aplicación">
          {navigation.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}
            >
              <span className="nav-icon" aria-hidden="true"><item.icon size={19} stroke={1.8} /></span>
              {item.label}
            </NavLink>
          ))}
        </nav>

        <div className="sidebar-note">
          <span className="note-icon"><IconSparkles size={17} stroke={1.8} /></span>
          <strong>Tu dinero, más claro</strong>
          <p>Registra ingresos y gastos para entender mejor tus decisiones.</p>
        </div>

        <div className="sidebar-user">
          <div className="avatar">{email.slice(0, 1).toUpperCase()}</div>
          <div className="user-copy"><strong>Mi cuenta</strong><span>{email}</span></div>
          <button
            className="logout-button"
            type="button"
            onClick={handleLogout}
            title="Cerrar sesión"
            aria-label="Cerrar sesión"
          >
            <IconLogout size={18} stroke={1.8} />
          </button>
        </div>
      </aside>

      <main className="main-area">
        <header className="app-topbar">
          <div className="mobile-brand brand-lockup">
            <div className="brand-mark">F</div>
            <span>Finanzas <strong>Claras</strong></span>
          </div>
          <span className="eyebrow">TU ESPACIO FINANCIERO</span>
          <button className="mobile-logout" type="button" onClick={handleLogout}>Salir</button>
        </header>
        <div className="page-content"><Outlet /></div>
      </main>
    </div>
  )
}
