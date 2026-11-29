import type { Locale, T } from "@/i18n";
import type { AllowlistRow, MonitoredAsset } from "@/lib/data";
import type { DiscoveredAsset, SuppressionEntry } from "@/lib/types";
import {
  Button,
  FieldLabel,
  Input,
  Note,
  Select,
  Toggle,
} from "@/components/ui/primitives";
import { Context, Panel, Reason, Submit } from "@/components/domain/formShell";
import {
  addAllowlistAction,
  classifyDiscoveredAction,
  createAssetAction,
  deactivateAssetAction,
  liftSuppressionAction,
  patchAssetAction,
  removeAllowlistAction,
  setAssetActiveAction,
  setTypeCadenceAction,
} from "@/lib/assetActions";

/* ─────────────────────────────────────────────────────────────────────────
 * Configuring what is watched, what is never alerted on, and what has been
 * silenced.
 *
 * These wear the frame in `formShell.tsx`; what is here is the content of
 * each decision. Four of them are worth reading before changing:
 *
 *   · **Adding an asset spends a quota.** The package limit is enforced at
 *     the point of the save (FR-QTA-04), so the refusal is the useful part
 *     of the form and it carries the server's own wording — which names the
 *     limit and the package rather than saying the save failed.
 *   · **An asset's value is not editable.** The asset *is* the identity its
 *     findings were raised against. Offering to retype it would offer to
 *     re-point a history at a different subject, so the panel shows it as a
 *     read-out and the endpoint accepts no such field.
 *   · **Cadence has four levels and this writes two of them.** An asset's
 *     own override, and the per-type override for a client. The effective
 *     value and *which level produced it* are computed server-side and come
 *     back on the next read — nothing here recalculates it, because a second
 *     implementation of FR-SCH-02 would eventually disagree with the first.
 *   · **Allowlist and suppression are different lists.** Allowlisting says
 *     "this is ours, never alert" and is permanent. Suppressing says "we
 *     looked and it was nothing" and expires, re-raising if the subject
 *     materially changes. The two controls are deliberately far apart on
 *     the screens and worded differently.
 *
 * Nothing here authorises anything. `asset.configure` is checked on every
 * call and refuses whatever was drawn (FR-RBAC-02).
 * ───────────────────────────────────────────────────────────────────────── */

const CADENCES = ["hourly", "every_6h", "every_12h", "daily", "weekly"] as const;
const ASSET_TYPES = [
  "domain",
  "brand_term",
  "social_handle",
  "executive",
  "email_domain",
  "app_identifier",
] as const;
const SEVERITIES = ["critical", "high", "medium", "low", "informational"] as const;
const PATTERN_TYPES = ["exact", "suffix", "regex", "cidr"] as const;
const CLASSIFICATIONS = [
  "owned_confirmed",
  "owned_unconfirmed",
  "third_party",
  "not_ours",
] as const;

/** Cadence choices, with the inherit option first where one is allowed.
 *
 *  Inherit is an empty value rather than a word, because that is what the
 *  endpoint reads as "no override" — a sentinel string would need decoding
 *  on both sides. */
function cadenceOptions(t: T, withInherit: boolean) {
  const named = CADENCES.map((c) => ({ value: c, label: t(`admin.${c}`) }));
  return withInherit ? [{ value: "", label: t("assets.inherit") }, ...named] : named;
}

/* ── Monitored assets ──────────────────────────────────────────────────── */

/**
 * Add a monitored asset (FR-AST-02).
 *
 * Both labels, for the reason every other form in this product takes both: a
 * client's own name for their asset is not ours to transliterate, and the
 * reports render from whichever field matches the report's language.
 *
 * The type is chosen first in reading order because it decides which quota
 * the save spends and what the value is expected to look like. The hint
 * under the value says what normalisation will do to it rather than doing
 * any of it here, so a typed value is never silently rewritten in the box.
 */
