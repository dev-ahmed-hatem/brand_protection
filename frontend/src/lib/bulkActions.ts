"use server";

/* Acting on a list rather than on a record.
 *
 * Two writes, `POST /cases/bulk` and `POST /findings/export`, and they share
 * a module because they share the property that makes them awkward: what
 * they act on is defined by the view the operator is looking at, not by an
 * id in a path. That is one problem with three consequences, and the whole
 * of this file is those three.
 *
 * **The selection lives in the URL.** `?sel=id,id,id`, toggled by the
 * checkbox column, exactly as the filter chips toggle `?sev=`. No client
 * state, so a selection survives a reload, is pasteable into a message —
 * "these eleven, please" — and works with scripting off. It is also why the
 * bulk panel can be a server-rendered form like every other panel here.
 *
 * **A bulk action half succeeds, and that is the designed behaviour.**
 * `bulk_action` applies what it can and names what it refused, one audit
 * record per affected case (FR-CASE-08): closing nine of ten is the useful
 * outcome, and rolling all ten back because one was in the wrong state is
 * not. So the result is two numbers, not a success or a failure, and the
 * refused ids come back *selected* — the operator is left holding exactly
 * the cases that did not move, with their states visible in the rows.
 *
 * **An export is per client, and the filters have to travel with it.** The
 * endpoint takes one tenant, so there is no cross-tenant form of it; and an
 * export that ignored the severity and state filters would hand someone a
 * file that did not match the screen they took it from. It is a POST as of
 * this slice — as a GET it created a row, spent a worker and wrote a
 * data-access audit record on being *fetched*, which a link prefetch does.
 *
 * `case.work` and `findings.export` are re-checked on their calls. The
 * screens draw the controls on the same capabilities, which decides what is
 * rendered and nothing else (FR-RBAC-02).
 */

import { redirect } from "next/navigation";
import { post } from "./api";
import { failure, localeOf, refuse, safeBack } from "./formResult";

/** Where these actions may return the viewer to.
 *
 *  Two screens, and the query is the view on both: the filters, the sort,
 *  the page and the selection all live there, so a bulk action lands back on
 *  the same twelve rows it was taken from. `safeBack` strips this
 *  convention's own keys, including the `bulk` and `job` of a previous
 *  press. */
function returnTo(locale: string, form: FormData): string {
  return safeBack(
    form.get("return"),
    [`/${locale}/console/cases`, `/${locale}/console/findings`],
    `/${locale}/console/cases`,
  );
}

const text = (form: FormData, field: string) => String(form.get(field) ?? "").trim();
const list = (form: FormData, field: string) =>
  form.getAll(field).map((v) => String(v).trim()).filter(Boolean);

function withQuery(to: string, query: string): string {
  return `${to}${to.includes("?") ? "&" : "?"}${query}`;
}

/** The actions `bulk_action` understands, and which of them needs what.
 *
 *  Kept here rather than inferred from the form, because the server refuses
 *  an unknown action by name and a client that invented one would be asking
 *  for that refusal on every press. */
const NEEDS_REASON = new Set(["close_false_positive", "close_no_action", "change_severity"]);

interface BulkResponse {
  applied: string[];
  refused: Array<{ id: string; error: string }>;
  total: number;
}

/**
 * Apply one decision to the selected cases (FR-CASE-08).
 *
 * Every refusal this layer owns is about the post being incoherent rather
 * than about the decision being wrong: no cases selected, no action named,
 * a reason missing where the server would demand one. The interesting
 * refusals — a case whose state forbids the transition, a severity override
 * without the capability — are per case, come back named, and are the body
 * of the result rather than an error.
 *
 * The reason is checked here as well as on the server for one reason worth
 * stating: on a bulk action the server's refusal arrives *per case*, so a
 * missing reason would come back as twelve identical refusals with nothing
 * applied, which reads as the feature being broken rather than as a field
 * being blank.
 */
