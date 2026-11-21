/* ─────────────────────────────────────────────────────────────────────────
 * Table state in the URL.
 *
 * Sorting, paging, page size and filters all live in the query string
 * rather than in client state. Three reasons, in order of importance:
 *
 *  1. A view is shareable. "All critical cases awaiting approval, oldest
 *     first" is a link an analyst can paste into a message.
 *  2. The table needs no JavaScript. Sorting and paging are anchors, which
 *     means no hydration cost and no client-side sort of a large array —
 *     the work happens once on the server.
 *  3. Back and forward behave the way users expect.
 *
 * This module is the single place that reads and writes those parameters,
 * so every table agrees on the parameter names and the clamping rules.
 * ───────────────────────────────────────────────────────────────────────── */

export const PAGE_SIZES = [10, 25, 50] as const;
export const DEFAULT_PAGE_SIZE = 25;

export type SortDir = "asc" | "desc";

/** Raw search params as Next hands them to a page. */
export type RawParams = Record<string, string | string[] | undefined>;

function one(v: string | string[] | undefined): string | undefined {
  return Array.isArray(v) ? v[0] : v;
}

export interface TableState {
  page: number;
  size: number;
  sort?: string;
  dir: SortDir;
  /** Free-text query. */
  q?: string;
  /** Multi-select filters, parsed from comma-separated values. */
  lists: Record<string, string[]>;
}

/**
 * Parse and clamp table state. Everything is defensive: a hand-edited URL
 * with `?page=-4&size=9999` must not break a render or let someone request
 * an unbounded page size.
 */
export function readTableState(
  params: RawParams,
  opts: { defaultSort?: string; defaultDir?: SortDir; listKeys?: string[] } = {},
): TableState {
  const rawPage = Number.parseInt(one(params.page) ?? "1", 10);
  const rawSize = Number.parseInt(one(params.size) ?? String(DEFAULT_PAGE_SIZE), 10);
  const dir = one(params.dir) === "asc" ? "asc" : opts.defaultDir ?? "desc";

  const lists: Record<string, string[]> = {};
  for (const key of opts.listKeys ?? []) {
    const raw = one(params[key]);
    lists[key] = raw ? raw.split(",").filter(Boolean) : [];
  }

  return {
    page: Number.isFinite(rawPage) && rawPage > 0 ? rawPage : 1,
    // Only the offered sizes are accepted; anything else falls back.
    size: (PAGE_SIZES as readonly number[]).includes(rawSize) ? rawSize : DEFAULT_PAGE_SIZE,
    sort: one(params.sort) ?? opts.defaultSort,
    dir,
    q: one(params.q)?.trim() || undefined,
    lists,
  };
}

/**
 * Build an href preserving the current params with a patch applied.
 * A `null` value removes the parameter; values equal to the default are
 * removed too, so the common URL stays clean.
 */
export function makeHref(
  base: string,
  params: RawParams,
  patch: Record<string, string | number | null | undefined>,
): string {
  const qs = new URLSearchParams();

  for (const [k, v] of Object.entries(params)) {
    const val = one(v);
    if (val) qs.set(k, val);
  }
  for (const [k, v] of Object.entries(patch)) {
    if (v === null || v === undefined || v === "") qs.delete(k);
    else qs.set(k, String(v));
  }

  // Drop noise so a default view has a bare URL.
  if (qs.get("page") === "1") qs.delete("page");
  if (qs.get("size") === String(DEFAULT_PAGE_SIZE)) qs.delete("size");

  const s = qs.toString();
  return s ? `${base}?${s}` : base;
}

/** Toggle one value inside a comma-separated list parameter. */
export function toggleInList(current: string[], value: string): string | null {
  const next = current.includes(value)
    ? current.filter((v) => v !== value)
    : [...current, value];
  return next.length ? next.join(",") : null;
}

/** Slice a sorted array to the requested page, clamping past-the-end. */
export function paginate<T>(rows: T[], state: TableState): { rows: T[]; page: number; total: number } {
  const total = rows.length;
  const pageCount = Math.max(1, Math.ceil(total / state.size));
  // A filter change can leave `page` beyond the end; clamp rather than
  // render an empty table the user cannot explain.
  const page = Math.min(state.page, pageCount);
  const start = (page - 1) * state.size;
  return { rows: rows.slice(start, start + state.size), page, total };
}

/**
 * Comparator factory. `accessors` maps a sort key to a value getter;
 * strings compare with `localeCompare`, everything else with `<`.
 */
export function sortRows<T>(
  rows: T[],
  state: TableState,
  accessors: Record<string, (row: T) => string | number>,
): T[] {
  const get = state.sort ? accessors[state.sort] : undefined;
  if (!get) return rows;
  const sign = state.dir === "asc" ? 1 : -1;
  // Copy first: the caller's array is often a module-level fixture.
  return [...rows].sort((a, b) => {
    const av = get(a);
    const bv = get(b);
    if (typeof av === "string" || typeof bv === "string") {
      return sign * String(av).localeCompare(String(bv), "en");
    }
    return sign * (Number(av) - Number(bv));
  });
}
