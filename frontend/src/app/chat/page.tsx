"use client";

import { useState, useRef, useEffect } from "react";
import { streamChat } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";

interface Message {
  role: "user" | "assistant";
  content: string;
  pending?: boolean;
}

function generateThreadId() {
  return `thread_${Date.now()}_${Math.random().toString(36).slice(2)}`;
}

export default function ChatPage() {
  const [threadId] = useState<string>(() => {
    if (typeof window !== "undefined") {
      const stored = localStorage.getItem("chat_thread_id");
      if (stored) return stored;
      const id = generateThreadId();
      localStorage.setItem("chat_thread_id", id);
      return id;
    }
    return generateThreadId();
  });

  const [messages, setMessages] = useState<Message[]>([]);
  const [loadingHistory, setLoadingHistory] = useState(true);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);

  // Load persisted history for this thread on mount
  useEffect(() => {
    const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8001";
    fetch(`${apiUrl}/api/chat/history/${threadId}`)
      .then((r) => r.json())
      .then((data) => {
        if (data.messages?.length) setMessages(data.messages);
      })
      .catch(() => {/* ignore — start fresh */})
      .finally(() => setLoadingHistory(false));
  }, [threadId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  async function send() {
    const text = input.trim();
    if (!text || streaming) return;
    setInput("");

    const userMsg: Message = { role: "user", content: text };
    const assistantMsg: Message = { role: "assistant", content: "", pending: true };
    setMessages((prev) => [...prev, userMsg, assistantMsg]);
    setStreaming(true);

    let accumulated = "";

    streamChat(
      text,
      threadId,
      (token) => {
        accumulated += token;
        setMessages((prev) => {
          const next = [...prev];
          next[next.length - 1] = { role: "assistant", content: accumulated, pending: true };
          return next;
        });
      },
      () => {
        setMessages((prev) => {
          const next = [...prev];
          next[next.length - 1] = { role: "assistant", content: accumulated, pending: false };
          return next;
        });
        setStreaming(false);
      },
      (err) => {
        console.error("SSE error", err);
        setMessages((prev) => {
          const next = [...prev];
          next[next.length - 1] = {
            role: "assistant",
            content: accumulated || "Sorry, something went wrong.",
            pending: false,
          };
          return next;
        });
        setStreaming(false);
      }
    );
  }

  function handleKeyDown(e: React.KeyboardEvent) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      send();
    }
  }

  return (
    <main className="flex flex-col h-[calc(100vh-4rem)] p-6 gap-4">
      <div className="flex items-center justify-between shrink-0">
        <h1 className="text-2xl font-semibold">AI Financial Advisor</h1>
        <Button
          variant="outline"
          size="sm"
          onClick={() => {
            const id = generateThreadId();
            localStorage.setItem("chat_thread_id", id);
            window.location.reload();
          }}
        >
          New conversation
        </Button>
      </div>

      <Card className="flex-1 overflow-hidden">
        <CardContent className="h-full overflow-y-auto py-4 space-y-4">
          {loadingHistory ? (
            <p className="text-muted-foreground text-sm text-center mt-8 animate-pulse">
              Loading conversation…
            </p>
          ) : messages.length === 0 ? (
            <p className="text-muted-foreground text-sm text-center mt-8">
              Ask me anything about your finances — spending, investments, retirement, or what-if scenarios.
            </p>
          ) : null}
          {messages.map((msg, i) => (
            <div
              key={i}
              className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}
            >
              <div
                className={`max-w-[75%] rounded-2xl px-4 py-2 text-sm whitespace-pre-wrap ${
                  msg.role === "user"
                    ? "bg-primary text-primary-foreground"
                    : "bg-muted text-foreground"
                }`}
              >
                {msg.pending && !msg.content ? (
                  <span className="text-muted-foreground italic flex items-center gap-1.5">
                    <span className="animate-pulse">⏳</span> Analyzing your finances…
                  </span>
                ) : (
                  <>
                    {msg.content}
                    {msg.pending && (
                      <span className="animate-pulse ml-1 inline-block w-2 h-4 bg-current rounded-sm" />
                    )}
                  </>
                )}
              </div>
            </div>
          ))}
          <div ref={bottomRef} />
        </CardContent>
      </Card>

      <div className="flex gap-2 shrink-0">
        <textarea
          className="flex-1 rounded-xl border bg-background px-4 py-2 text-sm resize-none focus:outline-none focus:ring-2 focus:ring-primary"
          rows={2}
          placeholder="Ask a financial question… (Enter to send, Shift+Enter for newline)"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          disabled={streaming}
        />
        <Button onClick={send} disabled={streaming || !input.trim()} className="self-end">
          {streaming ? "…" : "Send"}
        </Button>
      </div>
    </main>
  );
}
