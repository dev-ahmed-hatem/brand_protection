import Link from "next/link";
import type { Locale, T } from "@/i18n";
import type { AbuseType, ProviderPlaybook } from "@/lib/types";
import { fmtNum, lri } from "@/lib/format";
import {
  FieldLabel,
  Input,
  Note,
  Select,
  Tag,
  Textarea,
} from "@/components/ui/primitives";
import { Context, Panel, Submit } from "@/components/domain/formShell";
import { createPlaybookAction, patchPlaybookAction } from "@/lib/playbookActions";

/* ─────────────────────────────────────────────────────────────────────────
 * Adding a provider, and changing one (FR-ADM-11).
 *
 * One panel for both. A create and an edit here differ in exactly two ways —
 * where the form posts, and whether the fields start filled — and a second
 * copy would have drifted on the parts that matter most: which placeholders
 * a template may use, what a destination has to look like for the chosen
 * channel, and what an empty abuse-type list means.
 *
 * Three fields on this panel are not what they appear to be.
 *
 * **An empty abuse-type selection means *any*, not none.** The server's
 * `applies_to` is empty for a playbook that is selected regardless of abuse
 * type, and the read expands that to the full vocabulary so a reader can see
 * what it will match. Posting that expansion back would pin the playbook to
 * today's eleven types, and the next one added to the platform would silently
 * stop selecting it — so "any" is an explicit checkbox that overrides the
 * grid, and the grid starts empty for a playbook that has it.
 *
 * **A destination is not a URL, and it is not always an address.** On the
 * email channel it is used as the recipient of the submission exactly as
 * typed, which is why the server refuses one that is not an address. On the
 * other two it is prose — an API programme, or where a person has to lodge
 * the request by hand — so the field is free text with the hint changing
 * rather than an input type that would reject the valid cases.
 *
 * **The Arabic provider name starts empty when there is none.** The read
 * serves the English name in its place so every screen has something to
 * show, and a field prefilled from that fallback would quietly persist the
 * English name as the Arabic one on the next save.
 *
 * Nothing here authorises anything. `playbook.manage` is re-checked on every
 * call (FR-RBAC-02).
 * ───────────────────────────────────────────────────────────────────────── */

const KINDS = ["registrar", "registry", "hosting", "social", "cdn", "app_store"] as const;
const CHANNELS = ["email", "api", "web_form_manual"] as const;
const LANGUAGES = ["en", "ar", "both"] as const;

/** The abuse vocabulary, in the order the specification lists it. */
const ABUSE_TYPES: AbuseType[] = [
  "phishing",
  "cloned_login",
  "typosquat",
  "homoglyph",
  "combosquat",
  "parked",
  "job_fraud",
  "social_impersonation",
  "executive_impersonation",
  "cert_anomaly",
  "subdomain_takeover_risk",
];

