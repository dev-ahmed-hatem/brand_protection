"use server";

/* Starting collection work by hand.
 *
 * Two triggers, and they are the only two: everything else in the detection
 * module is the scheduler's (`detection/feeds/{feed}/ingest`,
 * `escalations/expire-due`, `notifications/poll`). A scan is the search for
 * *new* subjects; a re-capture refreshes the evidence on subjects already
 * open. Both belong to one client, both spend that client's feed and capture
 * budget, and neither has a cross-tenant form — see the note on the screen.
 *
 * Three things shape what is here.
 *
 *   · **A manual scan runs inline.** The operator who pressed the button is
 *     waiting for the result, so the request does not return until the pass
 *     is done. That is why the panel asks for a permutation cap at all: the
 *     scheduled pass uses the configured cap (3,000 per asset) on a worker
 *     nobody is watching, and the same number here would hold the request
 *     open for minutes. The server bounds it and says why.
 *
 *   · **The outcome of a scan is a run id, and the run id is a link.** The
 *     action redirects carrying `?ran=…`; the page reads that run back from
 *     the API and renders what it did, rejections included. So the result
 *     survives a reload, can be sent to a colleague, and is re-read rather
 *     than restated — the same reasoning that makes a scoring simulation a
 *     URL instead of a toast.
 *
 *   · **The outcome of a re-capture is three numbers with nowhere to live.**
 *     It writes evidence objects, not a run row, so there is no id to link
 *     to. The counts travel in `?recap=…` and are rendered as a past-tense
 *     sentence about the press that produced them. `safeBack` strips both
 *     keys from a returned-to URL, so neither outcome is ever carried into
 *     the next action.
 *
 * `asset.configure` is re-checked on both calls, and both refuse while a
 * scheduled pass holds the tenant's lock — two passes over one client do not
 * duplicate cases, they count one detection twice on every case both of them
 * see. The screen draws the reason rather than the control where a viewer
 * holds `operations.view` and not `asset.configure` (FR-RBAC-02).
 */

import { redirect } from "next/navigation";
import { post } from "./api";
import { failure, localeOf, refuse, safeBack } from "./formResult";

/** Where a detection trigger may return the viewer to.
 *
 *  Two screens. Operations is the fleet view — every client's queue in one
 *  table — and the tenant screen is the single-client one, where the assets a
 *  scan actually sweeps are listed and edited. Pressing a trigger there and
 *  landing on a different page would lose the context the press was made in,
 *  so that subtree is a destination in its own right rather than redirected
 *  through operations.
 *
 *  The query survives the round trip because on operations it carries the
 *  table's own state, and `safeBack` drops this convention's keys — including
 *  the `ran` and `recap` of a previous press. The fallback stays operations:
 *  a post with no `return` at all is malformed rather than a choice, and
 *  operations is the screen that always exists. */
function returnTo(locale: string, form: FormData): string {
  return safeBack(
    form.get("return"),
    [`/${locale}/console/operations`, `/${locale}/console/admin`],
    `/${locale}/console/operations`,
  );
}

const text = (form: FormData, field: string) => String(form.get(field) ?? "").trim();

/** Append to a URL that may already carry the table's filters. */
function withQuery(to: string, query: string): string {
  return `${to}${to.includes("?") ? "&" : "?"}${query}`;
}

interface ScanResponse {
  run: { id: string };
}

/**
 * Scan one client now (FR-SCH-07, trigger `manual`).
 *
 * The cap is posted as the string it was chosen as rather than through
 * `Number()`: `Number("")` is 0, and 0 is the one value the endpoint used to
 * read as "no cap given" and answer by running the full configured cap
 * inline. As a string it reaches the schema, which coerces an integer and
 * refuses anything else by name — and the bound is then the server's, in its
 * own words.
 *
 * `assetIds` is omitted entirely rather than sent empty when the whole client
 * is being scanned. An empty list and an absent one mean the same thing to
 * the endpoint, but only one of them says it.
 */
export async function runScanAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const back = returnTo(locale, form);
  const tenantId = text(form, "tenantId");
  const assetId = text(form, "assetId");
  const panel = `&act=scan&id=${encodeURIComponent(tenantId)}`;

  if (!tenantId) {
    redirect(
      refuse(
        back,
        "No client was named for this scan.",
        "لم يُحدَّد العميل المطلوب فحصه.",
      ),
    );
  }

  /* The one refusal this layer owns. The endpoint reads an absent cap as "use
     the configured one", which is right for the scheduled path and for a
     machine client, and wrong for anything that came from a browser: it would
     run 3,000 permutations per asset inline on a request someone is waiting
     on. The panel always sends a cap, so an absent one is a malformed post
     rather than a choice, and it is refused here instead of being quietly
     given a number this layer invented. */
  const cap = text(form, "cap");
  if (!cap) {
    redirect(
      refuse(
        back,
        "A manual scan has to say how many permutations to generate per asset.",
        "يجب أن يحدّد الفحص اليدوي عدد التباديل المطلوب توليدها لكل أصل.",
        panel,
      ),
    );
  }

  let result: ScanResponse;
  try {
    result = await post<ScanResponse>(
      "/detection/scans",
      {
        permutationCap: cap,
        ...(assetId ? { assetIds: [assetId] } : {}),
      },
      { tenant: tenantId },
    );
  } catch (error) {
    redirect(failure(back, error, panel));
  }

  redirect(withQuery(back, `ran=${encodeURIComponent(result.run.id)}`));
}

