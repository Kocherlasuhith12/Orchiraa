import type { Metadata } from "next";
import { Inter, JetBrains_Mono } from "next/font/google";
import "./globals.css";

const font = Inter({ subsets: ["latin"], variable: "--font-inter" });
const mono = JetBrains_Mono({ subsets: ["latin"], weight: ["500"], variable: "--font-mono-face" });

export const metadata: Metadata = {
  title: "Orchiraa · Multiple agents. One intelligence.",
  description: "Plan, research, verify and report with a team of AI agents.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${font.variable} ${mono.variable}`}>
      <body>{children}</body>
    </html>
  );
}
