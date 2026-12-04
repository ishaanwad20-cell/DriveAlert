import {
  Activity,
  AlertTriangle,
  BarChart3,
  CalendarClock,
  Camera,
  ChevronLeft,
  ChevronRight,
  Cpu,
  LayoutDashboard,
  Route as RouteIcon,
  Settings,
  ShieldCheck,
  Users,
  X
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { NavLink } from "react-router-dom";

import { BrandMark } from "./BrandMark";

export interface NavItemConfig {
  label: string;
  path: string;
  icon: LucideIcon;
  badge?: string;
}

export const FLEET_NAV_ITEMS: NavItemConfig[] = [
  { label: "Overview", path: "/overview", icon: LayoutDashboard },
  { label: "Drivers", path: "/drivers", icon: Users },
  { label: "Devices", path: "/devices", icon: Cpu },
  { label: "Live Monitoring", path: "/monitoring", icon: Activity },
  { label: "Fatigue Events", path: "/events", icon: AlertTriangle },
  { label: "Shift Management", path: "/shifts", icon: CalendarClock, badge: "11" },
  { label: "Smart Dispatch", path: "/dispatch", icon: RouteIcon, badge: "11" },
  { label: "Analytics", path: "/analytics", icon: BarChart3, badge: "10.4" },
  { label: "Settings", path: "/settings", icon: Settings },
  { label: "Driver Console", path: "/driver-console", icon: Camera, badge: "Driver" }
];

interface SidebarProps {
  collapsed: boolean;
  onToggleCollapse: () => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

export function Sidebar({
  collapsed,
  onToggleCollapse,
  mobileOpen,
  onCloseMobile
}: SidebarProps) {
  const navContent = (isMobile: boolean) => (
    <div className="flex h-full flex-col justify-between bg-[#090F1C] border-r border-slate-800/80">
      <div>
        <div className="flex h-16 items-center justify-between border-b border-slate-800/80 px-4">
          <BrandMark collapsed={!isMobile && collapsed} />

          {isMobile ? (
            <button
              type="button"
              onClick={onCloseMobile}
              aria-label="Close navigation menu"
              className="rounded-lg p-1.5 text-slate-400 transition hover:bg-slate-800 hover:text-slate-100"
            >
              <X className="h-5 w-5" />
            </button>
          ) : (
            <button
              type="button"
              onClick={onToggleCollapse}
              aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
              className="hidden rounded-lg border border-slate-800 bg-slate-900/70 p-1.5 text-slate-400 transition hover:border-blue-500/40 hover:text-slate-100 lg:inline-flex"
            >
              {collapsed ? (
                <ChevronRight className="h-4 w-4" />
              ) : (
                <ChevronLeft className="h-4 w-4" />
              )}
            </button>
          )}
        </div>

        <nav
          aria-label="Primary Fleet Navigation"
          className="space-y-1 px-2.5 py-4"
        >
          {FLEET_NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.path}
                to={item.path}
                onClick={isMobile ? onCloseMobile : undefined}
                title={!isMobile && collapsed ? item.label : undefined}
                className={({ isActive }) =>
                  `group flex items-center justify-between rounded-lg px-3 py-2.5 text-sm font-medium transition-colors ${
                    isActive
                      ? "border border-blue-500/30 bg-gradient-to-r from-blue-500/15 to-cyan-500/10 text-slate-100 shadow-sm"
                      : "border border-transparent text-slate-400 hover:bg-slate-800/50 hover:text-slate-100"
                  }`
                }
              >
                {({ isActive }) => (
                  <>
                    <span className="flex min-w-0 items-center gap-3">
                      <Icon
                        className={`h-4 w-4 shrink-0 ${
                          isActive
                            ? "text-cyan-400"
                            : "text-slate-400 group-hover:text-slate-200"
                        }`}
                      />
                      {(!collapsed || isMobile) && (
                        <span className="truncate">{item.label}</span>
                      )}
                    </span>

                    {(!collapsed || isMobile) && item.badge && (
                      <span className="ml-2 rounded border border-slate-700/70 bg-slate-900/70 px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
                        M{item.badge}
                      </span>
                    )}
                  </>
                )}
              </NavLink>
            );
          })}
        </nav>
      </div>

      <div className="border-t border-slate-800/80 p-3">
        <div
          className={`flex items-center gap-3 rounded-lg border border-slate-800/80 bg-slate-900/50 p-2.5 ${
            !isMobile && collapsed ? "justify-center" : ""
          }`}
        >
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-blue-500/30 bg-blue-500/15 text-xs font-semibold text-blue-300">
            FM
          </div>
          {(isMobile || !collapsed) && (
            <div className="min-w-0 flex-1">
              <p className="truncate text-xs font-semibold text-slate-200">
                Fleet Dispatcher
              </p>
              <div className="flex items-center gap-1 text-[11px] text-slate-400">
                <ShieldCheck className="h-3 w-3 text-cyan-400" />
                <span className="truncate">Manager Console</span>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );

  return (
    <>
      {/* Desktop persistent sidebar */}
      <aside
        className={`hidden shrink-0 transition-all duration-200 lg:block ${
          collapsed ? "w-[76px]" : "w-64"
        }`}
      >
        <div className="sticky top-0 h-screen">{navContent(false)}</div>
      </aside>

      {/* Mobile slide-over navigation */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-black/70 backdrop-blur-sm"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <aside className="relative z-10 h-full w-72 max-w-[85vw]">
            {navContent(true)}
          </aside>
        </div>
      )}
    </>
  );
}
