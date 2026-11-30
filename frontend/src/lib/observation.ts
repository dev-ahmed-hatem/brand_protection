/* The observation a simulated score is computed from.
 *
 * `POST /scoring/simulate` takes a flat record of everything a scan observed
 * about one candidate, and answers with the score, the severity and every
 * rule that fired. This module is the vocabulary the screen offers for
 * building one, and the translation between that record and the query
 * string.
 *
 * **The observation lives in the URL, deliberately.** A simulation is a
 * question — "what would we make of a live credential form on a young
 * look-alike domain" — and the answer is only useful if you can keep asking
 * it while you change a weight. So the simulate form is a plain `method=get`
 * form posting to the same page: no action, no client state, and the
 * resulting URL *is* the simulation. It survives the weight edit it leads
 * to, it is linkable into a conversation, and it re-runs against the new
 * catalogue the moment the edit redirects back to it.
 *
 * **This is not a second rule engine.** Nothing here decides what a value
 * means or what it scores — these are inputs. Which rules fire, what each
 * contributes, and which mandatory floor wins are all the engine's, and the
 * panel renders what comes back. The one thing this file knows that the
 * engine also knows is the *names* of the fields, which is unavoidable in a
 * form that offers them, and is why the server names any key it did not
 * recognise (`ignoredKeys`) rather than ignoring it quietly.
 *
 * **Not every engine field is offered.** `clipScore` and `visionScore` are
 * the M2 stages of the similarity ladder and are floats with no natural
 * control; the shared-nameserver and shared-ASN fields are correlations a
 * person cannot usefully assert by hand. They stay at their defaults, which
 * means those rules do not fire in a simulation — the panel says so rather
 * than letting their absence read as a rule that failed to match.
 */

import type { RawParams } from "./tableState";
import { SEVERITY_ORDER } from "./types";
import type { AbuseType, HostingState } from "./types";

/** What kind of control a field gets, and how it is read back. */
export type ObservationKind = "bool" | "int" | "choice";

export interface ObservationField {
  /** The camelCase name the endpoint takes, which is also the query key. */
  name: string;
  kind: ObservationKind;
  /** i18n key under `scoring.obs`. */
  label: string;
  /** For `choice`: the allowed values, and the i18n prefix for their text. */
  options?: readonly string[];
  optionPrefix?: string;
  /** For `int`: a native validation pattern, so a typo is refused by the
   *  browser before it reaches a form that would have to explain it. */
  pattern?: string;
}

export interface ObservationGroup {
  /** i18n key under `scoring.obsGroups`. */
  label: string;
  fields: readonly ObservationField[];
}

/* The closed sets, spelled exactly as the server's own enumerations are.
   A value outside one is dropped by `readObservation` and named by the
   endpoint in `ignoredKeys` rather than quietly changing the answer. */
