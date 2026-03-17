"use client";

import { useRouter } from "next/navigation";
import { usePlaidConnections, useDeleteConnection } from "@/lib/api";
import { PlaidLinkButton } from "@/components/PlaidLinkButton";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export default function SettingsPage() {
  const router = useRouter();
  const { data: connections, isLoading } = usePlaidConnections();
  const deleteConnection = useDeleteConnection();

  const hasConnections = Array.isArray(connections) && connections.length > 0;

  return (
    <main className="p-6 space-y-6 max-w-2xl">
      <h1 className="text-2xl font-semibold">Settings</h1>

      <Card>
        <CardHeader>
          <CardTitle>Connected Accounts</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          {isLoading && <p className="text-muted-foreground">Loading…</p>}

          {!isLoading && !hasConnections && (
            <div className="space-y-3">
              <p className="text-muted-foreground">
                No bank accounts connected yet. Connect an account to start tracking your finances.
              </p>
              <PlaidLinkButton onSuccess={() => router.push("/")} />
            </div>
          )}

          {hasConnections && (
            <div className="space-y-3">
              {(connections as { id: string; institution_name: string; last_synced_at: string }[]).map(
                (conn) => (
                  <div
                    key={conn.id}
                    className="flex items-center justify-between p-3 border rounded-lg"
                  >
                    <div>
                      <p className="font-medium">{conn.institution_name}</p>
                      <p className="text-sm text-muted-foreground">
                        Last synced:{" "}
                        {conn.last_synced_at
                          ? new Date(conn.last_synced_at).toLocaleString()
                          : "Never"}
                      </p>
                    </div>
                    <Button
                      variant="destructive"
                      size="sm"
                      onClick={() => deleteConnection.mutate(conn.id)}
                      disabled={deleteConnection.isPending}
                    >
                      Disconnect
                    </Button>
                  </div>
                )
              )}

              <PlaidLinkButton />
            </div>
          )}
        </CardContent>
      </Card>
    </main>
  );
}
