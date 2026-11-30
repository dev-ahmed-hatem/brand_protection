/* What a form action does when it finishes, in one place.
 *
 * Every mutation in this product is a plain `<form action={…}>` posting to a
 * server action — no client state, no fetch in a click handler, and so it
 * still works with scripting off. That shape needs three small decisions
 * made identically everywhere, because the screen reading the result and the
 * action writing it have to agree:
 *
 *   · the locale travels in a hidden field, since an action has no route
 *     params to read it from;
 *   · a failure comes back as a redirect carrying `?error=&m=&mAr=`, so the
 *     resulting view is linkable, survives a reload and needs no client
 *     state to hold the message;
 *   · the page to return to travels in a hidden field too, and is checked
 *     against an allowlist rather than trusted, because a `return` taken as
 *     given is an open redirect waiting to happen.
 *
 * `auth.ts` predates this and keeps its own copies: its steps mint session
 * cookies and redirect between sign-in screens, which is a different set of
 * destinations and a different set of failures. Everything authenticated
 * reads from here.
 *
 * This file is deliberately NOT a `"use server"` module. Those may only
 * export async functions, and these are synchronous helpers that the action
 * modules import.
 */

import { ApiError } from "./api";
import { DEFAULT_LOCALE, isLocale, type Locale } from "@/i18n";

/** The locale the form was submitted from. */
export function localeOf(form: FormData): Locale {
  const value = String(form.get("locale") ?? "");
  return isLocale(value) ? value : DEFAULT_LOCALE;
}

/** Query keys this convention owns. Stripped from a returned-to URL so a
 *  stale panel, a previous refusal or a previous *outcome* is not carried
 *  back into the next one.
 *
 *  `ran`, `recap`, `created`, `recomputed`, `bulk` and `job` are outcomes:
 *  the id of the scan run a trigger just created, the counts a re-capture
 *  pass reported, the id of a record that was just added, how many playbooks
 *  a recomputation touched, how a bulk action divided, and the export job a
 *  press queued. Each is written by an action onto its own destination, so a
 *  `return` that still carried the last one would append a second copy of the
 *  key and the page would read whichever came first — the stale one.
 *
 *  `sel` is deliberately *not* here. A selection is the view rather than an
 *  outcome, and every control on the case queue has to preserve it; the one
 *  action that replaces it — a bulk press, which leaves the refused cases
 *  selected — rewrites it itself. */
const OWNED = [
  "error",
  "m",
  "mAr",
  "act",
  "id",
  "ran",
  "recap",
  "created",
  "recomputed",
  "bulk",
  "job",
  "do",
];

/**
 * Where to go back to, refusing anything that is not an expected page.
 *
 * `allowed` is a list of path prefixes: a value matches when it is one of
 * them exactly, or sits beneath one. Prefixes rather than exact paths
 * because most of these destinations carry an id — the case screen is
 * `/en/console/cases/<id>`, and there is no list of ids to check against.
 *
 * Same-origin is necessary but not sufficient: `//evil.example` is a
 * protocol-relative URL that a browser reads as another host, so it is
 * rejected before the prefix check rather than by it.
 *
 * The query survives, because on the tables it is the view: approving one of
 * forty rows and landing back on an unfiltered, unsorted, first page of the
 * list means finding your place again every time. The fragment does not, and
 * neither do the keys above — those belong to this convention, and carrying a
 * previous failure's `?error=` forward would show it again after a success.
 */
export function safeBack(
  value: unknown,
  allowed: readonly string[],
  fallback: string,
): string {
  if (typeof value !== "string" || !value.startsWith("/")) return fallback;
  if (value.startsWith("//") || value.startsWith("/\\")) return fallback;

  const [withoutHash] = value.split("#");
  const [path, search = ""] = splitOnce(withoutHash, "?");

  const ok = allowed.some(
    (prefix) => path === prefix || path.startsWith(`${prefix}/`),
  );
  if (!ok) return fallback;

  const params = new URLSearchParams(search);
  for (const key of OWNED) params.delete(key);
  const rendered = params.toString();

  return rendered ? `${path}?${rendered}` : path;
}

function splitOnce(value: string, separator: string): [string, string?] {
  const at = value.indexOf(separator);
  return at === -1 ? [value] : [value.slice(0, at), value.slice(at + 1)];
}

/**
 * The destination for a failed action, carrying the backend's own wording.
 *
 * Both languages travel, rather than the one the form was submitted in: the
 * message is rendered by a server component that already knows the locale,
 * and sending both means the same link shows the right text if it is opened
 * in the other language. The backend's message is more specific than
 * anything this layer could invent — "a case cannot move from new to
 * resolved_removed" rather than "something went wrong".
 *
 * `extra` is appended raw, for the `&act=…` that keeps an action panel open
 * so the error appears next to the control that produced it.
 */
export function failure(to: string, error: unknown, extra = ""): string {
  const api = error instanceof ApiError ? error : null;
  const query = new URLSearchParams({
    error: api?.code ?? "error",
    m: api?.message ?? "",
    mAr: api?.messageAr ?? "",
  });
  /* `to` may already carry the table's filter and sort state, which the
     allowlist deliberately preserved. */
  return `${to}${to.includes("?") ? "&" : "?"}${query.toString()}${extra}`;
}

/**
 * The destination for an action this layer refused itself.
 *
 * Almost every refusal belongs to the server, and `failure` carries its
 * wording. A few do not: confirming a new password twice is a defence
 * against a typo in a field nobody can read back, and the backend has no
 * opinion about it because it only ever receives one copy. Rather than
 * invent an error shape for those, they travel as the same three keys the
 * screens already know how to render — so a local refusal and a server one
 * look identical where they are read, which is the point.
 *
 * The code is `refused` rather than `error` so the two are still
 * distinguishable in a log or a shared link.
 */
export function refuse(
  to: string,
  message: string,
  messageAr: string,
  extra = "",
): string {
  const query = new URLSearchParams({ error: "refused", m: message, mAr: messageAr });
  return `${to}${to.includes("?") ? "&" : "?"}${query.toString()}${extra}`;
}

/**
 * The same path, viewed in another language.
 *
 * Every route in this app is `/<locale>/…`, so switching the language a
 * screen is rendered in means rewriting the first segment and nothing else.
 * Used after a profile save that changed the stored language preference:
 * leaving the user on the English page having just chosen Arabic looks like
 * the save did not take.
 *
 * Only the leading segment is touched, and only when it is a locale we
 * recognise — a path that does not start with one is returned unchanged
 * rather than guessed at.
 */
export function swapLocale(path: string, locale: Locale): string {
  const [first, ...rest] = path.replace(/^\//, "").split("/");
  if (!isLocale(first)) return path;
  return `/${[locale, ...rest].join("/")}`;
}

/** The `?error=&m=&mAr=` a failed action left behind, as one string to show.
 *
 *  Returns undefined when the page was not reached from a failure, so a
 *  caller can pass it straight to a component that takes an optional
 *  message. */
export function errorMessage(
  locale: Locale,
  params: { error?: string; m?: string; mAr?: string },
  fallback: string,
): string | undefined {
  if (!params.error) return undefined;
  const preferred = locale === "ar" ? params.mAr || params.m : params.m;
  return preferred || fallback;
}
