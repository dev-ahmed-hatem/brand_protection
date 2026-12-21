/* Palette checker.
 *
 * The stylesheet header makes claims: every text value clears 4.5:1 on all four
 * light surfaces, colours used as keys stay apart under colour-vision
 * deficiency, and the focus ring is visible on everything it lands on. This is
 * what holds those claims to account. It reads the real values out of
 * globals.css rather than a copy, so the two cannot drift.
 *
 *   node scripts/palette-check.mjs          # exits non-zero on a failure
 *   node scripts/palette-check.mjs --table  # also prints the full matrix
 *
 * No dependencies, so CI can run it without an install step.
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const css = readFileSync(join(here, "..", "src", "app", "globals.css"), "utf8");

/* ── Reading the tokens ──────────────────────────────────────────────────── */

function block(name) {
  // Brace-match from the selector, so a nested rule cannot end the block early.
  const start = css.indexOf(name);
  if (start < 0) throw new Error("no " + name + " block in globals.css");
  let i = css.indexOf("{", start);
  const from = i;
  let depth = 0;
  for (; i < css.length; i++) {
    if (css[i] === "{") depth++;
    else if (css[i] === "}" && --depth === 0) break;
  }
  const out = {};
  const body = css.slice(from + 1, i);
  for (const m of body.matchAll(/--color-([a-z0-9-]+):\s*(#[0-9a-fA-F]{3,8})\s*;/g)) {
    out[m[1]] = m[2].toLowerCase();
  }
  return out;
}

const light = block("@theme");
const dark = { ...light, ...block(".auth-dark") };

/* ── Colour maths ────────────────────────────────────────────────────────── */

const srgb = (h) => {
  let s = h.replace("#", "");
  if (s.length === 3) s = [...s].map((c) => c + c).join("");
  return [0, 2, 4].map((i) => parseInt(s.slice(i, i + 2), 16) / 255);
};
const toLin = (c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
const lum = (h) => {
  const [r, g, b] = srgb(h).map(toLin);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const ratio = (a, b) => {
  const [hi, lo] = [lum(a), lum(b)].sort((p, q) => q - p);
  return (hi + 0.05) / (lo + 0.05);
};

/* Machado et al. severity-1.0 matrices, applied in linear light. */
const CVD = {
  deutan: [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.01182, 0.04294, 0.968881]],
  protan: [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]],
  tritan: [[1.255528, -0.076749, -0.178779], [-0.078411, 0.930809, 0.147602], [0.004733, 0.691367, 0.3039]],
};
const sim = (h, kind) => {
  const [r, g, b] = srgb(h).map(toLin);
  const hex = CVD[kind]
    .map((row) => {
      const v = Math.min(1, Math.max(0, row[0] * r + row[1] * g + row[2] * b));
      const s = v <= 0.0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - 0.055;
      return Math.round(Math.min(1, Math.max(0, s)) * 255).toString(16).padStart(2, "0");
    })
    .join("");
  return "#" + hex;
};

/* Separation in a cheap opponent space: luma plus two chroma axes. Not
 * CIEDE2000, but monotonic with it across this range and dependency-free. */
const sep = (a, b) => {
  const f = (h) => {
    const [r, g, bl] = srgb(h);
    return [0.299 * r + 0.587 * g + 0.114 * bl, r - g, 0.5 * (r + g) - bl];
  };
  const p = f(a);
  const q = f(b);
  return Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2]) * 100;
};
const worstSep = (a, b) =>
  Math.min(sep(a, b), ...Object.keys(CVD).map((k) => sep(sim(a, k), sim(b, k))));

/* ── Thresholds ──────────────────────────────────────────────────────────── */

const TEXT = 4.5; // WCAG AA body text
const NON_TEXT = 3; // WCAG 2.2 non-text contrast: focus rings, control edges
const EDGE = 1.5; // a tinted border still has to read as an edge
const KEY_SEP = 15; // two colours used as keys must survive every CVD type

/* Colours only have to be told apart from the others in their own legend.
 * Checking all nine keys against each other sounds stricter but is actually
 * wrong: it demands separation between a severity level and a pipeline stage,
 * which never appear as alternatives to one another, and the only way to buy
 * that separation is to spend hue the real legends need. So: two legends.
 *
 * The pipeline deliberately reuses status fills where the meaning already
 * matches - amber is waiting on a person, green is done, red is refused - so
 * those appear in both sets. That overlap is the design, not an oversight. */
const LEGENDS = {
  severity: ["crit", "high", "med", "low", "info", "ok"],
  pipeline: ["stage-draft", "stage-sent", "med", "ok", "crit"],
};

/* `accent` is in no legend. It means interactive - buttons, links, focus, the
 * active nav item - and never encodes a level or a stage, so it is checked for
 * contrast but not for separation. The one rule it does owe: it must not be
 * confusable with `low`, which is the mistake the old blue accent made. */
const ACCENT_MUST_CLEAR = ["low"];

/* Pairs inside one legend that sit below KEY_SEP on purpose. An entry here is
 * a decision with a reason, not a tolerance. */
