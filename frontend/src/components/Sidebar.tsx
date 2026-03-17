"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const NAV_ITEMS = [
  { href: "/", label: "Overview" },
  { href: "/spending", label: "Spending" },
  { href: "/investments", label: "Investments" },
  { href: "/retirement", label: "Retirement" },
  { href: "/alerts", label: "Alerts" },
  { href: "/chat", label: "AI Chat" },
  { href: "/settings", label: "Settings" },
];

export function Sidebar() {
  const pathname = usePathname();
  return (
    <aside className="w-52 shrink-0 border-r min-h-screen py-6 px-4 bg-background">
      <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground mb-6 px-2">
        FinanceDash
      </p>
      <nav className="space-y-1">
        {NAV_ITEMS.map(({ href, label }) => (
          <Link
            key={href}
            href={href}
            className={`block rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
              pathname === href
                ? "bg-primary text-primary-foreground"
                : "text-muted-foreground hover:bg-muted hover:text-foreground"
            }`}
          >
            {label}
          </Link>
        ))}
      </nav>
    </aside>
  );
}
