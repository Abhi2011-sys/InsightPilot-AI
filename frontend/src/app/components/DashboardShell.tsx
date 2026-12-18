"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { AnalyticsFilterProvider } from "./AnalyticsFilterContext";

const links = [
  { label: "Overview", href: "/", icon: "◫" },
  { label: "Datasets", href: "/datasets", icon: "▤" },
  { label: "Analytics", href: "/#analytics", icon: "⌁" },
  { label: "Business Insights", href: "/insights", icon: "✧" },
  { label: "Products", icon: "◇" },
  { label: "AI Analyst", icon: "✳" },
  { label: "Forecast", icon: "↗" },
  { label: "Reports", icon: "▧" },
  { label: "Settings", icon: "⚙" },
];

export default function DashboardShell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  return <div className={`app-shell ${collapsed ? "nav-collapsed" : ""} ${mobileOpen ? "nav-mobile-open" : ""}`}>
    <aside className="sidebar">
      <Link className="sidebar-brand" href="/" aria-label="InsightPilot overview"><span className="brand-glyph">i</span><span className="brand-copy">insight<span>pilot</span><small>BUSINESS INTELLIGENCE</small></span></Link>
      <div className="workspace-label">WORKSPACE</div>
      <nav className="side-nav" aria-label="Main navigation">
        {links.map((item) => item.href ? <Link key={item.label} href={item.href} onClick={() => setMobileOpen(false)} className={`nav-link ${path === item.href || (item.label === "Analytics" && path === "/") || (item.label === "Datasets" && path.startsWith("/datasets")) ? "nav-active" : ""}`} title={collapsed ? item.label : undefined}>
          <span className="nav-icon">{item.icon}</span><span className="nav-label">{item.label}</span>
        </Link> : <div key={item.label} className="nav-link nav-disabled" title={`${item.label} coming soon`} aria-disabled="true"><span className="nav-icon">{item.icon}</span><span className="nav-label">{item.label}</span><span className="soon-badge">SOON</span></div>)}
      </nav>
      <div className="sidebar-bottom"><span className="local-indicator"/><span className="nav-label">Local workspace</span><button onClick={() => setCollapsed(!collapsed)} aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} title={collapsed ? "Expand sidebar" : "Collapse sidebar"}>{collapsed ? "›" : "‹"}</button></div>
    </aside>
    <div className="shell-content">
      <header className="workspace-topbar"><button className="mobile-menu" onClick={() => setMobileOpen(!mobileOpen)} aria-label="Toggle navigation">☰</button><div className="crumb">INSIGHTPILOT <span>/</span> {path.startsWith("/datasets") ? "DATASETS" : path.startsWith("/insights") ? "BUSINESS INSIGHTS" : "OVERVIEW"}</div><div className="topbar-state"><span className="local-indicator"/> Local workspace</div></header>
      <div className="shell-page"><AnalyticsFilterProvider>{children}</AnalyticsFilterProvider></div>
    </div>
  </div>;
}
