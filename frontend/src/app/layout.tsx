import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";

import { FiltersProvider } from "@/components/filters";
import { AppShell } from "@/components/shell";

import "./globals.css";

const geistSans = Geist({ variable: "--font-geist-sans", subsets: ["latin"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "HengSeng AI — Sentiment & Price Intelligence",
  description: "AI agents for HKEX and KRX social sentiment, news intelligence and next-session price prediction.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className="dark">
      <body className={`${geistSans.variable} ${geistMono.variable} antialiased`}>
        <FiltersProvider>
          <AppShell>{children}</AppShell>
        </FiltersProvider>
      </body>
    </html>
  );
}