export function PlaybookPanel({
  playbook,
  placeholders,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  /** Absent for a new provider. */
  playbook?: ProviderPlaybook;
  /** The names the renderer substitutes, read from the server that
   *  substitutes them. */
  placeholders: string[];
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  const editing = Boolean(playbook);

  /* Empty rather than the fallback the read serves — see the note above. */
  const providerAr =
    playbook && playbook.providerAr !== playbook.provider ? playbook.providerAr : "";

  /* The grid starts empty for a playbook selected for any type, because
     "any" is the checkbox above it and ticking all eleven is a different
     statement that happens to behave the same way today. */
  const selected = new Set<string>(
    playbook && !playbook.appliesToAll ? playbook.appliesTo : [],
  );

  return (
    <Panel
      title={editing ? t("playbooks.editTitle") : t("playbooks.newPlaybook")}
      hint={editing ? t("playbooks.editHint") : t("playbooks.newHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form
        action={editing ? patchPlaybookAction : createPlaybookAction}
        className="flex flex-col gap-4"
      >
        <Context locale={locale} back={back} />
        {playbook ? (
          <input type="hidden" name="playbookId" value={playbook.id} />
        ) : null}

        {/* ── Who, and how they are reached ─────────────────────────── */}
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("playbooks.provider")}</FieldLabel>
            <Input name="provider" value={playbook?.provider} required maxLength={160} />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("playbooks.providerArHint")}>
              {t("playbooks.providerAr")}
            </FieldLabel>
            <Input name="providerAr" value={providerAr} maxLength={160} />
          </label>

          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("playbooks.kindHint")}>{t("playbooks.kind")}</FieldLabel>
            <Select
              name="kind"
              value={playbook?.kind ?? "registrar"}
              required
              options={KINDS.map((kind) => ({
                value: kind,
                label: t(`playbooks.kinds.${kind}`),
              }))}
            />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("playbooks.channelHint")}>
              {t("caseDetail.channel")}
            </FieldLabel>
            <Select
              name="channel"
              value={playbook?.channel ?? "email"}
              required
              options={CHANNELS.map((channel) => ({
                value: channel,
                label: t(`playbooks.channels.${channel}`),
              }))}
            />
          </label>
        </div>

        <label className="flex flex-col gap-1.5">
          <FieldLabel hint={t("playbooks.destinationHint")}>
            {t("playbooks.destination")}
          </FieldLabel>
          {/* Free text, not `type="url"`: two of the three channels put a
              sentence here. `.ident` carries `direction: ltr` and bidi
              isolation, so an address stays readable on the Arabic screen. */}
          <Input
            name="destination"
            value={playbook?.destination}
            required
            maxLength={500}
            className="ident"
          />
        </label>

        {/* ── What it is selected for ───────────────────────────────── */}
        <fieldset className="flex flex-col gap-2">
          <legend className="contents">
            <FieldLabel hint={t("playbooks.appliesToHint")}>
              {t("playbooks.appliesTo")}
            </FieldLabel>
          </legend>

          <label className="flex items-baseline gap-2">
            <input
              type="checkbox"
              name="appliesToAll"
              value="1"
              defaultChecked={playbook ? playbook.appliesToAll : true}
              className="accent-accent"
            />
            <span className="text-body text-ink">{t("playbooks.anyAbuseType")}</span>
          </label>

          <div className="grid grid-cols-1 gap-x-4 gap-y-1.5 sm:grid-cols-2 lg:grid-cols-3">
            {ABUSE_TYPES.map((abuse) => (
              <label key={abuse} className="flex items-center gap-2">
                <input
                  type="checkbox"
                  name="appliesTo"
                  value={abuse}
                  defaultChecked={selected.has(abuse)}
                  className="accent-accent"
                />
                <span className="truncate text-body text-ink-2">{t(`abuse.${abuse}`)}</span>
              </label>
            ))}
          </div>
        </fieldset>

        {/* ── Timing and escalation ─────────────────────────────────── */}
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={lri(t("playbooks.escalateAfterHint"))}>
              {t("playbooks.escalateAfter")}
            </FieldLabel>
            {/* Posted as the string it was typed as. `Number("")` is 0, and 0
                would make every submission due for escalation the moment it
                was sent — so the coercion and the bound are the server's,
                which refuses by name in both languages. */}
            <Input
              name="escalateAfterDays"
              value={String(playbook?.escalateAfterDays ?? 7)}
              inputMode="numeric"
              required
              mono
            />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={lri(t("playbooks.expectedResponseHint"))}>
              {t("playbooks.expectedResponse")}
            </FieldLabel>
            <Input
              name="expectedResponseDays"
              value={String(playbook?.expectedResponseDays ?? 5)}
              inputMode="numeric"
              required
              mono
            />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("playbooks.languageHint")}>
              {t("playbooks.correspondenceLanguage")}
            </FieldLabel>
            <Select
              name="language"
              value={playbook?.language ?? "en"}
              options={LANGUAGES.map((language) => ({
                value: language,
                label:
                  language === "both"
                    ? t("playbooks.both")
                    : t(`playbooks.languages.${language}`),
              }))}
            />
          </label>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("playbooks.escalationPathHint")}>
              {t("playbooks.escalationPath")}
            </FieldLabel>
            <Textarea
              name="escalationPath"
              value={playbook?.escalationPath}
              rows={3}
              maxLength={2000}
            />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("playbooks.escalationPathArHint")}>
              {t("playbooks.escalationPathAr")}
            </FieldLabel>
            <Textarea
              name="escalationPathAr"
              value={playbook?.escalationPathAr}
              rows={3}
              maxLength={2000}
            />
          </label>
        </div>

        <label className="flex flex-col gap-1.5">
          <FieldLabel hint={t("playbooks.policyCitationHint")}>
            {t("playbooks.policyCitation")}
          </FieldLabel>
          <Input
            name="policyCitation"
            value={playbook?.policyCitation ?? ""}
            maxLength={500}
          />
        </label>

        <label className="flex items-baseline gap-2">
          <input
            type="checkbox"
            name="requiresBrandSeed"
            value="1"
            defaultChecked={playbook ? playbook.requiresBrandSeed : true}
            className="accent-accent"
          />
          <span className="text-body text-ink">{t("playbooks.requiresBrandSeed")}</span>
        </label>
        <Note tone="warn">{t("playbooks.brandSeedHint")}</Note>

        {/* ── The wording ───────────────────────────────────────────── */}
        <TemplateFields playbook={playbook} placeholders={placeholders} t={t} />

        <Submit
          label={editing ? t("common.save") : t("playbooks.newPlaybook")}
          t={t}
          closeHref={closeHref}
        />
      </form>
    </Panel>
  );
}

