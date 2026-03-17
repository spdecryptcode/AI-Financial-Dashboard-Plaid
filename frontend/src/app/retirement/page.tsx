"use client";

import { useState } from "react";
import { useRetirementProjection, useScenarios, useCreateScenario } from "@/lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  Tooltip,
  Legend,
  ResponsiveContainer,
} from "recharts";

export default function RetirementPage() {
  const { data: projection, isLoading } = useRetirementProjection();
  const { data: scenarios } = useScenarios();
  const createScenario = useCreateScenario();

  const [form, setForm] = useState({
    name: "",
    monthly_contribution_delta: 0,
    retirement_age_delta: 0,
    expected_return_override: "",
  });

  const fanData = projection?.monte_carlo ?? [];

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    createScenario.mutate({
      name: form.name,
      monthly_contribution_delta: Number(form.monthly_contribution_delta),
      retirement_age_delta: Number(form.retirement_age_delta),
      expected_return_override: form.expected_return_override
        ? Number(form.expected_return_override)
        : undefined,
    });
  }

  return (
    <main className="p-6 space-y-6">
      <h1 className="text-2xl font-semibold">Retirement Projections</h1>

      <Card>
        <CardHeader>
          <CardTitle>Monte Carlo Fan Chart</CardTitle>
        </CardHeader>
        <CardContent>
          {isLoading ? (
            <p className="text-muted-foreground">Loading…</p>
          ) : fanData.length === 0 ? (
            <p className="text-muted-foreground">Connect a retirement account to see projections.</p>
          ) : (
            <ResponsiveContainer width="100%" height={320}>
              <AreaChart data={fanData}>
                <XAxis dataKey="year" />
                <YAxis tickFormatter={(v) => `$${(v / 1_000_000).toFixed(1)}M`} />
                <Tooltip formatter={(v) => [`$${(v as number).toLocaleString()}`, ""]} />
                <Legend />
                <Area type="monotone" dataKey="p90" stroke="none" fill="#bfdbfe" stackId="1" name="p10–p90 band" />
                <Area type="monotone" dataKey="p75" stroke="none" fill="#93c5fd" stackId="2" name="p25–p75 band" />
                <Area type="monotone" dataKey="p50" stroke="#2563eb" fill="none" name="Median (p50)" strokeWidth={2} />
              </AreaChart>
            </ResponsiveContainer>
          )}
        </CardContent>
      </Card>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <Card>
          <CardHeader>
            <CardTitle>Saved Scenarios</CardTitle>
          </CardHeader>
          <CardContent>
            {!Array.isArray(scenarios) || scenarios.length === 0 ? (
              <p className="text-muted-foreground">No scenarios yet.</p>
            ) : (
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b text-muted-foreground">
                    <th className="text-left pb-2">Name</th>
                    <th className="text-right pb-2">Contrib Δ</th>
                    <th className="text-right pb-2">Age Δ</th>
                    <th className="text-right pb-2">Median Outcome</th>
                  </tr>
                </thead>
                <tbody>
                  {scenarios.map((s) => (
                    <tr key={s.id} className="border-b last:border-0">
                      <td className="py-2">{s.name}</td>
                      <td className="text-right py-2">
                        {s.monthly_contribution_delta >= 0 ? "+" : ""}${s.monthly_contribution_delta}/mo
                      </td>
                      <td className="text-right py-2">
                        {s.retirement_age_delta >= 0 ? "+" : ""}{s.retirement_age_delta} yrs
                      </td>
                      <td className="text-right py-2">
                        {s.median_outcome ? `$${(s.median_outcome / 1_000_000).toFixed(2)}M` : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Run a Scenario</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSubmit} className="space-y-4">
              <div>
                <label className="block text-sm mb-1">Scenario Name</label>
                <input
                  className="w-full rounded-md border px-3 py-2 text-sm bg-background"
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                  required
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-sm mb-1">Monthly Contrib Δ ($)</label>
                  <input
                    type="number"
                    className="w-full rounded-md border px-3 py-2 text-sm bg-background"
                    value={form.monthly_contribution_delta}
                    onChange={(e) =>
                      setForm({ ...form, monthly_contribution_delta: Number(e.target.value) })
                    }
                  />
                </div>
                <div>
                  <label className="block text-sm mb-1">Retirement Age Δ (yrs)</label>
                  <input
                    type="number"
                    className="w-full rounded-md border px-3 py-2 text-sm bg-background"
                    value={form.retirement_age_delta}
                    onChange={(e) =>
                      setForm({ ...form, retirement_age_delta: Number(e.target.value) })
                    }
                  />
                </div>
              </div>
              <div>
                <label className="block text-sm mb-1">Expected Return Override (%)</label>
                <input
                  type="number"
                  step="0.01"
                  className="w-full rounded-md border px-3 py-2 text-sm bg-background"
                  placeholder="Leave blank to use default"
                  value={form.expected_return_override}
                  onChange={(e) =>
                    setForm({ ...form, expected_return_override: e.target.value })
                  }
                />
              </div>
              <Button type="submit" className="w-full" disabled={createScenario.isPending}>
                {createScenario.isPending ? "Running…" : "Run Scenario"}
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>
    </main>
  );
}
