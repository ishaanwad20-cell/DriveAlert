interface BrandMarkProps {
  collapsed?: boolean;
}

export function BrandMark({ collapsed = false }: BrandMarkProps) {
  return (
    <div className="flex items-center gap-3 overflow-hidden">
      <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-blue-500/35 bg-gradient-to-br from-blue-500/20 to-cyan-500/15 shadow-inner shadow-blue-500/10">
        <svg
          width="20"
          height="20"
          viewBox="0 0 24 24"
          fill="none"
          aria-hidden="true"
          className="text-cyan-400"
        >
          <path
            d="M12 2.5L4.5 5.8V11.6C4.5 16.5 7.7 20.9 12 22C16.3 20.9 19.5 16.5 19.5 11.6V5.8L12 2.5Z"
            stroke="currentColor"
            strokeWidth="1.75"
            strokeLinejoin="round"
          />
          <path
            d="M7.5 12.2H9.6L11 9.3L13 14.7L14.4 12.2H16.5"
            stroke="#60A5FA"
            strokeWidth="1.75"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </div>

      {!collapsed && (
        <div className="min-w-0 leading-tight">
          <div className="flex items-center gap-1.5">
            <span className="text-sm font-semibold tracking-tight text-slate-100">
              DriveAlert
            </span>
            <span className="rounded border border-cyan-500/30 bg-cyan-500/10 px-1.5 py-0.5 font-mono text-[10px] font-medium uppercase tracking-wider text-cyan-300">
              FleetOS
            </span>
          </div>
          <p className="truncate text-[11px] text-slate-400">
            Operations Control
          </p>
        </div>
      )}
    </div>
  );
}
