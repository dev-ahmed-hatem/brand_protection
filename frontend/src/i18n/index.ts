import en from "./en.json";
import ar from "./ar.json";

export const LOCALES = ["en", "ar"] as const;
export type Locale = (typeof LOCALES)[number];
export const DEFAULT_LOCALE: Locale = "en";

const DICTS = { en, ar } as const;

/** Text direction for a locale. Drives the `dir` attribute; every component
 *  then relies on CSS logical properties rather than directional classes. */
export function dirOf(locale: Locale): "ltr" | "rtl" {
  return locale === "ar" ? "rtl" : "ltr";
}

export function isLocale(value: string): value is Locale {
  return (LOCALES as readonly string[]).includes(value);
}

export type Dict = typeof en;

/** Translator. Dot-path lookup with `{n}`-style interpolation.
 *  Falls back to English, then to the key itself, so a missing string is
 *  visible in review rather than crashing a page. */
export type T = (key: string, vars?: Record<string, string | number>) => string;

function lookup(dict: unknown, path: string[]): unknown {
  return path.reduce<unknown>(
    (acc, k) => (acc && typeof acc === "object" ? (acc as Record<string, unknown>)[k] : undefined),
    dict,
  );
}

export function getDictionary(locale: Locale): Dict {
  return DICTS[locale] ?? DICTS[DEFAULT_LOCALE];
}

export function makeT(locale: Locale): T {
  const dict = getDictionary(locale);
  return (key, vars) => {
    const path = key.split(".");
    let value = lookup(dict, path);
    if (typeof value !== "string") value = lookup(DICTS.en, path);
    if (typeof value !== "string") return key;
    if (!vars) return value;
    return value.replace(/\{(\w+)\}/g, (m, name) =>
      name in vars ? String(vars[name]) : m,
    );
  };
}
