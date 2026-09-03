import type { Metadata, Viewport } from "next";
import { Archivo, Barlow_Condensed, JetBrains_Mono } from "next/font/google";
import "./globals.css";

/**
 * Typography.
 *
 * Barlow Condensed carries every label and heading: condensed grotesques are
 * the native voice of timing graphics and instrument silkscreen, and the
 * narrow set width is what lets a label sit above a value without stealing
 * horizontal space from data.
 *
 * Archivo handles running prose. JetBrains Mono carries every number, because
 * a lap time that changes width as its digits change is unreadable at a glance.
 */
const display = Barlow_Condensed({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  variable: "--font-display",
  display: "swap",
});

const sans = Archivo({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  variable: "--font-sans",
  display: "swap",
});

const mono = JetBrains_Mono({
  subsets: ["latin"],
  weight: ["400", "500"],
  variable: "--font-mono",
  display: "swap",
});

export const metadata: Metadata = {
  title: {
    default: "Race Intelligence",
    template: "%s · Race Intelligence",
  },
  description:
    "Simulation, strategy and telemetry intelligence for modern motorsport. " +
    "Quasi-steady-state lap modelling, tyre degradation, Monte Carlo race " +
    "prediction and strategy optimisation.",
};

export const viewport: Viewport = {
  themeColor: "#08090A",
  width: "device-width",
  initialScale: 1,
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html
      lang="en"
      className={`${display.variable} ${sans.variable} ${mono.variable}`}
    >
      <body className="font-sans antialiased">{children}</body>
    </html>
  );
}
