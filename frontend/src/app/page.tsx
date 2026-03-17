"use client";

import {
  useNetWorth,
  useSpendingSummary,
  useAnnualSpending,
  usePortfolio,
  useAlerts,
} from "@/lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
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

function fmt(n: number) {
  const abs = Math.abs(n);
  if (abs >= 1_000_000) return `$${(abs / 1_000_000).toFixed(2)}M`;
  if (abs >= 1_000) return `$${(abs / 1_000).toFixed(1)}k`;
  return `$${abs.toLocaleString(undefined, { minimumFractionDigits: 0, maximumFractionDigits: 0 })}`;
}

function fmtFull(n: number) {
  return `$${Math.abs(n).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function StatCard({
  label,
  value,
  sub,
  subColor,
  loading,
}: {
  label: string;
  value: string;
  sub?: string;
  subColor?: string;
  loading?: boolean;
}) {
  return (
    <Card>
      <CardContent className="pt-5 pb-4">
        <p className="text-sm text-muted-foreground">{label}</p>
        <p className="text-2xl font-bold mt-1">{loading ? "—" : value}</p>
        {sub && (
          <p className={`text-xs mt-0.5 ${subColor ?? "text-muted-foreground"}`}>{sub}</p>
        )}
      </CardContent>
    </Card>
  );
}

export default function OverviewPage() {
  const now = new Date();
  const currentYear = now.getFullYear();
  const currentMonth = now.getMonth() + 1;

  const { data: netWorth, isLoading: nwLoading } = useNetWorth();
  const { data: portfolio } = usePortfolio();
  const { data: alerts } = useAlerts();
  const { data: thisMonth } = useSpendingSummary(currentYear, currentMonth);

  // Annual data for 3 years
  const { data: annual2024 } = useAnnualSpending(2024);
  const { data: annual2025 } = useAnnualSpending(2025);
  const { data: annual2026 } = useAnnualSpending(2026);
  const currentAnnual =
    currentYear === 2026 ? annual2026 : currentYear === 2025 ? annual2025 : annual2024;

  // Year-over-year comparison
  const yoyData = [
    { year: "2024", amount: Math.abs(annual2024?.total_amount ?? 0) },
    { year: "2025", amount: Math.abs(annual2025?.total_amount ?? 0) },
    { year: "2026", amount: Math.abs(annual2026?.total_amount ?? 0) },
  ];

  // Monthly spending trend for current year
  const monthlyTrend =
    currentAnnual?.months.map((m) => ({
      name: m.month_name,
      amount: Math.abs(m.total_amount),
    })) ?? [];

  // Top spending categories this year (exclude income/transfer)
  const topCategories = Object.entries(currentAnnual?.by_category ?? {})
    .filter(([cat]) => cat !== "income" && cat !== "transfer")
    .map(([name, value]) => ({ name, amount: Math.abs(value as number) }))
    .sort((a, b) => b.amount - a.amount)
    .slice(0, 6);

  const totalSpendForShare = topCategories.reduce((s, c) => s + c.amount, 0);

  // YoY change: 2025 vs 2024
  const prevYear = annual2025?.total_amount;
  const prev2Year = annual2024?.total_amount;
  const yoyChange =
    prevYear != null && prev2Year != null && Math.abs(prev2Year) > 0
      ? ((Math.abs(prevYear) - Math.abs(prev2Year)) / Math.abs(prev2Year)) * 100
      : null;

  // Savings proxy: income category - non-income/transfer spending
  const yearIncome = Math.abs(currentAnnual?.by_category?.income ?? 0);
  const yearSpend = topCategories.reduce((s, c) => s + c.amount, 0);
  const savingsRate =
    yearIncome > 0 ? Math.round(((yearIncome - yearSpend) / yearIncome) * 100) : null;

  return (
    <main className="p-6 space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold">Financial Overview</h1>
        <span className="text-sm text-muted-foreground">
          {now.toLocaleDateString("en-US", { month: "long", day: "numeric", year: "numeric" })}
        </span>
      </div>

      {/* Key Metrics Row */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          label="Net Worth"
          value={netWorth?.net_worth != null ? fmtFull(netWorth.net_worth) : "—"}
          sub={
            netWorth
              ? `Assets ${fmt(netWorth.total_assets)} · Liabilities ${fmt(netWorth.total_liabilities)}`
              : undefined
          }
          loading={nwLoading}
        />
        <StatCard
          label="Investment Portfolio"
          value={portfolio?.total_value != null ? fmtFull(portfolio.total_value) : "—"}
          sub={`${portfolio?.positions?.length ?? 0} positions`}
        />
        <StatCard
          label={`${now.toLocaleString("default", { month: "long" })} Spending`}
          value={thisMonth?.total_amount != null ? fmtFull(thisMonth.total_amount) : "—"}
          sub={`${currentYear}`}
        />
        <StatCard
          label={`${currentYear} Total Spending`}
          value={currentAnnual?.total_amount != null ? fmtFull(currentAnnual.total_amount) : "—"}
          sub={
            yoyChange != null
              ? `${yoyChange >= 0 ? "▲" : "▼"} ${Math.abs(yoyChange).toFixed(1)}% vs 2024`
              : undefined
          }
          subColor={yoyChange != null ? (yoyChange >= 0 ? "text-red-500" : "text-green-600") : undefined}
        />
      </div>

      {/* Charts Row */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Year-over-Year */}
        <Card>
          <CardHeader>
            <CardTitle>Year-over-Year Spending</CardTitle>
          </CardHeader>
          <CardContent>
            <ResponsiveContainer width="100%" height={220}>
              <BarChart data={yoyData} barCategoryGap="35%">
                <XAxis dataKey="year" />
                <YAxis tickFormatter={(v) => `$${(v / 1000).toFixed(0)}k`} width={55} />
                <Tooltip
                  formatter={(v) => [fmtFull(v as number), "Total Spending"]}
                />
                <Bar dataKey="amount" radius={[4, 4, 0, 0]}>
                  {yoyData.map((d, i) => (
                    <Cell
                      key={d.year}
                      fill={d.year === String(currentYear) ? "#60a5fa" : "#cbd5e1"}
                    />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
            <div className="flex gap-6 mt-2 text-sm border-t pt-2">
              {yoyData.map((d) => (
                <div key={d.year}>
                  <span className="text-muted-foreground">{d.year}: </span>
                  <span className="font-semibold">{fmtFull(d.amount)}</span>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>

        {/* Monthly trend */}
        <Card>
          <CardHeader>
            <CardTitle>Monthly Spending — {currentYear}</CardTitle>
          </CardHeader>
          <CardContent>
            <ResponsiveContainer width="100%" height={220}>
              <BarChart data={monthlyTrend} barCategoryGap="25%">
                <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                <YAxis tickFormatter={(v) => `$${(v / 1000).toFixed(0)}k`} width={50} />
                <Tooltip formatter={(v) => [fmtFull(v as number), "Spending"]} />
                <Bar dataKey="amount" fill="#818cf8" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>
      </div>

      {/* Categories + Balance Sheet + Alerts */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Top Categories */}
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Top Spending Categories — {currentYear}</CardTitle>
          </CardHeader>
          <CardContent>
            {topCategories.length === 0 ? (
              <p className="text-muted-foreground text-sm">No data yet.</p>
            ) : (
              <div className="space-y-3">
                {topCategories.map((cat) => {
                  const share =
                    totalSpendForShare > 0
                      ? (cat.amount / totalSpendForShare) * 100
                      : 0;
                  return (
                    <div key={cat.name}>
                      <div className="flex justify-between text-sm mb-1">
                        <span className="capitalize flex items-center gap-2">
                          <span
                            className="inline-block w-2.5 h-2.5 rounded-full shrink-0"
                            style={{
                              background: CATEGORY_COLORS[cat.name] ?? "#94a3b8",
                            }}
                          />
                          {cat.name}
                        </span>
                        <span className="font-medium tabular-nums">
                          {fmtFull(cat.amount)}
                          <span className="text-muted-foreground font-normal ml-2">
                            {share.toFixed(1)}%
                          </span>
                        </span>
                      </div>
                      <div className="h-2 bg-muted rounded-full overflow-hidden">
                        <div
                          className="h-full rounded-full"
                          style={{
                            width: `${Math.min(share, 100)}%`,
                            background: CATEGORY_COLORS[cat.name] ?? "#94a3b8",
                          }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </CardContent>
        </Card>

        {/* Right column: Balance Sheet + Savings + Alerts */}
        <div className="space-y-4">
          {/* Balance Sheet */}
          <Card>
            <CardHeader>
              <CardTitle className="text-sm">Balance Sheet</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              <div className="flex justify-between text-sm">
                <span className="text-muted-foreground">Total Assets</span>
                <span className="font-semibold text-green-600">
                  {fmt(netWorth?.total_assets ?? 0)}
                </span>
              </div>
              <div className="flex justify-between text-sm">
                <span className="text-muted-foreground">Total Liabilities</span>
                <span className="font-semibold text-red-500">
                  {fmt(netWorth?.total_liabilities ?? 0)}
                </span>
              </div>
              <div className="flex justify-between text-sm border-t pt-2">
                <span className="font-medium">Net Worth</span>
                <span className="font-bold">
                  {netWorth?.net_worth != null ? fmt(netWorth.net_worth) : "—"}
                </span>
              </div>
              {savingsRate != null && (
                <div className="flex justify-between text-sm">
                  <span className="text-muted-foreground">Savings Rate</span>
                  <span
                    className={`font-semibold ${savingsRate >= 0 ? "text-green-600" : "text-red-500"}`}
                  >
                    {savingsRate}%
                  </span>
                </div>
              )}
            </CardContent>
          </Card>

          {/* Alerts */}
          <Card>
            <CardHeader>
              <CardTitle className="text-sm">
                Recent Alerts
                {Array.isArray(alerts) && alerts.length > 0 && (
                  <span className="ml-2 text-xs bg-red-100 text-red-700 rounded-full px-2 py-0.5">
                    {alerts.length}
                  </span>
                )}
              </CardTitle>
            </CardHeader>
            <CardContent>
              {!Array.isArray(alerts) || alerts.length === 0 ? (
                <p className="text-muted-foreground text-sm">No active alerts.</p>
              ) : (
                <div className="space-y-2">
                  {alerts.slice(0, 4).map((alert) => (
                    <div key={alert.id} className="flex items-start gap-2 text-sm">
                      <Badge
                        variant={alert.severity === "high" ? "destructive" : "secondary"}
                        className="mt-0.5 shrink-0 text-xs"
                      >
                        {alert.severity}
                      </Badge>
                      <div>
                        <p className="font-medium leading-snug">{alert.title}</p>
                        <p className="text-muted-foreground text-xs leading-snug">{alert.message}</p>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </main>
  );
}
