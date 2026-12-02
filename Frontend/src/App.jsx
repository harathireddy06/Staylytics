import { BrowserRouter, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { useState } from 'react'
import {
  LayoutDashboard, MessageSquareWarning, Search, Fingerprint, BrainCircuit,
  WandSparkles, Building2, Bell, ChevronLeft, Menu, UserRound
} from 'lucide-react'
import './App.css'
import Dashboard from './pages/Dashboard'
import GuestPortal from './pages/GuestPortal'
import TrackComplaint from './pages/TrackComplaint'
import ComplaintDNA from './pages/ComplaintDNA'
import RootCause from './pages/RootCause'
import RecoverySimulator from './pages/RecoverySimulator'
import DepartmentPerformance from './pages/DepartmentPerformance'

const navigation = [
  { to: '/', label: 'Overview', icon: LayoutDashboard },
  { to: '/guest-portal', label: 'Guest Complaint Portal', icon: MessageSquareWarning },
  { to: '/track', label: 'Complaint Tracking', icon: Search },
  { to: '/complaint-dna', label: 'Complaint DNA', icon: Fingerprint },
  { to: '/root-cause', label: 'Root-Cause Intelligence', icon: BrainCircuit },
  { to: '/recovery-simulator', label: 'Service Recovery Simulator', icon: WandSparkles },
  { to: '/departments', label: 'Department Performance', icon: Building2 },
]

function Layout() {
  const [collapsed, setCollapsed] = useState(false)
  const [mobileOpen, setMobileOpen] = useState(false)
  const location = useLocation()
  const current = navigation.find((item) => item.to === location.pathname)

  return (
    <div className={`app-shell ${collapsed ? 'collapsed' : ''}`}>
      <aside className={`sidebar ${mobileOpen ? 'mobile-open' : ''}`}>
        <div className="brand">
          <div className="brand-mark">S</div>
          <div className="brand-text"><strong>Staylytics</strong><span>Hotel Operations</span></div>
        </div>
        <nav>
          {navigation.map(({ to, label, icon: Icon }) => (
            <NavLink key={to} to={to} end={to === '/'} onClick={() => setMobileOpen(false)} className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`} title={collapsed ? label : undefined}>
              <Icon size={19} /><span>{label}</span>
            </NavLink>
          ))}
        </nav>
        <button className="collapse-button" onClick={() => setCollapsed(!collapsed)} aria-label="Collapse sidebar"><ChevronLeft size={18} /></button>
      </aside>

      {mobileOpen && <button className="sidebar-overlay" aria-label="Close menu" onClick={() => setMobileOpen(false)} />}

      <main className="main-area">
        <header className="topbar">
          <button className="menu-button" onClick={() => setMobileOpen(true)} aria-label="Open menu"><Menu size={21} /></button>
          <div className="page-heading"><span>Staylytics</span><strong>{current?.label || 'Overview'}</strong></div>
          <div className="top-actions">
            <button className="notification" aria-label="Notifications"><Bell size={19} /><span /></button>
            <div className="profile"><div className="avatar"><UserRound size={18} /></div><div><strong>Hotel Manager</strong><span>Operations</span></div></div>
          </div>
        </header>
        <div className="content">
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/guest-portal" element={<GuestPortal />} />
            <Route path="/track" element={<TrackComplaint />} />
            <Route path="/complaint-dna" element={<ComplaintDNA />} />
            <Route path="/root-cause" element={<RootCause />} />
            <Route path="/recovery-simulator" element={<RecoverySimulator />} />
            <Route path="/departments" element={<DepartmentPerformance />} />
          </Routes>
        </div>
      </main>
    </div>
  )
}

export default function App() {
  return <BrowserRouter><Layout /></BrowserRouter>
}
