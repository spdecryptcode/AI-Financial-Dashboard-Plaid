"use client";

import { useAlerts, useMarkAlertRead, type AlertItem } from "@/lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

const SEVERITY_VARIANT: Record<string, "default" | "destructive" | "secondary"> = {
  critical: "destructive",
  warning: "default",
  info: "secondary",
};

export default function AlertsPage() {
  const { data, isLoading } = useAlerts();
  const markRead = useMarkAlertRead();

  const alerts: AlertItem[] = Array.isArray(data) ? data : [];

  const unread = alerts.filter((a) => !a.is_read);
  const read = alerts.filter((a) => a.is_read);

  function renderAlert(
    a: (typeof alerts)[number],
    showMarkRead: boolean
  ) {
    return (
      <div
        key={a.id}
        className={`flex items-start justify-between gap-4 rounded-lg border p-4 ${
          !a.is_read ? "bg-muted/40" : ""
        }`}
      >
        <div className="space-y-1 flex-1">
          <div className="flex items-center gap-2">
            <Badge variant={SEVERITY_VARIANT[a.severity] ?? "secondary"}>
              {a.severity}
            </Badge>
            <span className="text-xs text-muted-foreground">
              {new Date(a.created_at).toLocaleDateString()}
            </span>
          </div>
          <p className="font-medium text-sm">{a.title}</p>
          <p className="text-sm text-muted-foreground">{a.message}</p>
        </div>
        {showMarkRead && (
          <Button
            size="sm"
            variant="outline"
            onClick={() => markRead.mutate(a.id)}
            disabled={markRead.isPending}
          >
            Mark read
          </Button>
        )}
      </div>
    );
  }

  return (
    <main className="p-6 space-y-6">
      <h1 className="text-2xl font-semibold">Alerts</h1>

      <Card>
        <CardHeader>
          <CardTitle>Unread ({unread.length})</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {isLoading ? (
            <p className="text-muted-foreground">Loading…</p>
          ) : unread.length === 0 ? (
            <p className="text-muted-foreground">No unread alerts.</p>
          ) : (
            unread.map((a) => renderAlert(a, true))
          )}
        </CardContent>
      </Card>

      {read.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle>Earlier</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {read.map((a) => renderAlert(a, false))}
          </CardContent>
        </Card>
      )}
    </main>
  );
}