const ABUSE_TYPES: readonly AbuseType[] = [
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

const HOSTING_STATES: readonly HostingState[] = [
  "unregistered",
  "registered_no_dns",
  "parked",
  "live_content",
  "live_login_form",
  "redirects_to_legitimate",
];

const VERDICTS = ["unknown", "clean", "suspicious", "malicious"] as const;

/* Empty first: no asset floor is the ordinary case, and the floor is an
   override of the arithmetic rather than part of it. */
const SEVERITY_FLOORS = ["", ...SEVERITY_ORDER] as const;

/** Grouped the way the engine's own rule catalogue is grouped, so a factor
 *  in the result can be found in the form that produced it. */
export const OBSERVATION_GROUPS: readonly ObservationGroup[] = [
  {
    label: "context",
    fields: [
      {
        name: "abuseType",
        kind: "choice",
        label: "abuseType",
        options: ABUSE_TYPES,
        optionPrefix: "abuse",
      },
      {
        name: "hostingState",
        kind: "choice",
        label: "hostingState",
        options: HOSTING_STATES,
        optionPrefix: "hosting",
      },
      {
        name: "assetSeverityFloor",
        kind: "choice",
        label: "assetSeverityFloor",
        options: SEVERITY_FLOORS,
        optionPrefix: "severity",
      },
    ],
  },
  {
    label: "page",
    fields: [
      { name: "resolves", kind: "bool", label: "resolves" },
      { name: "hasLoginForm", kind: "bool", label: "hasLoginForm" },
      { name: "hasPasswordField", kind: "bool", label: "hasPasswordField" },
      { name: "looksParked", kind: "bool", label: "looksParked" },
      { name: "redirectsToLegitimate", kind: "bool", label: "redirectsToLegitimate" },
    ],
  },
  {
    label: "similarity",
    fields: [
      {
        name: "phashDistance",
        kind: "int",
        label: "phashDistance",
        pattern: "\\d{1,2}",
      },
      { name: "domMatchesReference", kind: "bool", label: "domMatchesReference" },
      { name: "titleContainsBrand", kind: "bool", label: "titleContainsBrand" },
    ],
  },
  {
    label: "identifier",
    fields: [
      { name: "confusable", kind: "bool", label: "confusable" },
      { name: "homoglyph", kind: "bool", label: "homoglyph" },
      { name: "brandTermInLabel", kind: "bool", label: "brandTermInLabel" },
      { name: "highRiskTld", kind: "bool", label: "highRiskTld" },
    ],
  },
  {
    label: "registration",
    fields: [
      { name: "registered", kind: "bool", label: "registered" },
      {
        name: "registrationAgeDays",
        kind: "int",
        label: "registrationAgeDays",
        pattern: "\\d{1,5}",
      },
      { name: "registrantRedacted", kind: "bool", label: "registrantRedacted" },
      { name: "hasMx", kind: "bool", label: "hasMx" },
    ],
  },
  {
    label: "reputation",
    fields: [
      {
        name: "reputationVerdict",
        kind: "choice",
        label: "reputationVerdict",
        options: VERDICTS,
        optionPrefix: "scoring.verdicts",
      },
    ],
  },
  {
    label: "social",
    fields: [
      {
        name: "verifiedExecutiveImpersonation",
        kind: "bool",
        label: "verifiedExecutiveImpersonation",
      },
      { name: "activelyMessagingTargets", kind: "bool", label: "activelyMessagingTargets" },
    ],
  },
];

export const OBSERVATION_FIELDS: readonly ObservationField[] =
  OBSERVATION_GROUPS.flatMap((g) => g.fields);

/** The query keys this vocabulary owns, so a page can tell them from its own. */
const NAMES = new Set(OBSERVATION_FIELDS.map((f) => f.name));

/** Typed, as the endpoint takes it. */
export type Observation = Record<string, string | number | boolean>;

/** The same thing as the query string carries it, for re-filling the form.
 *  Kept separate from `Observation` so the form repopulates from exactly
 *  what was submitted rather than from a value that has been through a
 *  coercion and back. */
export type RawObservation = Record<string, string>;

/** Read the raw values of the fields this vocabulary owns. */
export function readRawObservation(params: RawParams): RawObservation {
  const raw: RawObservation = {};
  for (const field of OBSERVATION_FIELDS) {
    const value = params[field.name];
    const one = (Array.isArray(value) ? value[0] : value)?.trim();
    if (one) raw[field.name] = one;
  }
  return raw;
}

/**
 * Read an observation out of the query string.
 *
 * Anything absent or empty is left out rather than sent as a blank, so the
 * engine's own default for that field applies. That is the right reading of
 * a form: an unticked checkbox and an unfilled number both mean "not
 * observed", and `Observation`'s defaults are exactly that. Sending `""` for
 * `abuseType` instead would silence every rule scoped to an abuse type — a
 * wrong answer rather than an error.
 *
 * Numbers that are not numbers are dropped here as well as refused by the
 * field's own `pattern`: a hand-edited URL is the one way into this function
 * that no control guards.
 */
export function readObservation(params: RawParams): Observation {
  const observation: Observation = {};

  for (const field of OBSERVATION_FIELDS) {
    const raw = params[field.name];
    const value = (Array.isArray(raw) ? raw[0] : raw)?.trim();
    if (!value) continue;

    if (field.kind === "bool") {
      if (value === "1") observation[field.name] = true;
      continue;
    }
    if (field.kind === "int") {
      const n = Number(value);
      if (Number.isInteger(n) && n >= 0) observation[field.name] = n;
      continue;
    }
    if (field.options?.includes(value)) observation[field.name] = value;
  }

  return observation;
}

/** The observation's own keys, for stripping it back out of a URL. */
export function observationKeys(): string[] {
  return [...NAMES];
}