export function AddAssetPanel({
  tenantId,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  tenantId: string;
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  return (
    <Panel
      title={t("assets.add")}
      hint={t("assets.addHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={createAssetAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="tenantId" value={tenantId} />

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("assets.type")}</FieldLabel>
            <Select
              name="assetType"
              value="domain"
              options={ASSET_TYPES.map((a) => ({
                value: a,
                label: t(`admin.assetTypes.${a}`),
              }))}
            />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("assets.valueHint")}>{t("assets.value")}</FieldLabel>
            <Input name="value" required maxLength={255} mono />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("assets.labelHint")}>{t("assets.label")}</FieldLabel>
            <Input name="label" required maxLength={160} />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("assets.labelAr")}</FieldLabel>
            <Input name="labelAr" maxLength={160} />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("assets.cadenceOverrideHint")}>
              {t("assets.cadenceOverride")}
            </FieldLabel>
            <Select name="cadenceOverride" value="" options={cadenceOptions(t, true)} />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("assets.severityFloorHint")}>
              {t("assets.severityFloor")}
            </FieldLabel>
            <Select
              name="severityFloor"
              value=""
              options={[
                { value: "", label: t("assets.noFloor") },
                ...SEVERITIES.map((s) => ({ value: s, label: t(`severity.${s}`) })),
              ]}
            />
          </label>
        </div>

        <Submit label={t("assets.add")} t={t} closeHref={closeHref} />
      </form>
    </Panel>
  );
}

/**
 * Edit one asset.
 *
 * The value is shown and not editable — see the note at the top of this
 * file. The two overrides are always posted, blank included, because blank
 * is what clears one; a form that only sent non-empty fields could never
 * put an asset back on inherit.
 *
 * The resolved cadence is stated beside the override, with the level that
 * produced it, so the operator can see what clearing the override would fall
 * back to before they clear it.
 */
export function AssetPanel({
  asset,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  asset: MonitoredAsset;
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  return (
    <Panel
      title={t("assets.edit")}
      hint={t("assets.editHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={patchAssetAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="assetId" value={asset.id} />

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t(`admin.assetTypes.${asset.assetType}`)}>
              {t("assets.value")}
            </FieldLabel>
            <Input value={asset.value} readOnly mono />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("assets.labelHint")}>{t("assets.label")}</FieldLabel>
            <Input name="label" value={asset.label} required maxLength={160} />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("assets.labelAr")}</FieldLabel>
            <Input name="labelAr" value={asset.labelAr} maxLength={160} />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel
              hint={`${t("admin." + asset.effectiveCadence)} — ${t(
                "assets.resolvedFrom",
                { source: t(`operations.cadenceSources.${asset.cadenceSource}`) },
              )}`}
            >
              {t("assets.cadenceOverride")}
            </FieldLabel>
            <Select
              name="cadenceOverride"
              value={asset.cadenceOverride}
              options={cadenceOptions(t, true)}
            />
          </label>
          <label className="flex flex-col gap-1.5 sm:col-span-2">
            <FieldLabel hint={t("assets.severityFloorHint")}>
              {t("assets.severityFloor")}
            </FieldLabel>
            <Select
              name="severityFloor"
              value={asset.severityFloor}
              options={[
                { value: "", label: t("assets.noFloor") },
                ...SEVERITIES.map((s) => ({ value: s, label: t(`severity.${s}`) })),
              ]}
            />
          </label>
        </div>

        <Submit label={t("common.save")} t={t} closeHref={closeHref} />
      </form>

      {/* A second form, not a second button in the one above: this posts to
          a different endpoint and must not carry the edited fields with it.
          Separated visually too, because it is the only control in the panel
          that changes whether anything is scanned at all. */}
      <div className="flex flex-col gap-2 border-t border-border pt-3.5">
        <Note tone="neutral">{t("assets.retireHint")}</Note>
        {asset.isActive ? (
          <form action={deactivateAssetAction}>
            <Context locale={locale} back={back} />
            <input type="hidden" name="assetId" value={asset.id} />
            <Button type="submit" variant="quiet" size="sm">
              {t("assets.retire")}
            </Button>
          </form>
        ) : null}
      </div>
    </Panel>
  );
}

/**
 * The switch in an asset row.
 *
 * Posts the state it wants rather than "flip this", so a double press is
 * idempotent and two tabs cannot race each other into opposite answers. The
 * accessible label names the asset, because a table of unlabelled switches
 * reads as "switch, switch, switch" to a screen reader.
 */
