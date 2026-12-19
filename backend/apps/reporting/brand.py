"""The brand lockup, as markup a report can carry.

A second copy of the outlines in ``frontend/src/components/chrome/wordmark.tsx``
— deliberately, and the duplication is the cheaper half of the trade. A report
is rendered by Chromium against whatever fonts the host happens to have
(``services._render_pdf``), and ``"Noto Naskh Arabic"`` is a hope, not a
guarantee. Live Arabic text here would put the kasra at the mercy of a font
that may not be installed; outlines put it where IBM Plex Sans Arabic's own
GPOS anchor placed it, on every host. These two files are one artefact with
two homes: regenerate both together, by the procedure in
``frontend/README.md`` under Re-branding.
"""

from __future__ import annotations

from django.conf import settings

#: The ح of حِصنك, isolated form, fitted to a 20×20 box. Path data is one
#: token: wrapping it would change the glyph, so the line stays long.
MARK = (
    "M9.89 18.2Q6.87 18.2 5.2 16.67Q3.53 15.15 3.53 12.39Q3.53 10.31 4.94 8.77Q6.36 7.23 9.55 6.15L13.73 4.76V4.66L6.33 4.45V5.97H4.22V4.41Q4.22 3.02 4.96 2.36Q5.71 1.71 7.31 1.81L15.37 2.31V6.45L10.53 7.92Q9.18 8.31 8.25 8.7Q7.31 9.08 6.73 9.54Q6.15 10 5.88 10.56Q5.61 11.12 5.61 11.87V12.2Q5.61 13.78 6.64 14.62Q7.66 15.46 10.01 15.46Q11.44 15.46 12.73 14.93Q14.02 14.4 15.04 13.4L16.47 15.54Q15.18 16.85 13.51 17.53Q11.84 18.2 9.89 18.2Z"  # noqa: E501
)

#: حِصنك. The box is 981 units tall against a 1000-unit em; the 241 units
#: below the baseline are the kasra's, which is why it is not cropped here.
WORDMARK_VIEWBOX = "0 0 2775 981"
WORDMARK_LETTERS = (
    "M386 752Q278 752 204.5 740.5Q131 729 85.5 702.5Q40 676 20 633Q0 590 0 528Q0 488 10.5 441.5Q21 395 41 347L127 372Q109 409 99 442Q89 475 89 501Q89 531 101.5 552Q114 573 142 586Q170 599 214.5 605Q259 611 323 611H463Q531 611 575.5 607.5Q620 604 646 595.5Q672 587 682 572Q692 557 692 534V0H798V534Q798 609 880 609H911V713L884 740Q806 740 761.5 710Q717 680 703 615H698Q690 654 671 680Q652 706 615.5 722Q579 738 523 745Q467 752 386 752ZM299 439 452 366 450 360H375Q340 360 321 345Q302 330 302 292Q302 261 322.5 239.5Q343 218 386 193L450 155L484 212L365 280L367 287H444Q478 287 496 301Q514 315 514 347Q514 382 496.5 403Q479 424 437 445L330 499Z M884 636 911 609H942Q1024 609 1024 534V387H1122V534Q1122 609 1197 609H1235V713L1208 740Q1131 740 1090 710Q1049 680 1035 616H1030Q1017 682 983.5 711Q950 740 884 740ZM1064 295Q1040 295 1024.5 280.5Q1009 266 1009 234Q1009 201 1024.5 186.5Q1040 172 1064 172H1081Q1105 172 1120.5 186.5Q1136 201 1136 234Q1136 266 1120.5 280.5Q1105 295 1081 295Z M2114 740Q2078 740 2048.5 732Q2019 724 1993 703Q1932 740 1821 740H1532Q1455 740 1414 710Q1373 680 1359 616H1354Q1341 682 1307.5 711Q1274 740 1208 740V636L1235 609H1266Q1348 609 1348 534V467H1446V534Q1446 583 1475 599L1521 519Q1557 456 1594 413Q1631 370 1671 343.5Q1711 317 1755 305Q1799 293 1848 293Q1960 293 2017.5 354Q2075 415 2075 524Q2075 547 2072.5 567.5Q2070 588 2065 605Q2077 607 2089 608Q2101 609 2114 609H2141V713ZM1821 609Q1910 609 1947 590.5Q1984 572 1984 521Q1984 472 1955 448Q1926 424 1863 424H1833Q1789 424 1756 428.5Q1723 433 1695.5 445.5Q1668 458 1645 480.5Q1622 503 1599 538L1556 603L1559 609Z M2114 636 2141 609H2200Q2252 609 2295 607Q2338 605 2377 598.5Q2416 592 2455.5 579Q2495 566 2542 543L2595 517V512L2439 479L2271 437V516H2170V439Q2170 317 2282 317Q2289 317 2297 317.5Q2305 318 2315.5 320Q2326 322 2341 325.5Q2356 329 2377 335L2585 389Q2630 400 2673.5 406Q2717 412 2756 412H2775V544H2696L2590 613Q2525 655 2474 680.5Q2423 706 2377.5 719Q2332 732 2289.5 736Q2247 740 2200 740H2114Z"  # noqa: E501
)
WORDMARK_KASRA = "M2603 871 2363 981 2336 922 2575 811Z"


def lockup(*, arabic: bool) -> str:
    """The mark and the name, as an HTML fragment for the report cover.

    Latin stays live text for the same reason it does in the console: there
    is no mark to lose, and no font on earth fails at ``Hisnak``.
    """
    name = (
        f'<svg class="brand-word" viewBox="{WORDMARK_VIEWBOX}" role="img" '
        f'aria-label="{settings.BRAND["name_ar"]}">'
        f'<path d="{WORDMARK_LETTERS}" fill="currentColor"/>'
        f'<path d="{WORDMARK_KASRA}" fill="var(--accent)"/>'
        "</svg>"
        if arabic
        else f'<span class="brand-word-text">{settings.BRAND["name"]}</span>'
    )
    return (
        '<div class="brand">'
        f'<svg class="brand-mark" viewBox="0 0 20 20" aria-hidden="true">'
        f'<path d="{MARK}" fill="currentColor"/></svg>'
        f"{name}"
        "</div>"
    )
