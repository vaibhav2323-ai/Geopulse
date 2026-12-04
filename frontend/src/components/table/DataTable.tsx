import {
  type ColumnDef, type Row, type SortingState, flexRender, getCoreRowModel, getExpandedRowModel, getFilteredRowModel,
  getPaginationRowModel, getSortedRowModel, useReactTable,
} from "@tanstack/react-table";
import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight } from "lucide-react";
import { Fragment, useState } from "react";
import { cn } from "@/lib/utils";

/** Sortable, filterable, paginated table with optional expandable rows (TanStack Table). */
export function DataTable<T>({ data, columns, pageSize = 10, filterPlaceholder = "Filter…", renderExpanded, rowId, selectedId, onRowClick, testId, initialSort }: {
  data: T[]; columns: ColumnDef<T, any>[]; pageSize?: number; filterPlaceholder?: string; renderExpanded?: (row: T) => React.ReactNode;
  rowId?: (row: T) => string; selectedId?: string | null; onRowClick?: (row: T) => void; testId?: string; initialSort?: SortingState;
}) {
  const [sorting, setSorting] = useState<SortingState>(initialSort ?? []);
  const [filter, setFilter] = useState("");
  const table = useReactTable({
    data, columns, state: { sorting, globalFilter: filter }, onSortingChange: setSorting, onGlobalFilterChange: setFilter,
    getCoreRowModel: getCoreRowModel(), getSortedRowModel: getSortedRowModel(), getFilteredRowModel: getFilteredRowModel(),
    getPaginationRowModel: getPaginationRowModel(), getExpandedRowModel: getExpandedRowModel(), getRowCanExpand: () => !!renderExpanded,
    getRowId: rowId ? (r) => rowId(r) : undefined, initialState: { pagination: { pageSize } }, autoResetPageIndex: false,
  });
  const pages = table.getPageCount();
  return (
    <div className="space-y-1.5" data-testid={testId}>
      <input className="tm-field w-full" placeholder={filterPlaceholder} value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Filter table" />
      <div className="overflow-x-auto rounded-sm border border-line">
        <table className="w-full border-collapse text-[11.5px]">
          <thead className="bg-surface-2">
            {table.getHeaderGroups().map((hg) => (
              <tr key={hg.id}>
                {hg.headers.map((h) => (
                  <th key={h.id} className="whitespace-nowrap border-b border-line px-2 py-1.5 text-left font-medium text-fg-muted">
                    {h.isPlaceholder ? null : (
                      <button type="button" className={cn("inline-flex items-center gap-0.5", h.column.getCanSort() && "hover:text-fg")}
                        onClick={h.column.getToggleSortingHandler()} disabled={!h.column.getCanSort()}>
                        {flexRender(h.column.columnDef.header, h.getContext())}
                        {h.column.getIsSorted() === "asc" && <ArrowUp className="size-3" />}
                        {h.column.getIsSorted() === "desc" && <ArrowDown className="size-3" />}
                      </button>
                    )}
                  </th>
                ))}
              </tr>
            ))}
          </thead>
          <tbody>
            {table.getRowModel().rows.map((row: Row<T>) => (
              <RowView key={row.id} row={row} renderExpanded={renderExpanded} selected={selectedId === row.id} onClick={onRowClick} />
            ))}
            {!table.getRowModel().rows.length && (
              <tr><td colSpan={columns.length} className="px-2 py-3 text-center text-fg-dim">No rows</td></tr>
            )}
          </tbody>
        </table>
      </div>
      {pages > 1 && (
        <div className="flex items-center justify-between text-[11px] text-fg-muted">
          <span className="tm-num">{table.getFilteredRowModel().rows.length} rows · page {table.getState().pagination.pageIndex + 1} / {pages}</span>
          <span className="flex gap-1">
            <button type="button" aria-label="Previous page" className="rounded-sm border border-line p-0.5 disabled:opacity-40" disabled={!table.getCanPreviousPage()} onClick={() => table.previousPage()}><ChevronLeft className="size-3.5" /></button>
            <button type="button" aria-label="Next page" className="rounded-sm border border-line p-0.5 disabled:opacity-40" disabled={!table.getCanNextPage()} onClick={() => table.nextPage()}><ChevronRight className="size-3.5" /></button>
          </span>
        </div>
      )}
    </div>
  );
}

function RowView<T>({ row, renderExpanded, selected, onClick }: { row: Row<T>; renderExpanded?: (r: T) => React.ReactNode; selected: boolean; onClick?: (r: T) => void }) {
  return (
    <>
      <tr className={cn("border-b border-line/60 hover:bg-surface-2", selected && "bg-accent/10", (onClick || renderExpanded) && "cursor-pointer")}
        onClick={() => { onClick?.(row.original); if (renderExpanded) row.toggleExpanded(); }}>
        {row.getVisibleCells().map((c) => (
          <td key={c.id} className="whitespace-nowrap px-2 py-1 align-top tm-num">{flexRender(c.column.columnDef.cell, c.getContext())}</td>
        ))}
      </tr>
      {row.getIsExpanded() && renderExpanded && (
        <tr className="bg-surface-2/60"><td colSpan={row.getVisibleCells().length} className="px-2 py-2">{renderExpanded(row.original)}</td></tr>
      )}
    </>
  );
}

/** Key/value dump used in expandable rows and Advanced Details. */
export function MetaGrid({ obj, skip = [] }: { obj: Record<string, unknown>; skip?: string[] }) {
  const entries = Object.entries(obj).filter(([k, v]) => !skip.includes(k) && v !== null && v !== undefined && typeof v !== "object");
  const nested = Object.entries(obj).filter(([k, v]) => !skip.includes(k) && v && typeof v === "object");
  return (
    <div className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-[11px]">
      {entries.map(([k, v]) => (<Fragment key={k}><span className="text-fg-dim">{k}</span><span className="tm-num break-all text-fg">{String(v)}</span></Fragment>))}
      {nested.map(([k, v]) => (<Fragment key={k}><span className="text-fg-dim">{k}</span><span className="tm-num break-all text-fg-muted">{Array.isArray(v) ? (v as unknown[]).map((x) => (typeof x === "object" ? JSON.stringify(x) : String(x))).join(", ") : JSON.stringify(v)}</span></Fragment>))}
    </div>
  );
}
