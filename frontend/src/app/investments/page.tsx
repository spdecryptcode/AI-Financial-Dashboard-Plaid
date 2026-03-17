"use client";

import { usePortfolio, useInvestmentAllocation } from "@/lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import {
  PieChart,
  Pie,
  Cell,
  Tooltip,
  Legend,
  ResponsiveContainer,
} from "recharts";

const COLORS = ["#60a5fa", "#4ade80", "#f97316", "#a78bfa", "#f43f5e", "#facc15", "#34d399"];

export default function InvestmentsPage() {
  const { data: portfolio, isLoading } = usePortfolio();
  const { data: allocationData } = useInvestmentAllocation();

  const positions = portfolio?.positions ?? [];
  const slices = Array.isArray(allocationData) ? allocationData : [];

  return (
    <main className="p-6 space-y-6">
      <h1 className="text-2xl font-semibold">Investments</h1>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <Card>
          <CardHeader>
            <CardTitle>Portfolio Allocation</CardTitle>
          </CardHeader>
          <CardContent>
            {slices.length === 0 ? (
              <p className="text-muted-foreground">No allocation data yet.</p>
            ) : (
              <ResponsiveContainer width="100%" height={260}>
                <PieChart>
                  <Pie data={slices} dataKey="actual_pct" nameKey="asset_class" outerRadius={90} label>
                    {slices.map((_, i: number) => (
                      <Cell key={i} fill={COLORS[i % COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip formatter={(v) => [`${(v as number).toFixed(1)}%`, "Actual"]} />
                  <Legend />
                </PieChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Allocation vs Target</CardTitle>
          </CardHeader>
          <CardContent>
            {slices.length === 0 ? (
              <p className="text-muted-foreground">No allocation data yet.</p>
            ) : (
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b text-muted-foreground">
                    <th className="text-left pb-2">Asset Class</th>
                    <th className="text-right pb-2">Actual</th>
                    <th className="text-right pb-2">Target</th>
                    <th className="text-right pb-2">Drift</th>
                  </tr>
                </thead>
                <tbody>
                  {slices.map((s) => (
                      <tr key={s.asset_class} className="border-b last:border-0">
                        <td className="py-2 capitalize">{s.asset_class}</td>
                        <td className="text-right py-2">{s.actual_pct.toFixed(1)}%</td>
                        <td className="text-right py-2">{s.target_pct.toFixed(1)}%</td>
                        <td
                          className={`text-right py-2 font-medium ${
                            Math.abs(s.drift_pct) > 5 ? "text-red-500" : "text-muted-foreground"
                          }`}
                        >
                          {s.drift_pct > 0 ? "+" : ""}
                          {s.drift_pct.toFixed(1)}%
                        </td>
                      </tr>
                    )
                  )}
                </tbody>
              </table>
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Positions</CardTitle>
        </CardHeader>
        <CardContent>
          {isLoading ? (
            <p className="text-muted-foreground">Loading…</p>
          ) : positions.length === 0 ? (
            <p className="text-muted-foreground">No positions yet.</p>
          ) : (
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b text-muted-foreground">
                  <th className="text-left pb-2">Symbol</th>
                  <th className="text-right pb-2">Quantity</th>
                  <th className="text-right pb-2">Price</th>
                  <th className="text-right pb-2">Market Value</th>
                  <th className="text-right pb-2">Unrealized G/L</th>
                </tr>
              </thead>
              <tbody>
                {positions.map((p) => (
                    <tr key={p.ticker_symbol} className="border-b last:border-0">
                      <td className="py-2 font-mono font-semibold">{p.ticker_symbol}</td>
                      <td className="text-right py-2">{p.quantity.toLocaleString()}</td>
                      <td className="text-right py-2">${p.current_price.toFixed(2)}</td>
                      <td className="text-right py-2">${p.market_value.toLocaleString()}</td>
                      <td className="text-right py-2">
                        <Badge
                          variant={p.unrealized_gain_loss >= 0 ? "default" : "destructive"}
                        >
                          {p.unrealized_gain_loss >= 0 ? "+" : ""}$
                          {Math.abs(p.unrealized_gain_loss).toLocaleString()}
                        </Badge>
                      </td>
                    </tr>
                  )
                )}
              </tbody>
            </table>
          )}
        </CardContent>
      </Card>
    </main>
  );
}
