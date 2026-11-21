import type { Metadata } from "next";
import { notFound } from "next/navigation";
import {
  Amiri,
  IBM_Plex_Mono,
  IBM_Plex_Sans,
  IBM_Plex_Sans_Arabic,
  Source_Serif_4,
} from "next/font/google";
import { LOCALES, dirOf, isLocale, makeT } from "@/i18n";
import "../globals.css";

/* Type system.
 *
 * IBM Plex Sans / Plex Sans Arabic / Plex Mono are one designed family, so
 * the Arabic body is drawn against the Latin rather than merely substituted
 * — which matters when the same table is read in both directions.
 *
 * Display is a serif in both scripts, and that pairing is the point:
 * Source Serif 4 for Latin, Amiri for Arabic. Amiri is a Naskh book face,
 * so the Arabic gets the same serif-display-over-sans-body tension the
 * Latin has instead of setting headings and body in one sans. Its metrics
 * differ enough from Source Serif that the Arabic display size and leading
 * are tuned separately — see the Arabic block in globals.css. */

const plexSans = IBM_Plex_Sans({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  variable: "--font-plex-sans",
  display: "swap",
});

const plexArabic = IBM_Plex_Sans_Arabic({
  subsets: ["arabic"],
  weight: ["400", "500", "600"],
  variable: "--font-plex-arabic",
  display: "swap",
});

const plexMono = IBM_Plex_Mono({
  subsets: ["latin"],
  weight: ["400", "500"],
  variable: "--font-plex-mono",
  display: "swap",
});

const sourceSerif = Source_Serif_4({
  subsets: ["latin"],
  weight: ["400", "600", "700"],
  style: ["normal", "italic"],
  variable: "--font-source-serif",
  display: "swap",
});

/** Arabic display face. Only 400 and 700 exist; display uses 700. */
const amiri = Amiri({
  subsets: ["arabic", "latin"],
  weight: ["400", "700"],
  variable: "--font-amiri",
  display: "swap",
});

export async function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

export async function generateMetadata({
  params,
}: {
  params: Promise<{ locale: string }>;
}): Promise<Metadata> {
  const { locale } = await params;
  if (!isLocale(locale)) return {};
  const t = makeT(locale);
  return {
    title: `${t("app.name")} — ${t("app.tagline")}`,
    description: t("portal.subtitle"),
  };
}

export default async function LocaleLayout({
  children,
  params,
}: {
  children: React.ReactNode;
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();

  return (
    <html
      lang={locale}
      dir={dirOf(locale)}
      className={`${plexSans.variable} ${plexArabic.variable} ${plexMono.variable} ${sourceSerif.variable} ${amiri.variable}`}
    >
      <body>{children}</body>
    </html>
  );
}