export async function bulkCaseAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const back = returnTo(locale, form);
  const action = text(form, "action");
  const ids = list(form, "caseIds");
  const panel = `&act=bulk&do=${encodeURIComponent(action)}`;

  if (!ids.length) {
    redirect(
      refuse(
        back,
        "Select the cases to act on first.",
        "اختر الحالات المطلوب تنفيذ الإجراء عليها أولاً.",
      ),
    );
  }

  if (!action) {
    redirect(
      refuse(
        back,
        "No action was named for these cases.",
        "لم يُحدَّد الإجراء المطلوب على هذه الحالات.",
      ),
    );
  }

  const reason = text(form, "reason");
  if (NEEDS_REASON.has(action) && !reason) {
    redirect(
      refuse(
        back,
        "Give a reason. It is written to each case's history and read back in the client's report.",
        "اذكر السبب؛ فهو يُسجَّل في سجل كل حالة ويظهر في تقرير العميل.",
        panel,
      ),
    );
  }

  let result: BulkResponse;
  try {
    result = await post<BulkResponse>("/cases/bulk", {
      caseIds: ids,
      action,
      reason,
      reasonAr: text(form, "reasonAr"),
      severity: text(form, "severity"),
      ...(text(form, "assigneeId") ? { assigneeId: text(form, "assigneeId") } : {}),
    });
  } catch (error) {
    redirect(failure(back, error, panel));
  }

  /* The selection becomes exactly what did not move. On a clean run that is
     empty and the selection clears itself, which is the right end state for
     a decision that was carried out; on a partial one the operator is left
     holding the cases still to deal with, in rows that show the states that
     refused them. */
  const stillSelected = result.refused.map((row) => row.id);
  const outcome = `bulk=${result.applied.length}.${result.refused.length}`;
  const selection = stillSelected.length
    ? `&sel=${encodeURIComponent(stillSelected.join(","))}`
    : "";

  redirect(withQuery(stripSelection(back), `${outcome}${selection}`));
}

/** Drop the selection from a returned-to URL.
 *
 *  `sel` is not one of `safeBack`'s keys — it is the view, not an outcome,
 *  and every other control on the screen has to preserve it. This action is
 *  the one that *replaces* it, so it clears it here rather than teaching the
 *  shared helper about a key only this file rewrites. */
function stripSelection(to: string): string {
  const [path, search = ""] = to.split("?");
  const params = new URLSearchParams(search);
  params.delete("sel");
  const rendered = params.toString();
  return rendered ? `${path}?${rendered}` : path;
}

interface ExportResponse {
  id: string;
  status: string;
}

/**
 * Queue an export of the current view (FR-FDB-03).
 *
 * The filters travel with it, because the control means "give me what I am
 * looking at" and a file that quietly contained every case the client had
 * would be worse than no file: it is the kind of mistake found after it has
 * been sent to someone.
 *
 * A client is required and there is no cross-tenant form. An export is
 * recorded on one client's audit chain as a data-access event — what left
 * the platform and who took it — and a single file spanning three clients is
 * an export nobody can account for afterwards.
 *
 * The outcome is a job id, and the job is a row: `?job=…` is read back from
 * the API like `?ran=` on the operations screen, so a reload re-reads the
 * job's real state rather than restating the one it had at the moment of the
 * press. That matters more here than there, because an export is genuinely
 * asynchronous — it is queued, and the download appears when the worker has
 * finished.
 */
export async function requestExportAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const back = returnTo(locale, form);
  const tenantId = text(form, "tenantId");
  const panel = "&act=export";

  if (!tenantId) {
    redirect(
      refuse(
        back,
        "Choose the client to export. An export belongs to one client's record of what left the platform.",
        "اختر العميل المطلوب تصدير بياناته؛ فالتصدير يُسجَّل في سجل عميل واحد.",
        panel,
      ),
    );
  }

  let job: ExportResponse;
  try {
    job = await post<ExportResponse>("/findings/export", {
      tenantId,
      kind: text(form, "kind") || "detailed",
      fmt: text(form, "fmt") || "csv",
      severities: list(form, "severities"),
      states: list(form, "states"),
      openOnly: form.get("openOnly") === "1",
      q: text(form, "q"),
    });
  } catch (error) {
    redirect(failure(back, error, panel));
  }

  redirect(withQuery(back, `job=${encodeURIComponent(job.id)}`));
}
