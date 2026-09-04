"use client";

import { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Check, Copy, RotateCcw, Square } from "lucide-react";
import { api, ApiError, streamChat } from "@/lib/api";
import { Alert, AlertAction, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";

interface DisplayMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  /** Portion of `content` revealed to the user so far. Equal to `content`
   * except while an assistant reply is actively being typed out - see the
   * reveal loop in `send()`. The backend's own chunk granularity (governed
   * by the bundled Claude Code CLI's own stdout flushing, out of this
   * app's control) can still deliver a burst of 100+ characters in one SSE
   * event, which would otherwise "pop in" instantly - this animates that
   * burst into a smooth typewriter reveal instead. */
  displayContent: string;
  pending?: boolean;
  toolStatus?: string;
}

/** Characters revealed per animation frame is `max(MIN_REVEAL_CHARS, gap /
 * REVEAL_CATCH_UP_DIVISOR)` - fast catch-up on a big burst (never lets the
 * visible text lag more than ~1/8th of a second behind), but still visibly
 * "types" rather than snapping instantly for normal-sized chunks. */
const MIN_REVEAL_CHARS = 2;
const REVEAL_CATCH_UP_DIVISOR = 8;

const SUGGESTED_PROMPTS = [
  "Summarize the uploaded papers",
  "Compare the papers by method",
  "What are the major limitations across papers?",
  "What research gaps have been identified?",
];

const MAX_TEXTAREA_HEIGHT = 160;

