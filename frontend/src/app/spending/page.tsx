"use client";

import { useState } from "react";
import {
  useSpendingSummary,
  useSpendingTrends,
  useAnnualSpending,
  useSpendingByAccount,
  AccountSpending,
} from "@/lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  Cell,
} from "recharts";

const CATEGORY_COLORS: Record<string, string> = {
  groceries: "#4ade80",
  dining: "#f97316",
  transport: "#60a5fa",
  subscriptions: "#a78bfa",
  utilities: "#facc15",
  healthcare: "#f43f5e",
  entertainment: "#fb923c",
  shopping: "#34d399",
  travel: "#38bdf8",
  income: "#86efac",
  transfer: "#cbd5e1",
  other: "#94a3b8",
};

const MONTH_NAMES = [
  "Jan", "Feb", "Mar", "Apr", "May", "Jun",
  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
];

const AVAILABLE_YEARS = [2024, 2025, 2026];

function fmt(n: number) {
  return `$${Math.abs(n).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function AccountBreakdownCard({ accounts }: { accounts: AccountSpending[] }) {
  if (!accounts || accounts.length === 0) {
    return <p className="text-muted-foreground text-sm">No account data for this period.</p>;
  }
  return (
    <div className="space-y-4">
      {accounts.map((acct) => {
        const topCats = Object.entries(acct.by_category)
          .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]))
          .slice(0, 5);
        return (
          <div key={acct.account_id} className="border rounded-lg p-4">
            <div className="flex items-center justify-between mb-2">
              <div>
                <span className="font-medium">{acct.account_name}</span>
                {acct.official_name && acct.official_name !== acct.account_name && (
                  <span className="text-xs text-muted-foreground ml-2">{acct.official_name}</span>
                )}
                <span className="ml-2 text-xs bg-muted text-muted-foreground px-2 py-0.5 rounded capitalize">
                  {acct.account_type ?? "account"}
                </span>
              </div>
              <span className="font-semibold text-sm">{fmt(acct.total_amount)}</span>
            </div>
            <div className="grid grid-cols-2 gap-x-6 gap-y-1 text-sm">
              {topCats.map(([cat, amt]) => (
                <div key={cat} className="flex items-center justify-between">
                  <span className="flex items-center gap-1.5 capitalize text-muted-foreground">
                    <span
                      className="inline-block w-2.5 h-2.5 rounded-full"
                      style={{ background: CATEGORY_COLORS[cat] ?? CATEGORY_COLORS.other }}
                    />
                    {cat}
                  </span>
                  <span>{fmt(amt)}</span>
                </div>
              ))}
            </div>
          </div>
        );
      })}
    </div>
  );
}

export default function SpendingPage() {
  const now = new Date();
  const [selectedYear, setSelectedYear] = useState(now.getFullYear());
  // 0 = full year view; 1-12 = specific month
  const [selectedMonth, setSelectedMonth] = useState<number>(0);

  const isMonthView = selectedMonth > 0;

  // Annual view data
  const { data: annual, isLoading: annualLoading } = useAnnualSpending(selectedYear);
  // Monthly view data
  const { data: monthly, isLoading: monthlyLoading } = useSpendingSummary(
    selectedYear,
    selectedMonth || now.getMonth() + 1
  );
  const { data: trends } = useSpendingTrends(
    selectedYear,
    selectedMonth || now.getMonth() + 1
  );
  // Per-account breakdown
  const { data: byAccount, isLoading: accountLoading } = useSpendingByAccount(
    selectedYear,
    selectedMonth || undefined
  );

  // Chart data for annual 12-month bar chart
  const annualChartData = annual?.months.map((m) => ({
    name: m.month_name,
    amount: Math.abs(m.total_amount),
  })) ?? [];

  // Chart data for monthly category bar chart
  const categoryData = isMonthView && monthly
    ? Object.entries(monthly.by_category ?? {}).map(([name, value]) => ({
        name,
        amount: Math.abs(value as number),
      }))
    : annual
    ? Object.entries(annual.by_category ?? {}).map(([name, value]) => ({
        name,
        amount: Math.abs(value as number),
      }))
    : [];

  const totalLabel = isMonthView
    ? `${MONTH_NAMES[(selectedMonth - 1)]} ${selectedYear}`
    : `${selectedYear} (Full Year)`;

  const totalAmount = isMonthView
    ? Math.abs(monthly?.total_amount ?? 0)
    : Math.abs(annual?.total_amount ?? 0);

  const isLoading = isMonthView ? monthlyLoading : annualLoading;

  return (
    <main className="p-6 space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold">Spending Analysis</h1>

        {/* Controls */}
        <div className="flex items-center gap-3 flex-wrap">
          {/* Year selector */}
          <div className="flex rounded-md border overflow-hidden text-sm">
            {AVAILABLE_YEARS.map((y) => (
              <button
                key={y}
                onClick={() => setSelectedYear(y)}
                className={`px-3 py-1.5 transition-colors ${
                  selectedYear === y
                    ? "bg-primary text-primary-foreground font-medium"
                    : "hover:bg-muted"
                }`}
              >
                {y}
              </button>
            ))}
          </div>

          {/* Month selector */}
          <div className="flex rounded-md border overflow-hidden text-sm">
            <button
              onClick={() => setSelectedMonth(0)}
              className={`px-3 py-1.5 transition-colors ${
                selectedMonth === 0
                  ? "bg-primary text-primary-foreground font-medium"
                  : "hover:bg-muted"
              }`}
            >
              All Year
            </button>
            {MONTH_NAMES.map((name, i) => (
              <button
                key={i + 1}
                onClick={() => setSelectedMonth(i + 1)}
                className={`px-2.5 py-1.5 transition-colors border-l ${
                  selectedMonth === i + 1
                    ? "bg-primary text-primary-foreground font-medium"
                    : "hover:bg-muted"
                }`}
              >
                {name}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Summary stat */}
      <Card>
        <CardContent className="pt-4 pb-3">
          <p className="text-sm text-muted-foreground">Total Spending — {totalLabel}</p>
          {isLoading ? (
            <p className="text-muted-foreground text-sm mt-1">Loading…</p>
          ) : (
            <p className="text-3xl font-bold mt-1">{fmt(totalAmount)}</p>
          )}
        </CardContent>
      </Card>

      {/* Annual: 12-month bar chart */}
      {!isMonthView && (
        <Card>
          <CardHeader>
            <CardTitle>Monthly Totals — {selectedYear}</CardTitle>
          </CardHeader>
          <CardContent>
            {annualLoading ? (
              <p className="text-muted-foreground">Loading…</p>
            ) : (
              <ResponsiveContainer width="100%" height={280}>
                <BarChart data={annualChartData}>
                  <XAxis dataKey="name" tick={{ fontSize: 12 }} />
                  <YAxis tickFormatter={(v) => `$${v}`} width={70} />
                  <Tooltip formatter={(v) => [fmt(v as number), "Spending"]} />
                  <Bar dataKey="amount" fill="#60a5fa" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>
      )}

      {/* Category breakdown */}
      <Card>
        <CardHeader>
          <CardTitle>By Category — {totalLabel}</CardTitle>
        </CardHeader>
        <CardContent>
          {isLoading ? (
            <p className="text-muted-foreground">Loading…</p>
          ) : categoryData.length === 0 ? (
            <p className="text-muted-foreground">No spending data for this period.</p>
          ) : (
            <div className="space-y-4">
              <ResponsiveContainer width="100%" height={260}>
                <BarChart data={categoryData} layout="vertical">
                  <XAxis type="number" tickFormatter={(v) => `$${v}`} tick={{ fontSize: 11 }} />
                  <YAxis type="category" dataKey="name" width={95} tick={{ fontSize: 12 }} />
                  <Tooltip formatter={(v) => [fmt(v as number), "Amount"]} />
                  <Bar dataKey="amount" radius={[0, 4, 4, 0]}>
                    {categoryData.map((entry) => (
                      <Cell
                        key={entry.name}
                        fill={CATEGORY_COLORS[entry.name] ?? CATEGORY_COLORS.other}
                      />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>

              {/* Category totals table */}
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b text-muted-foreground">
                    <th className="text-left pb-2">Category</th>
                    <th className="text-right pb-2">Amount</th>
                    <th className="text-right pb-2">Share</th>
                  </tr>
                </thead>
                <tbody>
                  {categoryData
                    .sort((a, b) => b.amount - a.amount)
                    .map((row) => (
                      <tr key={row.name} className="border-b last:border-0">
                        <td className="py-1.5 flex items-center gap-2 capitalize">
                          <span
                            className="inline-block w-2.5 h-2.5 rounded-full"
                            style={{ background: CATEGORY_COLORS[row.name] ?? CATEGORY_COLORS.other }}
                          />
                          {row.name}
                        </td>
                        <td className="text-right py-1.5">{fmt(row.amount)}</td>
                        <td className="text-right py-1.5 text-muted-foreground">
                          {totalAmount > 0 ? `${((row.amount / totalAmount) * 100).toFixed(1)}%` : "—"}
                        </td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Per-account breakdown */}
      <Card>
        <CardHeader>
          <CardTitle>Spending by Account — {totalLabel}</CardTitle>
        </CardHeader>
        <CardContent>
          {accountLoading ? (
            <p className="text-muted-foreground">Loading…</p>
          ) : (
            <AccountBreakdownCard accounts={byAccount ?? []} />
          )}
        </CardContent>
      </Card>

      {/* Month-over-Month trends (only in monthly view) */}
      {isMonthView && Array.isArray(trends) && (trends as unknown[]).length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle>Month-over-Month Trends</CardTitle>
          </CardHeader>
          <CardContent>
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b text-muted-foreground">
                  <th className="text-left pb-2">Category</th>
                  <th className="text-right pb-2">This Month</th>
                  <th className="text-right pb-2">Last Month</th>
                  <th className="text-right pb-2">Change</th>
                </tr>
              </thead>
              <tbody>
                {(
                  trends as {
                    category: string;
                    total_amount: number;
                    prev_month_amount: number;
                    pct_change: number;
                    trend_direction: string;
                  }[]
                ).map((t) => (
                  <tr key={t.category} className="border-b last:border-0">
                    <td className="py-2 capitalize">{t.category}</td>
                    <td className="text-right py-2">{fmt(t.total_amount)}</td>
                    <td className="text-right py-2">{fmt(t.prev_month_amount)}</td>
                    <td
                      className={`text-right py-2 font-medium ${
                        t.trend_direction === "up" ? "text-red-500" : "text-green-500"
                      }`}
                    >
                      {t.trend_direction === "up" ? "▲" : "▼"} {Math.abs(t.pct_change).toFixed(1)}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}
    </main>
  );
}