export function AssetActiveToggle({
  asset,
  t,
  locale,
  back,
}: {
  asset: MonitoredAsset;
  t: T;
  locale: Locale;
  back: string;
}) {
  const label = locale === "ar" ? asset.labelAr || asset.label : asset.label;
  return (
    <form action={setAssetActiveAction} className="contents">
      <Context locale={locale} back={back} />
      <input type="hidden" name="assetId" value={asset.id} />
      <input type="hidden" name="active" value={asset.isActive ? "0" : "1"} />
      <Toggle
        submit
        on={asset.isActive}
        label={t(asset.isActive ? "assets.monitoringOn" : "assets.monitoringOff", {
          label,
        })}
      />
    </form>
  );
}

/**
 * Set the cadence for a whole asset type within one client (FR-SCH-02).
 *
 * The third of four resolution levels. The package minimum still wins over
 * anything faster than the package allows, and the refusal says so — which
 * is why this offers every cadence rather than filtering the list down to
 * what the package permits: a greyed-out option explains nothing, and the
 * server's sentence names the package and the floor.
 */
export function TypeCadencePanel({
  tenantId,
  assetType,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  tenantId: string;
  assetType: string;
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  return (
    <Panel
      title={t("assets.typeCadence")}
      hint={t("assets.typeCadenceHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={setTypeCadenceAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="tenantId" value={tenantId} />

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("assets.type")}</FieldLabel>
            <Select
              name="assetType"
              value={assetType}
              options={ASSET_TYPES.map((a) => ({
                value: a,
                label: t(`admin.assetTypes.${a}`),
              }))}
            />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("admin.cadence")}</FieldLabel>
            <Select name="cadence" value="daily" options={cadenceOptions(t, false)} />
          </label>
        </div>

        <Submit label={t("common.save")} t={t} closeHref={closeHref} />
      </form>
    </Panel>
  );
}

/* ── Allowlist (FR-AST-03) ─────────────────────────────────────────────── */

/**
 * Add a must-never-alert pattern.
 *
 * The note is marked required and refused empty by the action, although the
 * endpoint accepts one. An allowlist entry suppresses detection permanently,
 * and in a year the only thing distinguishing "our own campaign microsite"
 * from "somebody allowlisted a typo" is the sentence beside it.
 *
 * A regular expression is on the list because the exact, suffix and CIDR
 * forms cannot express every real case. It is not validated here: a pattern
 * that satisfies a JavaScript engine and fails Python's would be a worse
 * check than none, so the server's compile is the only one.
 */
export function AllowlistPanel({
  tenantId,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  tenantId: string;
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  return (
    <Panel
      title={t("assets.allowlistAdd")}
      hint={t("assets.allowlistAddHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={addAllowlistAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="tenantId" value={tenantId} />

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-[1fr_200px]">
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("assets.patternHint")}>{t("assets.pattern")}</FieldLabel>
            <Input name="pattern" required maxLength={255} mono />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("assets.patternType")}</FieldLabel>
            <Select
              name="patternType"
              value="exact"
              options={PATTERN_TYPES.map((p) => ({
                value: p,
                label: t(`assets.patternTypes.${p}`),
              }))}
            />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("assets.noteHint")}>{t("assets.note")}</FieldLabel>
            <Input name="note" required maxLength={255} />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("assets.noteAr")}</FieldLabel>
            <Input name="noteAr" maxLength={255} />
          </label>
        </div>

        <Submit label={t("assets.allowlistAdd")} t={t} closeHref={closeHref} />
      </form>
    </Panel>
  );
}

/**
 * Remove an allowlist entry.
 *
 * A panel rather than a button in the row, because the consequence is not
 * visible from the row: the subject starts raising findings again from the
 * next scan, and the operator pressing this is usually removing an entry
 * somebody else added for a reason written next to it. The panel repeats the
 * pattern and the note so both are read before the press.
 */
