import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { IBM_Plex_Mono, IBM_Plex_Sans, IBM_Plex_Sans_Arabic } from "next/font/google";
import { LOCALES, dirOf, isLocale, makeT } from "@/i18n";
import Script from "next/script";
import { RAIL_INIT_SCRIPT } from "@/components/chrome/nav";
import "../globals.css";

/* Type system.
 *
 * Three faces, one designed family: IBM Plex Sans, its Arabic companion and
 * Plex Mono. Hierarchy comes from weight and tracking, not from a second
 * typeface — a serif display over a product UI read as a printed document
 * rather than a tool.
 *
 * Mono is reserved for identifiers and figures, where it is functional: it
 * is what makes a homoglyph or an inserted hyphen visible.
 *
 * Keeping the set this small is also the cheapest performance win
 * available: three families, no serif, no separate display face. */

const plexSans = IBM_Plex_Sans({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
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
      className={`${plexSans.variable} ${plexArabic.variable} ${plexMono.variable}`}
    >
      <head>
        {/* Applies the stored nav-rail width before first paint, so the
            rail never flashes open then snaps shut. ~90 bytes inline, no
            network request, and it runs before the body exists.

            `next/script` rather than a bare <script>: React does not run a
            script element it renders on the client, and says so loudly in
            the console. The element worked — it is in the server-rendered
            HTML, which is the only pass that matters for this — but a
            warning nobody can act on is a warning everybody learns to
            scroll past. `beforeInteractive` is Next's name for exactly
            this: injected into the initial HTML, run before hydration. */}
        <Script id="rail-init" strategy="beforeInteractive">
          {RAIL_INIT_SCRIPT}
        </Script>
      </head>
      <body>{children}</body>
    </html>
  );
}
