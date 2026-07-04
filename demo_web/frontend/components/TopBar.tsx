"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

const TABS = [
  { href: "/customer", label: "💬 Customer" },
  { href: "/services", label: "🔒 Internal" },
];

export default function TopBar() {
  const pathname = usePathname();
  const [theme, setTheme] = useState<"light" | "dark" | null>(null);

  useEffect(() => {
    const saved = localStorage.getItem("honda-theme") as "light" | "dark" | null;
    if (saved) {
      setTheme(saved);
      document.documentElement.setAttribute("data-theme", saved);
    }
  }, []);

  function toggle() {
    const cur =
      theme ??
      (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    const next = cur === "dark" ? "light" : "dark";
    setTheme(next);
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("honda-theme", next);
  }

  return (
    <header className="mb-6 flex flex-wrap items-center justify-between gap-4">
      <div className="flex items-center gap-3">
        <div className="grid h-10 w-10 place-items-center rounded-[11px] bg-hred font-extrabold text-white shadow-h">
          H
        </div>
        <div>
          <h1 className="m-0 text-[15px] font-bold tracking-tight text-ink">
            Honda Entitlement Resolver
          </h1>
          <p className="m-0 text-[12.5px] text-muted">AI Support Console</p>
        </div>
      </div>

      <div className="flex items-center gap-2.5">
        <nav className="inline-flex gap-0.5 rounded-[11px] border border-hborder bg-surface2 p-[3px]">
          {TABS.map((t) => {
            const active = pathname === t.href || (t.href === "/customer" && pathname === "/");
            return (
              <Link
                key={t.href}
                href={t.href}
                className={`rounded-lg px-3.5 py-1.5 text-[13px] font-semibold transition-colors ${
                  active
                    ? "bg-surface text-ink shadow-h"
                    : "text-muted hover:text-ink"
                }`}
              >
                {t.label}
              </Link>
            );
          })}
        </nav>
        <button
          onClick={toggle}
          title="Toggle light/dark theme"
          aria-label="Toggle light/dark theme"
          className="h-[38px] w-[38px] rounded-[10px] border border-hborder bg-surface text-[16px] text-muted transition-colors hover:border-hborderStrong hover:text-ink"
        >
          ◐
        </button>
      </div>
    </header>
  );
}