export function RemoveAllowlistPanel({
  entry,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  entry: AllowlistRow;
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  const note = locale === "ar" ? entry.noteAr || entry.note : entry.note;
  return (
    <Panel
      title={t("assets.allowlistRemove")}
      hint={t("assets.allowlistRemoveHint", { pattern: entry.pattern })}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={removeAllowlistAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="entryId" value={entry.id} />

        <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div className="flex flex-col gap-0.5">
            <dt className="text-meta text-ink-3">{t("assets.pattern")}</dt>
            <dd className="ident text-body font-medium text-ink">{entry.pattern}</dd>
          </div>
          <div className="flex flex-col gap-0.5">
            <dt className="text-meta text-ink-3">{t("assets.patternType")}</dt>
            <dd className="text-body text-ink-2">
              {t(`assets.patternTypes.${entry.patternType}`)}
            </dd>
          </div>
          {note ? (
            <div className="flex flex-col gap-0.5 sm:col-span-2">
              <dt className="text-meta text-ink-3">{t("assets.note")}</dt>
              <dd className="text-body leading-relaxed text-ink-2">{note}</dd>
            </div>
          ) : null}
        </dl>

        <Submit
          label={t("assets.allowlistRemove")}
          t={t}
          closeHref={closeHref}
          variant="danger"
        />
      </form>
    </Panel>
  );
}

/* ── Suppressions (FR-AST-04) ──────────────────────────────────────────── */

/**
 * Lift a suppression before it expires.
 *
 * Undoing somebody's judgement that a subject was nothing, so the reason is
 * required: the next analyst to see the finding needs to know what changed,
 * or they will close it as a false positive again. The original reason is
 * shown above the field for exactly that — this is a reply to it.
 */
export function LiftSuppressionPanel({
  suppression,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  suppression: SuppressionEntry;
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  const original = locale === "ar" ? suppression.reasonAr || suppression.reason : suppression.reason;
  return (
    <Panel
      title={t("assets.lift")}
      hint={t("assets.liftHint", { value: suppression.value })}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={liftSuppressionAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="suppressionId" value={suppression.id} />

        <div className="flex flex-col gap-1">
          <span className="text-meta text-ink-3">{t("admin.reason")}</span>
          <p className="text-body leading-relaxed text-ink-2">{original}</p>
        </div>

        <Reason t={t} label={t("assets.liftReason")} rows={3} />

        <Submit label={t("assets.liftAction")} t={t} closeHref={closeHref} variant="danger" />
      </form>
    </Panel>
  );
}


/* ── Discovered inventory (FR-EASM-03) ─────────────────────────── */

/**
 * Classify a host discovery found, as an operator.
 *
 * The client does this for themselves on their own portal, and ordinarily
 * should: they are the ones who know. This exists because onboarding does
 * not work that way round — the first discovery sweep runs before anybody
 * from the client has signed in, and an operator sitting with them on a call
 * is how the first inventory actually gets classified.
 *
 * Confirming is the moment the host joins the allowlist (AC-M2-05). The hint
 * says so, because an operator clicking through forty subdomains should know
 * that "ours" is a permanent suppression and not a label.
 */
export function ClassifyDiscoveredPanel({
  discovered,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  discovered: DiscoveredAsset;
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  return (
    <Panel
      title={t("assets.classify")}
      hint={t("assets.classifyHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={classifyDiscoveredAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="discoveredId" value={discovered.id} />

        <dl className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <div className="flex flex-col gap-0.5 sm:col-span-2">
            <dt className="text-meta text-ink-3">{t("cases.identifier")}</dt>
            <dd className="ident text-ui font-medium text-ink">{discovered.host}</dd>
          </div>
          <div className="flex flex-col gap-0.5">
            <dt className="text-meta text-ink-3">{t("caseDetail.ipAddress")}</dt>
            <dd className="ident text-body text-ink-2">{discovered.ip || "—"}</dd>
          </div>
        </dl>

        <label className="flex flex-col gap-1.5">
          <FieldLabel hint={t("assets.classifyHint")}>{t("portal.classify")}</FieldLabel>
          <Select
            name="classification"
            value={discovered.classification}
            required
            options={CLASSIFICATIONS.map((c) => ({
              value: c,
              label: t(`portal.classifications.${c}`),
            }))}
          />
        </label>

        <Submit label={t("assets.classifyAction")} t={t} closeHref={closeHref} />
      </form>
    </Panel>
  );
}
