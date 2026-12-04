import { ChevronLeft, ChevronRight } from "lucide-react";

import { computePaginationRange } from "../utils/managementValidation";

interface PaginationControlsProps {
  total: number;
  page: number;
  pageSize: number;
  onPageChange: (nextPage: number) => void;
  onPageSizeChange: (nextSize: number) => void;
}

export function PaginationControls({
  total,
  page,
  pageSize,
  onPageChange,
  onPageSizeChange
}: PaginationControlsProps) {
  const offset = (page - 1) * pageSize;
  const { currentPage, totalPages, fromItem, toItem } =
    computePaginationRange({ total, limit: pageSize, offset });

  return (
    <div className="mt-4 flex flex-col gap-3 rounded-xl border border-slate-800/80 bg-[#0D1424]/70 px-4 py-3 text-xs text-slate-400 sm:flex-row sm:items-center sm:justify-between">
      <div className="font-mono tabular-nums">
        Showing <span className="text-slate-200">{fromItem}</span>–
        <span className="text-slate-200">{toItem}</span> of{" "}
        <span className="text-slate-200">{total}</span> record(s)
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-2">
          <span>Rows:</span>
          <select
            value={pageSize}
            onChange={(e) => onPageSizeChange(Number(e.target.value))}
            className="rounded-md border border-slate-700 bg-slate-900 px-2 py-1 font-mono text-xs text-slate-200 focus:border-blue-500 focus:outline-none"
          >
            {[10, 25, 50].map((size) => (
              <option key={size} value={size}>
                {size}
              </option>
            ))}
          </select>
        </label>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => onPageChange(Math.max(1, currentPage - 1))}
            disabled={currentPage <= 1}
            aria-label="Previous page"
            className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1 text-slate-200 transition hover:border-blue-500/50 disabled:cursor-not-allowed disabled:opacity-40"
          >
            <ChevronLeft className="h-3.5 w-3.5" />
            <span>Prev</span>
          </button>

          <span className="px-2 font-mono text-slate-300 tabular-nums">
            Page {currentPage} / {totalPages}
          </span>

          <button
            type="button"
            onClick={() =>
              onPageChange(Math.min(totalPages, currentPage + 1))
            }
            disabled={currentPage >= totalPages}
            aria-label="Next page"
            className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1 text-slate-200 transition hover:border-blue-500/50 disabled:cursor-not-allowed disabled:opacity-40"
          >
            <span>Next</span>
            <ChevronRight className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
}