interface RecaptureResponse {
  considered: number;
  recaptured: number;
  retained: number;
}

/**
 * Re-capture this client's open cases (FR-CAP-07).
 *
 * Takes nothing but the client. The schedule — every six hours for a week,
 * then daily — and the threshold a capture has to clear to be *kept* are both
 * the server's, and neither is a per-press choice: a capture retained because
 * somebody loosened a threshold by hand is evidence nobody can rely on.
 *
 * So the only thing this decides is *now*, and the three counts it comes back
 * with are the whole answer: how many open cases were in scope, how many were
 * due a capture, and how many of those captures were different enough from
 * the last one to be stored.
 */
export async function recaptureAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const back = returnTo(locale, form);
  const tenantId = text(form, "tenantId");
  const panel = `&act=recapture&id=${encodeURIComponent(tenantId)}`;

  if (!tenantId) {
    redirect(
      refuse(
        back,
        "No client was named for this re-capture.",
        "لم يُحدَّد العميل المطلوب تحديث التقاطه.",
      ),
    );
  }

  let result: RecaptureResponse;
  try {
    result = await post<RecaptureResponse>("/detection/recapture", {}, { tenant: tenantId });
  } catch (error) {
    redirect(failure(back, error, panel));
  }

  /* Three integers in one key rather than three keys. They are one answer and
     are read back together; separately they could arrive partially and the
     page would have to decide what half an outcome means. */
  redirect(
    withQuery(
      back,
      `recap=${result.considered}.${result.recaptured}.${result.retained}`,
    ),
  );
}


interface SocialScanResponse {
  runId: string;
}

/**
 * Sweep one client's social platforms, app stores and marketplaces now.
 *
 * The same shape as `runScanAction` and a different budget, which is the one
 * thing worth knowing before pressing it. A domain scan is bounded by *time*:
 * the pass runs inline and 500 permutations is eight minutes of RDAP. This is
 * bounded by *quota*: a YouTube key allows a hundred searches a day and
 * Google Programmable Search a hundred queries, so a cap here is spending
 * tomorrow's monitoring as well as today's. That is why the ceiling is 60
 * rather than 500, and why the server says so in its own words.
 *
 * `platforms` is omitted rather than sent empty when every platform is wanted,
 * because an empty list reaches the server as "these zero platforms" where an
 * absent one reaches it as "whichever ones you can actually reach" — and the
 * second is read from the capability matrix (FR-SOC-08), not from the enum.
 */
export async function runSocialScanAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const back = returnTo(locale, form);
  const tenantId = text(form, "tenantId");
  const assetId = text(form, "assetId");
  const platform = text(form, "platform");
  const panel = `&act=social&id=${encodeURIComponent(tenantId)}`;

  if (!tenantId) {
    redirect(
      refuse(
        back,
        "No client was named for this scan.",
        "لم يُحدَّد العميل المطلوب فحصه.",
      ),
    );
  }

  /* The same refusal the domain scan owns, for the same reason: an absent cap
     reaches the endpoint as "use the configured one", which is right for the
     scheduled path and wrong for a request somebody is waiting on. The panel
     always sends one, so an absent cap is a malformed post rather than a
     choice. */
  const cap = text(form, "handleCap");
  if (!cap) {
    redirect(
      refuse(
        back,
        "A manual social scan has to say how many handles to generate per brand term.",
        "يجب أن يحدّد فحص المنصات اليدوي عدد المعرّفات المطلوب توليدها لكل مصطلح.",
        panel,
      ),
    );
  }

  let result: SocialScanResponse;
  try {
    result = await post<SocialScanResponse>(
      "/detection/social-scans",
      {
        handleCap: cap,
        ...(assetId ? { assetIds: [assetId] } : {}),
        ...(platform ? { platforms: [platform] } : {}),
      },
      { tenant: tenantId },
    );
  } catch (error) {
    redirect(failure(back, error, panel));
  }

  redirect(withQuery(back, `ran=${encodeURIComponent(result.runId)}`));
}