const EXCEPTIONS = [];

/* ── Checks ──────────────────────────────────────────────────────────────── */

const failures = [];
const rows = [];
const check = (ok, label, got, want) => {
  rows.push({ ok, label, got, want });
  if (!ok) failures.push(label + " - " + got + ", needs " + want);
};

function audit(name, t, surfaces) {
  rows.push({ heading: name });

  const inks = ["ink", "ink-2", "ink-3", "muted", "accent-text",
    "crit-ink", "high-ink", "med-ink", "low-ink", "info-ink", "ok-ink"];
  for (const ink of inks) {
    if (!t[ink]) continue;
    for (const s of surfaces) {
      const r = ratio(t[ink], t[s]);
      check(r >= TEXT, name + ": " + ink + " on " + s, r.toFixed(2), TEXT);
    }
  }

  // Every -ink must also clear its own tinted panel, which is where it is used.
  for (const sev of ["crit", "high", "med", "low", "info", "ok"]) {
    if (!t[sev + "-ink"] || !t[sev + "-subtle"]) continue;
    const r = ratio(t[sev + "-ink"], t[sev + "-subtle"]);
    check(r >= TEXT, name + ": " + sev + "-ink on " + sev + "-subtle", r.toFixed(2), TEXT);
  }
  const rSub = ratio(t["accent-text"], t["accent-subtle"]);
  check(rSub >= TEXT, name + ": accent-text on accent-subtle", rSub.toFixed(2), TEXT);

  // A filled button carries a white label in both themes: the dark fill is
  // lifted precisely so this still holds there.
  for (const fill of ["accent", "accent-hover"]) {
    const r = ratio(t["accent-on"] || "#ffffff", t[fill]);
    check(r >= TEXT, name + ": accent-on label on " + fill, r.toFixed(2), TEXT);
  }

  // Focus is the one thing that may never be invisible.
  for (const s of surfaces) {
    const r = ratio(t["accent"], t[s]);
    check(r >= NON_TEXT, name + ": focus ring on " + s, r.toFixed(2), NON_TEXT);
  }

  for (const s of ["surface", "page"]) {
    const r = ratio(t["accent-border"], t[s]);
    check(r >= EDGE, name + ": accent-border against " + s, r.toFixed(2), EDGE);
  }

  // Within a legend every pair is keyed against every other: a chart or a
  // chip strip shows them side by side, so any two being confusable loses
  // information, not just polish.
  for (const [legend, keys] of Object.entries(LEGENDS)) {
    for (let i = 0; i < keys.length; i++) {
      for (let j = i + 1; j < keys.length; j++) {
        const a = keys[i];
        const b = keys[j];
        if (!t[a] || !t[b]) continue;
        const w = worstSep(t[a], t[b]);
        const label = name + "/" + legend + ": " + a + " vs " + b;
        const excused = EXCEPTIONS.some(([x, y]) => (x === a && y === b) || (x === b && y === a));
        if (excused) {
          rows.push({ ok: true, label, got: w.toFixed(1) + " (exception)", want: "-" });
          continue;
        }
        check(w >= KEY_SEP, label + " (worst CVD)", w.toFixed(1), KEY_SEP);
      }
    }
  }

  for (const k of ACCENT_MUST_CLEAR) {
    if (!t[k]) continue;
    const w = worstSep(t["accent"], t[k]);
    check(w >= KEY_SEP, name + ": accent vs " + k + " (worst CVD)", w.toFixed(1), KEY_SEP);
  }
}

audit("light", light, ["page", "surface", "sunken", "inset"]);
audit("auth-dark", dark, ["page", "surface", "sunken", "inset"]);

// The rail is its own ground and is not covered by the surface loop.
rows.push({ heading: "navigation rail" });
for (const k of ["nav-text", "nav-dim", "nav-accent"]) {
  const r = ratio(light[k], light["nav"]);
  check(r >= TEXT, "rail: " + k + " on nav", r.toFixed(2), TEXT);
}
rows.push({
  ok: true,
  label: "rail: nav-border against nav",
  got: ratio(light["nav-border"], light["nav"]).toFixed(2),
  want: "-",
});

/* ── Output ──────────────────────────────────────────────────────────────── */

if (process.argv.includes("--table")) {
  for (const r of rows) {
    if (r.heading) {
      console.log("\n-- " + r.heading + " " + "-".repeat(Math.max(0, 58 - r.heading.length)));
      continue;
    }
    console.log("  " + (r.ok ? "ok  " : "FAIL") + " " + r.label.padEnd(52) + String(r.got).padStart(9) + "  min " + r.want);
  }
  console.log();
}

if (failures.length) {
  console.error("palette-check: " + failures.length + " failure(s)\n");
  for (const f of failures) console.error("  - " + f);
  console.error("\nIf one is a deliberate trade-off, add it to EXCEPTIONS with the reason.");
  process.exit(1);
}
const n = rows.filter((r) => !r.heading).length;
console.log("palette-check: " + n + " checks passed, " + EXCEPTIONS.length + " documented exception(s).");