export function ChatPanel({ projectId }: { projectId: string }) {
  const [messages, setMessages] = useState<DisplayMessage[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const abortControllerRef = useRef<AbortController | null>(null);
  const lastUserMessageRef = useRef<string>("");

  useEffect(() => {
    api
      .getChatHistory(projectId)
      .then((history) =>
        setMessages(history.map((m) => ({ id: m.id, role: m.role, content: m.content, displayContent: m.content })))
      )
      .catch(() => undefined);
  }, [projectId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, MAX_TEXTAREA_HEIGHT)}px`;
  }, [input]);

  const send = async (textOverride?: string) => {
    const text = (textOverride ?? input).trim();
    if (!text || sending) return;
    if (!textOverride) setInput("");
    setSending(true);
    setError(null);
    lastUserMessageRef.current = text;

    const userMsgId = `local-user-${Date.now()}`;
    const assistantMsgId = `local-assistant-${Date.now()}`;
    setMessages((prev) => [
      ...prev,
      { id: userMsgId, role: "user", content: text, displayContent: text },
      { id: assistantMsgId, role: "assistant", content: "", displayContent: "", pending: true },
    ]);

    // Typewriter reveal loop: content arrives from the backend in a few
    // large bursts (the bundled Claude Code CLI flushes its own stdout in
    // batches, not per-token - verified directly against the SDK, see
    // docs/research-workflow.md's chat section), so we animate
    // `displayContent` catching up to `content` instead of rendering each
    // burst instantly. Scoped to this one send() call/message.
    let streamEnded = false;
    let revealFrame: number | null = null;
    const runReveal = () => {
      let caughtUp = true;
      setMessages((prev) =>
        prev.map((m) => {
          if (m.id !== assistantMsgId || m.displayContent.length >= m.content.length) return m;
          const gap = m.content.length - m.displayContent.length;
          const step = Math.max(MIN_REVEAL_CHARS, Math.ceil(gap / REVEAL_CATCH_UP_DIVISOR));
          caughtUp = false;
          return { ...m, displayContent: m.content.slice(0, m.displayContent.length + step) };
        })
      );
      revealFrame = caughtUp && streamEnded ? null : requestAnimationFrame(runReveal);
    };
    revealFrame = requestAnimationFrame(runReveal);
    const flushReveal = () => {
      streamEnded = true;
      if (revealFrame != null) cancelAnimationFrame(revealFrame);
      revealFrame = null;
      setMessages((prev) => prev.map((m) => (m.id === assistantMsgId ? { ...m, displayContent: m.content } : m)));
    };

    const controller = new AbortController();
    abortControllerRef.current = controller;

    try {
      for await (const event of streamChat(projectId, text, controller.signal)) {
        if (event.type === "text") {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantMsgId ? { ...m, content: m.content + event.content, toolStatus: undefined } : m
            )
          );
        } else if (event.type === "tool_use") {
          setMessages((prev) =>
            prev.map((m) => (m.id === assistantMsgId ? { ...m, toolStatus: describeTool(event.tool) } : m))
          );
        } else if (event.type === "error") {
          setError(event.content);
        } else if (event.type === "done") {
          streamEnded = true;
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantMsgId
                ? { ...m, content: event.full_text || m.content, pending: false, toolStatus: undefined }
                : m
            )
          );
        }
      }
    } catch (e) {
      if (e instanceof DOMException && e.name === "AbortError") {
        // User-initiated stop, not a failure - keep whatever streamed in so far,
        // and reveal all of it immediately rather than continuing to type it out.
        flushReveal();
        setMessages((prev) =>
          prev.map((m) => (m.id === assistantMsgId ? { ...m, pending: false, toolStatus: undefined } : m))
        );
      } else {
        streamEnded = true;
        if (revealFrame != null) cancelAnimationFrame(revealFrame);
        setError(e instanceof ApiError ? e.message : "Chat failed");
        setMessages((prev) => prev.filter((m) => m.id !== assistantMsgId));
      }
    } finally {
      streamEnded = true;
      setSending(false);
      abortControllerRef.current = null;
    }
  };

  const stop = () => {
    abortControllerRef.current?.abort();
  };

  const retry = () => {
    if (!lastUserMessageRef.current) return;
    send(lastUserMessageRef.current);
  };

  const copy = async (m: DisplayMessage) => {
    try {
      await navigator.clipboard.writeText(m.content);
      setCopiedId(m.id);
      setTimeout(() => setCopiedId((current) => (current === m.id ? null : current)), 1500);
    } catch {
      // Clipboard access can be blocked in some contexts - not worth surfacing an error for this.
    }
  };

  const applySuggestion = (prompt: string) => {
    setInput(prompt);
    textareaRef.current?.focus();
  };

  return (
    <div className="flex h-full flex-col">
      <div className="flex-1 overflow-y-auto px-6 py-4">
        {messages.length === 0 && (
          <div className="flex flex-col gap-3">
            <p className="text-sm text-muted-foreground">
              Ask the Research Agent about your uploaded papers — summaries, comparisons, limitations, gaps,
              directions.
            </p>
            <div className="flex flex-wrap gap-2">
              {SUGGESTED_PROMPTS.map((prompt) => (
                <Button key={prompt} variant="outline" size="sm" onClick={() => applySuggestion(prompt)}>
                  {prompt}
                </Button>
              ))}
            </div>
          </div>
        )}
        <div className="flex flex-col gap-4">
          {messages.map((m) => (
            <div key={m.id} className={m.role === "user" ? "flex justify-end" : "flex justify-start"}>
              <div
                className={`group relative max-w-[85%] rounded-lg px-3 py-2 text-sm ${
                  m.role === "user" ? "bg-foreground text-background" : "bg-muted"
                }`}
              >
                {m.toolStatus && (
                  <p className="mb-1 flex items-center gap-1.5 text-xs italic text-muted-foreground">
                    <TypingDots /> {m.toolStatus}
                  </p>
                )}
                {m.displayContent ? (
                  <div className="prose prose-sm dark:prose-invert max-w-none">
                    <ReactMarkdown remarkPlugins={[remarkGfm]}>{m.displayContent}</ReactMarkdown>
                  </div>
                ) : m.pending && !m.toolStatus ? (
                  <p className="flex items-center gap-1.5 text-muted-foreground">
                    <TypingDots />
                  </p>
                ) : null}

                {m.role === "assistant" && !m.pending && m.displayContent.length >= m.content.length && m.content && (
                  <Tooltip>
                    <TooltipTrigger
                      render={
                        <Button
                          variant="ghost"
                          size="icon-xs"
                          className="absolute -bottom-2.5 -right-2.5 rounded-full bg-background opacity-0 shadow-sm group-hover:opacity-100"
                          onClick={() => copy(m)}
                        >
                          {copiedId === m.id ? <Check /> : <Copy />}
                        </Button>
                      }
                    />
                    <TooltipContent>{copiedId === m.id ? "Copied" : "Copy"}</TooltipContent>
                  </Tooltip>
                )}
              </div>
            </div>
          ))}
        </div>
        <div ref={bottomRef} />
      </div>

      {error && (
        <div className="px-6 pb-2">
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
            <AlertAction>
              <Button variant="outline" size="sm" onClick={retry}>
                <RotateCcw /> Retry
              </Button>
            </AlertAction>
          </Alert>
        </div>
      )}

      <div className="flex shrink-0 items-end gap-2 border-t p-4">
        <Textarea
          ref={textareaRef}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              send();
            }
          }}
          placeholder="Ask about your papers..."
          className="max-h-[160px] min-h-[44px] resize-none overflow-y-auto"
          rows={1}
        />
        {sending ? (
          <Button onClick={stop} variant="outline">
            <Square /> Stop
          </Button>
        ) : (
          <Button onClick={() => send()} disabled={!input.trim()}>
            Send
          </Button>
        )}
      </div>
    </div>
  );
}

function TypingDots() {
  return (
    <span className="inline-flex items-center gap-0.5" aria-label="Working" role="status">
      <span className="size-1 animate-bounce rounded-full bg-current [animation-delay:-0.3s]" />
      <span className="size-1 animate-bounce rounded-full bg-current [animation-delay:-0.15s]" />
      <span className="size-1 animate-bounce rounded-full bg-current" />
    </span>
  );
}

function describeTool(tool: string): string {
  const name = tool.replace("mcp__research__", "");
  const labels: Record<string, string> = {
    // Phase 1
    search_documents: "Searching documents...",
    list_documents: "Listing documents...",
    get_document_text: "Reading document...",
    save_artifact: "Saving artifact...",
    update_research_state: "Updating research state...",
    get_research_state: "Checking project state...",
    // Phase 2
    save_hypotheses: "Saving hypotheses...",
    get_hypotheses: "Reviewing hypotheses...",
    save_experiments: "Saving experiment plan...",
    get_experiments: "Reviewing experiments...",
    get_experiment_results: "Reading experiment results...",
    save_result_analysis: "Saving result analysis...",
    // Phase 3
    save_figure: "Generating figure...",
    get_figures: "Reviewing figures...",
    save_table: "Generating table...",
    get_tables: "Reviewing tables...",
    save_paper_outline: "Saving paper outline...",
    save_paper_section: "Writing paper section...",
    get_paper_sections: "Reviewing paper sections...",
    save_claims: "Extracting claims...",
    get_claims: "Reviewing claims...",
    save_review: "Saving review...",
    get_review_issues: "Reviewing issues...",
    get_revision_tasks: "Reviewing revision tasks...",
    save_re_review_assessment: "Recording re-review...",
    // Phase 4
    verify_claim: "Verifying claim...",
    get_evidence_subtree: "Checking evidence graph...",
    get_staleness: "Checking for stale artifacts...",
    save_citations: "Saving citations...",
    get_citations: "Reviewing citations...",
    save_rebuttal_response: "Drafting rebuttal response...",
    get_rebuttal_comments: "Reviewing rebuttal comments...",
  };
  return labels[name] ?? `Using ${name}...`;
}
