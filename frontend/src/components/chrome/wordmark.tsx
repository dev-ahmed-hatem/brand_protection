import type { Locale } from "@/i18n";
import { cn } from "@/components/ui/primitives";
import { OPERATOR } from "@/lib/brand";

/* ──────────────────────────────────────────────────────────────────────────
 * The brand: the ح monogram and the حِصنك wordmark.
 *
 * The Arabic wordmark is outlined paths rather than live text, and the kasra
 * is the whole reason. A harakat mark is placed by the font's own GPOS anchor,
 * so it lands correctly only where that exact font is present. The console has
 * IBM Plex Sans Arabic; the report PDF renders through headless Chromium
 * against whatever happens to be installed on the host
 * (`backend/apps/reporting/services.py`), and there the mark is a coin flip —
 * missing, mispositioned, or colliding with the ح. Outlines remove the
 * question. These paths were shaped once with HarfBuzz against IBM Plex Sans
 * Arabic SemiBold, so the kasra sits exactly where the typeface's designer
 * anchored it, in every renderer.
 *
 * The second reason is clipping. Every slot the wordmark lands in is a
 * `leading-none` box, and a line box one em tall has nothing below the
 * baseline. The viewBox carries all 241 units of mark descent, so the box
 * brings its own room rather than borrowing the line's.
 *
 * The kasra is a separate path because it is the one part of the mark that is
 * deliberately not the text colour — see `.kasra` in `globals.css`.
 *
 * Latin stays live text: `Hisnak` has no mark to lose, and real text selects,
 * searches and reflows. Regenerating these paths is a font-tooling job, not an
 * edit — the method is in `frontend/README.md` under Re-branding.
 * ───────────────────────────────────────────────────────────────────────── */

/** The ح of حِصنك, isolated form, optically fitted to a 20×20 box. */
const MARK =
  "M9.89 18.2Q6.87 18.2 5.2 16.67Q3.53 15.15 3.53 12.39Q3.53 10.31 4.94 8.77Q6.36 7.23 9.55 6.15L13.73 4.76V4.66L6.33 4.45V5.97H4.22V4.41Q4.22 3.02 4.96 2.36Q5.71 1.71 7.31 1.81L15.37 2.31V6.45L10.53 7.92Q9.18 8.31 8.25 8.7Q7.31 9.08 6.73 9.54Q6.15 10 5.88 10.56Q5.61 11.12 5.61 11.87V12.2Q5.61 13.78 6.64 14.62Q7.66 15.46 10.01 15.46Q11.44 15.46 12.73 14.93Q14.02 14.4 15.04 13.4L16.47 15.54Q15.18 16.85 13.51 17.53Q11.84 18.2 9.89 18.2Z";

/** حِصنك. Baseline sits 740 of 981 units down; the rest is the kasra. */
const WORDMARK = {
  viewBox: "0 0 2775 981",
  letters:
    "M386 752Q278 752 204.5 740.5Q131 729 85.5 702.5Q40 676 20 633Q0 590 0 528Q0 488 10.5 441.5Q21 395 41 347L127 372Q109 409 99 442Q89 475 89 501Q89 531 101.5 552Q114 573 142 586Q170 599 214.5 605Q259 611 323 611H463Q531 611 575.5 607.5Q620 604 646 595.5Q672 587 682 572Q692 557 692 534V0H798V534Q798 609 880 609H911V713L884 740Q806 740 761.5 710Q717 680 703 615H698Q690 654 671 680Q652 706 615.5 722Q579 738 523 745Q467 752 386 752ZM299 439 452 366 450 360H375Q340 360 321 345Q302 330 302 292Q302 261 322.5 239.5Q343 218 386 193L450 155L484 212L365 280L367 287H444Q478 287 496 301Q514 315 514 347Q514 382 496.5 403Q479 424 437 445L330 499Z M884 636 911 609H942Q1024 609 1024 534V387H1122V534Q1122 609 1197 609H1235V713L1208 740Q1131 740 1090 710Q1049 680 1035 616H1030Q1017 682 983.5 711Q950 740 884 740ZM1064 295Q1040 295 1024.5 280.5Q1009 266 1009 234Q1009 201 1024.5 186.5Q1040 172 1064 172H1081Q1105 172 1120.5 186.5Q1136 201 1136 234Q1136 266 1120.5 280.5Q1105 295 1081 295Z M2114 740Q2078 740 2048.5 732Q2019 724 1993 703Q1932 740 1821 740H1532Q1455 740 1414 710Q1373 680 1359 616H1354Q1341 682 1307.5 711Q1274 740 1208 740V636L1235 609H1266Q1348 609 1348 534V467H1446V534Q1446 583 1475 599L1521 519Q1557 456 1594 413Q1631 370 1671 343.5Q1711 317 1755 305Q1799 293 1848 293Q1960 293 2017.5 354Q2075 415 2075 524Q2075 547 2072.5 567.5Q2070 588 2065 605Q2077 607 2089 608Q2101 609 2114 609H2141V713ZM1821 609Q1910 609 1947 590.5Q1984 572 1984 521Q1984 472 1955 448Q1926 424 1863 424H1833Q1789 424 1756 428.5Q1723 433 1695.5 445.5Q1668 458 1645 480.5Q1622 503 1599 538L1556 603L1559 609Z M2114 636 2141 609H2200Q2252 609 2295 607Q2338 605 2377 598.5Q2416 592 2455.5 579Q2495 566 2542 543L2595 517V512L2439 479L2271 437V516H2170V439Q2170 317 2282 317Q2289 317 2297 317.5Q2305 318 2315.5 320Q2326 322 2341 325.5Q2356 329 2377 335L2585 389Q2630 400 2673.5 406Q2717 412 2756 412H2775V544H2696L2590 613Q2525 655 2474 680.5Q2423 706 2377.5 719Q2332 732 2289.5 736Q2247 740 2200 740H2114Z",
  kasra: "M2603 871 2363 981 2336 922 2575 811Z",
} as const;

/** The brand mark on its own. Pass a size: it carries none of its own. */
export function BrandMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 20 20" aria-hidden fill="currentColor" className={cn("shrink-0", className)}>
      <path d={MARK} />
    </svg>
  );
}

/** The name. Outlined in Arabic, live text in Latin; both sized by the
 *  `subhead` step, which the type scale names as the wordmark's slot.
 *
 *  `decorative` is for the one case where an ancestor already carries the
 *  name: the nav rail's link labels itself, because when the rail collapses
 *  the wordmark is hidden and only the mark is left to click. */
export function BrandWordmark({
  locale,
  className,
  decorative = false,
}: {
  locale: Locale;
  className?: string;
  decorative?: boolean;
}) {
  if (locale !== "ar") {
    return (
      <span className={cn("display text-subhead leading-none", className)}>{OPERATOR.name}</span>
    );
  }
  return (
    <svg
      viewBox={WORDMARK.viewBox}
      role={decorative ? undefined : "img"}
      aria-hidden={decorative || undefined}
      aria-label={decorative ? undefined : OPERATOR.nameAr}
      /* Height in em against the subhead step, so the outlines sit at exactly
         the size live text would have: the font is drawn on a 1000-unit em and
         the box is 981 of those units tall. */
      className={cn("display h-[0.981em] w-auto shrink-0 text-subhead", className)}
    >
      <path d={WORDMARK.letters} fill="currentColor" />
      <path d={WORDMARK.kasra} className="kasra" />
    </svg>
  );
}
