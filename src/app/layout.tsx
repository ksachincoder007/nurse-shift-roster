import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";

export const metadata: Metadata = {
  title: "Nurse & Shift Roster Optimizer · Python backend",
  description:
    "Python constraint-optimization backend for 14-day hospital nurse rostering: plain backtracking, forward checking + LCV, hill climbing, genetic algorithm and simulated annealing with hard-constraint validation and fairness scoring.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body className="bg-[#060d18] text-slate-200 antialiased selection:bg-cyan-400/30">
        {children}
      </body>
    </html>
  );
}
