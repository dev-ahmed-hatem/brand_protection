import type { ReactNode } from "react";
import {
  EmptyState,
  Pagination,
  SortableTH,
  TD,
  TH,
  TR,
  TableWrap,
} from "./primitives";
import type { SortDir, TableState } from "@/lib/tableState";

/* ─────────────────────────────────────────────────────────────────────────
 * DataTable.
 *
 * One table component for every list in the app, so sorting, paging, empty
 * states and alignment behave identically everywhere instead of being
 * re-implemented per screen.
 *
 * This is a SERVER component on purpose. Column `cell` functions are passed
 * straight through, which is only legal because no client boundary is
 * crossed — and it means the whole table, including its sort links and
 * pagination, ships as static HTML with no hydration cost.
 * ───────────────────────────────────────────────────────────────────────── */

export interface Column<T> {
  /** Also the sort key when `sortable` is set. */
  key: string;
  label: ReactNode;
  /** For a column whose visible header is deliberately blank - a select
   *  box, a row of actions. The name is rendered for screen readers, so
   *  the column is still addressable and the header is not empty. */
  srLabel?: string;
  cell: (row: T) => ReactNode;
  sortable?: boolean;
  align?: "start" | "end" | "center";
  width?: string;
  /** Hide below the given breakpoint, to keep narrow screens readable. */
  hideBelow?: "sm" | "md" | "lg";
}

export interface DataTableLabels {
  showing: string;
  of: string;
  results: string;
  perPage: string;
  prev: string;
  next: string;
  page: string;
  noResults: string;
  noResultsHint?: string;
}

const HIDE: Record<string, string> = {
  sm: "hidden sm:table-cell",
  md: "hidden md:table-cell",
  lg: "hidden lg:table-cell",
};

export function DataTable<T>({
  rows,
  columns,
  state,
  page,
  total,
  href,
  labels,
  rowKey,
  emptyAction,
  minWidth,
}: {
  /** Already filtered, sorted and sliced by the caller. */
  rows: T[];
  columns: Array<Column<T>>;
  state: TableState;
  page: number;
  total: number;
  /** Builds an href with the given params patched onto the current URL. */
  href: (patch: Record<string, string | number | null | undefined>) => string;
  labels: DataTableLabels;
  rowKey: (row: T) => string;
  emptyAction?: ReactNode;
  minWidth?: string;
}) {
  if (!rows.length) {
    return (
      <EmptyState title={labels.noResults} hint={labels.noResultsHint} action={emptyAction} />
    );
  }

  const sortHref = (key: string, dir: SortDir) => href({ sort: key, dir, page: null });

  return (
    <>
      <TableWrap minWidth={minWidth}>
        <thead>
          <tr>
            {columns.map((c) =>
              c.sortable ? (
                <SortableTH
                  key={c.key}
                  sortKey={c.key}
                  activeKey={state.sort}
                  activeDir={state.dir}
                  hrefFor={sortHref}
                  align={c.align}
                  width={c.width}
                  // Load-bearing: without this a sortable column honoured
                  // `hideBelow` in its BODY cells but not in its header, so
                  // on a narrow screen the head row had one more cell than
                  // every row beneath it and the whole table shifted out of
                  // alignment by a column.
                  className={c.hideBelow ? HIDE[c.hideBelow] : undefined}
                >
                  {c.label}
                </SortableTH>
              ) : (
                <TH
                  key={c.key}
                  align={c.align}
                  width={c.width}
                  className={c.hideBelow ? HIDE[c.hideBelow] : undefined}
                >
                  {c.label || (c.srLabel ? <span className="sr-only">{c.srLabel}</span> : null)}
                </TH>
              ),
            )}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <TR key={rowKey(row)}>
              {columns.map((c) => (
                <TD
                  key={c.key}
                  align={c.align}
                  className={c.hideBelow ? HIDE[c.hideBelow] : undefined}
                >
                  {c.cell(row)}
                </TD>
              ))}
            </TR>
          ))}
        </tbody>
      </TableWrap>

      <Pagination
        page={page}
        pageSize={state.size}
        total={total}
        hrefFor={href}
        labels={labels}
      />
    </>
  );
}

/** Builds the label bundle from a translator, so pages do not repeat it. */
export function tableLabels(t: (k: string) => string): DataTableLabels {
  return {
    showing: t("common.showing"),
    of: t("common.of"),
    results: t("common.results"),
    perPage: t("common.perPage"),
    prev: t("common.prev"),
    next: t("common.next"),
    page: t("common.page"),
    noResults: t("common.noResults"),
    noResultsHint: t("common.noResultsHint"),
  };
}
