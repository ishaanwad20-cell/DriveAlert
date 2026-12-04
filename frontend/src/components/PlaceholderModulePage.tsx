import type { LucideIcon } from "lucide-react";
import { Layers } from "lucide-react";

import { PageHeader } from "./PageHeader";

interface PlaceholderModulePageProps {
  title: string;
  description: string;
  targetModule: string;
  icon: LucideIcon;
  plannedCapabilities: string[];
  backendContractNotes: string[];
}

export function PlaceholderModulePage({
  title,
  description,
  targetModule,
  icon: Icon,
  plannedCapabilities,
  backendContractNotes
}: PlaceholderModulePageProps) {
  return (
    <div>
      <PageHeader
        title={title}
        description={description}
        sourceLabel="MODULE SHELL"
      />

      <div className="grid gap-5 lg:grid-cols-3">
        <div className="panel-surface rounded-xl p-6 lg:col-span-2">
          <div className="flex items-start gap-4">
            <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-blue-500/30 bg-blue-500/10 text-blue-400">
              <Icon className="h-5 w-5" />
            </div>
            <div>
              <span className="inline-flex items-center gap-1.5 rounded border border-slate-700 bg-slate-800/80 px-2 py-0.5 font-mono text-[11px] text-slate-300">
                <Layers className="h-3 w-3 text-cyan-400" />
                Scheduled for {targetModule}
              </span>
              <h2 className="mt-2.5 text-base font-semibold text-slate-100">
                Planned Operational Scope
              </h2>
              <p className="mt-1 text-sm text-slate-400">
                This route shell reserves navigation, layout structure, and
                Module 9 service alignment without prematurely implementing
                downstream workflows.
              </p>
            </div>
          </div>

          <ul className="mt-6 grid gap-2.5 sm:grid-cols-2">
            {plannedCapabilities.map((item) => (
              <li
                key={item}
                className="flex items-start gap-2.5 rounded-lg border border-slate-800/80 bg-slate-900/50 px-3.5 py-2.5 text-xs text-slate-300"
              >
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-cyan-400" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </div>

        <div className="panel-surface rounded-xl p-6">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Backend Contract Foundation
          </h3>
          <div className="mt-4 space-y-2.5">
            {backendContractNotes.map((note) => (
              <div
                key={note}
                className="rounded-lg border border-slate-800/80 bg-slate-900/60 px-3 py-2 font-mono text-xs text-slate-300"
              >
                {note}
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
