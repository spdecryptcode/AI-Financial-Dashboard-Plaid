"use client";

import { useEffect, useState } from "react";
import { usePlaidLink } from "react-plaid-link";
import { Button } from "@/components/ui/button";
import { useCreateLinkToken, useExchangeToken } from "@/lib/api";

interface Props {
  onSuccess?: () => void;
}

export function PlaidLinkButton({ onSuccess }: Props) {
  const [linkToken, setLinkToken] = useState<string | null>(null);
  const createToken = useCreateLinkToken();
  const exchangeToken = useExchangeToken();

  // Fetch a link token on mount
  useEffect(() => {
    createToken.mutate(undefined, {
      onSuccess: (data: { link_token: string }) => setLinkToken(data.link_token),
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const { open, ready } = usePlaidLink({
    token: linkToken ?? "",
    onSuccess: (public_token, metadata) => {
      exchangeToken.mutate(
        {
          public_token,
          institution_id: metadata.institution?.institution_id ?? "",
          institution_name: metadata.institution?.name ?? "",
        },
        { onSuccess: () => onSuccess?.() }
      );
    },
    onExit: () => {
      // User closed the modal — no action needed
    },
  });

  const isLoading = createToken.isPending || exchangeToken.isPending;

  return (
    <Button
      onClick={() => open()}
      disabled={!ready || isLoading || !linkToken}
      className="bg-blue-600 hover:bg-blue-700 text-white"
    >
      {isLoading ? "Connecting…" : "Connect a Bank Account"}
    </Button>
  );
}
