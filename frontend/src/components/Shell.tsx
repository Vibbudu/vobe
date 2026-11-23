"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Moon, Sun } from "lucide-react";
import { useActiveBuilder } from "@/components/BuilderContext";

const NAV_ITEMS = [
  { href: "/", label: "Matches" },
  { href: "/onboard", label: "Onboard" },
  { href: "/screen", label: "Screen" },
  { href: "/intros", label: "Intros" },
  { href: "/evals", label: "Evals" },
];

export function Shell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { builders, activeId, setActiveId, loading } = useActiveBuilder();
  const [dark, setDark] = useState(false);

  useEffect(() => {
    const saved = window.localStorage.getItem("vobe_theme");
    const isDark = saved === "dark";
    setDark(isDark);
    document.documentElement.classList.toggle("dark", isDark);
  }, []);

  const toggleTheme = () => {
    const next = !dark;
    setDark(next);
    document.documentElement.classList.toggle("dark", next);
    window.localStorage.setItem("vobe_theme", next ? "dark" : "light");
  };

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <header className="border-b border-hairline bg-surface">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-6">
            <Link href="/" className="flex items-center gap-2">
              <span className="inline-block h-2.5 w-2.5 bg-ink" />
              <span className="font-mono text-sm font-semibold tracking-wider">VOBE</span>
            </Link>

            <nav className="flex items-center gap-1">
              {NAV_ITEMS.map((item) => {
                const active = pathname === item.href;
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    className={`px-2.5 py-1 text-xs font-medium transition-colors ${
                      active
                        ? "border border-ink bg-ink text-surface"
                        : "border border-transparent text-muted hover:border-hairline hover:text-ink"
                    }`}
                  >
                    {item.label}
                  </Link>
                );
              })}
            </nav>
          </div>

          <div className="flex items-center gap-2">
            <label htmlFor="builder-switcher" className="sr-only">
              Active builder
            </label>
            <select
              id="builder-switcher"
              value={activeId}
              onChange={(e) => setActiveId(e.target.value)}
              disabled={loading || builders.length === 0}
              className="h-8 max-w-[230px] border border-hairline bg-canvas px-2.5 font-mono text-xs text-ink focus:border-ink focus:outline-none"
            >
              {builders.length === 0 ? (
                <option value="">No builders loaded</option>
              ) : (
                builders.map((b) => (
                  <option key={b.id} value={b.id}>
                    @{b.github_username} ({b.archetype})
                  </option>
                ))
              )}
            </select>

            <button
              type="button"
              onClick={toggleTheme}
              aria-label="Toggle color theme"
              className="flex h-8 w-8 items-center justify-center border border-hairline bg-canvas text-ink hover:border-ink"
            >
              {dark ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-6 sm:px-6">{children}</main>
    </div>
  );
}