/**
 * The four templates, and the only names they may contain.
 *
 * Substitution in `render_from_template` is plain string replacement, chosen
 * deliberately over a template engine: a playbook template is
 * operator-editable content, and giving operator-editable content attribute
 * access is how a configuration screen becomes a code-execution surface. The
 * cost of that choice is that a mistyped placeholder is not an error — it is
 * two braces and a typo sent to a provider's abuse desk over our signature.
 *
 * So the names are listed here, read from the server that substitutes them
 * rather than copied, and the server refuses any other by name. Left empty,
 * each template falls back to a built-in default, which is why none of these
 * fields is required and why the hint says what blank means.
 */
function TemplateFields({
  playbook,
  placeholders,
  t,
}: {
  playbook?: ProviderPlaybook;
  placeholders: string[];
  t: T;
}) {
  return (
    <fieldset className="flex flex-col gap-3 border-t border-border pt-4">
      <legend className="contents">
        <FieldLabel hint={t("playbooks.templatesHint")}>
          {t("playbooks.templates")}
        </FieldLabel>
      </legend>

      <div className="flex flex-col gap-1.5">
        <span className="label">{t("playbooks.placeholders")}</span>
        <ul className="flex flex-wrap gap-1.5">
          {placeholders.map((name) => (
            <li key={name}>
              {/* Shown as the whole token, because that is what has to be
                  typed; half of it is the half people get wrong. */}
              <Tag mono>{`{{${name}}}`}</Tag>
            </li>
          ))}
        </ul>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="flex flex-col gap-3">
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("playbooks.subjectTemplate")}</FieldLabel>
            <Textarea
              name="subjectTemplate"
              value={playbook?.subjectTemplate}
              rows={2}
              maxLength={500}
              placeholder={t("playbooks.templateBlank")}
            />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("playbooks.bodyTemplate")}</FieldLabel>
            <Textarea
              name="bodyTemplate"
              value={playbook?.bodyTemplate}
              rows={8}
              maxLength={8000}
              placeholder={t("playbooks.templateBlank")}
            />
          </label>
        </div>
        <div className="flex flex-col gap-3">
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("playbooks.subjectTemplateAr")}</FieldLabel>
            <Textarea
              name="subjectTemplateAr"
              value={playbook?.subjectTemplateAr}
              rows={2}
              maxLength={500}
              placeholder={t("playbooks.templateBlank")}
            />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("playbooks.bodyTemplateAr")}</FieldLabel>
            <Textarea
              name="bodyTemplateAr"
              value={playbook?.bodyTemplateAr}
              rows={8}
              maxLength={8000}
              placeholder={t("playbooks.templateBlank")}
            />
          </label>
        </div>
      </div>
    </fieldset>
  );
}

/**
 * What a recomputation just did.
 *
 * One integer and nowhere durable to put it: the figures land on the
 * playbooks themselves, so unlike a scan there is no run row to link to. It
 * arrives in the query string and renders as a sentence about the press that
 * produced it — the same shape, and the same staleness on a reload, as the
 * re-capture result on the operations screen. `safeBack` strips the key, so
 * the next action here does not inherit it.
 *
 * The numbers above it may well be identical afterwards, and that is the
 * answer rather than a failure: it means nothing has resolved since the last
 * pass. Which is exactly why the outcome card states when the figures were
 * last written, and why this sentence counts playbooks rather than changes.
 */
export function RecomputeResult({
  count,
  t,
  locale,
  base,
}: {
  count: number;
  t: T;
  locale: Locale;
  base: string;
}) {
  return (
    <Note tone="good">
      <span className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
        <span>{t("playbooks.recomputed", { n: fmtNum(count, locale) })}</span>
        <Link href={base} className="font-medium underline hover:no-underline">
          {t("actions.close")}
        </Link>
      </span>
    </Note>
  );
}
