// The AI assistant on a patient's record (D-144): suggested conditions for the clinician to weigh,
// and follow-up questions. Every answer is labelled as an AI suggestion, kept apart from the
// rule-based comments, and shows exactly what was sent about the patient. This module, with the
// Markdown reader for the answers, loads only when the assistant is opened. Its look: D-151.

import { Children, isValidElement, useState, type FormEvent, type ReactNode } from "react";
import Markdown from "markdown-to-jsx/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "../api/client";
import type { AssistantStatus, Conversation } from "../api/types";
import AiMark from "./AiMark";
import Chevron from "./Chevron";
import { useAnnounce } from "./Announcer";
import { Refusal } from "./Form";
import { Empty, ErrorMessage, Loading } from "./States";
import { formatDateTime } from "../lib/format";

// Answers are drawn in the app's type. A heading becomes a larger line in the stain blue, a line
// that is all bold (how the model usually names each condition) a bold line in the stain blue, a
// ruled line a soft divider; a link or image the model writes is shown as plain text, never
// followed or fetched, and raw HTML is never read.
function Heading({ children }: { children?: ReactNode }) {
  return <p className="mt-6 text-lg font-bold leading-snug text-stain first:mt-0">{children}</p>;
}

function Paragraph({ children }: { children?: ReactNode }) {
  const parts = Children.toArray(children);
  const allBold = parts.length === 1 && isValidElement(parts[0]) && parts[0].type === "strong";
  return allBold
    ? <p className="mt-5 max-w-[72ch] font-bold text-stain first:mt-0">{children}</p>
    : <p className="mt-2 max-w-[72ch] leading-relaxed first:mt-0">{children}</p>;
}

function Divider() {
  return <hr className="my-5 border-0 border-t border-rule" />;
}

function PlainText({ children }: { children?: ReactNode }) {
  return <span>{children}</span>;
}

function Nothing() {
  return null;
}

const OVERRIDES = {
  h1: { component: Heading }, h2: { component: Heading }, h3: { component: Heading }, h4: { component: Heading },
  hr: { component: Divider },
  p: { component: Paragraph },
  ul: { props: { className: "mt-2 max-w-[72ch] list-disc space-y-1 pl-6 marker:text-methylene" } },
  ol: { props: { className: "mt-2 max-w-[72ch] list-decimal space-y-1 pl-6 marker:text-methylene" } },
  strong: { props: { className: "font-bold" } },
  a: { component: PlainText },
  img: { component: Nothing },
};

function Answer({ text }: { text: string }) {
  return (
    <Markdown options={{ overrides: OVERRIDES, disableParsingRawHTML: true, forceBlock: true }}>
      {text}
    </Markdown>
  );
}

const conversationsKey = (patientId: number) => ["patient", patientId, "assistant"];

export default function Assistant({ patientId }: { patientId: number }) {
  const status = useQuery({
    queryKey: ["assistant-status"],
    queryFn: ({ signal }) => api<AssistantStatus>("/assistant/status", { signal }),
  });
  const conversations = useQuery({
    queryKey: conversationsKey(patientId),
    queryFn: ({ signal }) => api<Conversation[]>(`/patients/${patientId}/assistant/conversations`, { signal }),
  });
  const queryClient = useQueryClient();
  const announce = useAnnounce();
  const start = useMutation({
    mutationFn: () => api<Conversation>(`/patients/${patientId}/assistant/conversations`, { method: "POST" }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: conversationsKey(patientId) });
      announce("The AI assistant has answered");
    },
  });

  if (status.isPending || conversations.isPending) return <Loading label="Loading the AI assistant" />;
  if (status.isError) return <ErrorMessage error={status.error} retry={() => status.refetch()} />;
  if (conversations.isError) return <ErrorMessage error={conversations.error} retry={() => conversations.refetch()} />;

  return (
    <div>
      {status.data.available ? (
        <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
          <button type="button" onClick={() => start.mutate()} disabled={start.isPending}
                  className="min-h-11 rounded-control bg-methylene px-5 font-bold text-paper hover:bg-methylene-deep disabled:opacity-70">
            {start.isPending ? "The AI is answering…" : conversations.data.length ? "Start a new conversation" : "Suggest possible conditions"}
          </button>
          <p className="max-w-[60ch] flex-1 basis-72 text-sm text-muted">
            It receives this patient's results, flags and comments, without the patient's reference, date of birth
            or any calendar date.
          </p>
        </div>
      ) : (
        <Empty title="The AI assistant is not set up">
          An administrator adds a Gemini key and model to the server's settings to turn it on.
        </Empty>
      )}
      <Refusal error={start.error} />
      {start.isPending && <div className="mt-5"><Answering /></div>}
      {conversations.data.length > 0 && (
        <div className="mt-6 divide-y divide-rule border-t border-rule">
          {conversations.data.map((c, n) => <ConversationView key={c.id} conversation={c} open={n === 0} />)}
        </div>
      )}
    </div>
  );
}

/** Shown in place of the answer while the model writes it, which can take up to a minute. The bar
 *  is a progress element, so it is read as busy without a live announcement (accessibility §8);
 *  the answer itself is announced when it comes. */
function Answering() {
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-panel border border-dashed border-edge bg-mist px-4 py-3">
      <AiMark className="size-8 bg-methylene-wash text-methylene" />
      <progress aria-label="The AI is answering" className="h-1.5 w-28 accent-methylene" />
      <span className="text-sm text-muted">Reading the results. This can take up to a minute.</span>
    </div>
  );
}

function ConversationView({ conversation, open }: { conversation: Conversation; open: boolean }) {
  const queryClient = useQueryClient();
  const announce = useAnnounce();
  const [question, setQuestion] = useState("");
  const ask = useMutation({
    mutationFn: (text: string) =>
      api<Conversation>(`/assistant/conversations/${conversation.id}/messages`, { method: "POST", json: { question: text } }),
    onSuccess: () => {
      setQuestion("");
      queryClient.invalidateQueries({ queryKey: conversationsKey(conversation.patient_id) });
      announce("The AI assistant has answered");
    },
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (question.trim()) ask.mutate(question);
  }

  return (
    <details open={open} className="py-4">
      <summary className="flex min-h-11 cursor-pointer list-none items-center gap-3 [&::-webkit-details-marker]:hidden">
        <Chevron className="size-4 text-methylene" />
        <span>
          <span className="font-semibold">Conversation of {formatDateTime(conversation.created_at)}</span>
          <span className="text-muted"> · {conversation.started_by_name} · {conversation.model}</span>
        </span>
      </summary>
      <details className="mt-1 ml-7 text-sm">
        <summary className="inline-flex min-h-8 cursor-pointer list-none items-center gap-2 font-semibold text-methylene-deep [&::-webkit-details-marker]:hidden">
          <Chevron />
          What was sent about the patient
        </summary>
        <pre className="mt-1 overflow-x-auto whitespace-pre-wrap rounded-control bg-bench p-3 text-xs leading-relaxed">{conversation.context}</pre>
      </details>
      <ol className="mt-4 space-y-4">
        {conversation.messages.map((m) => m.speaker === "clinician" ? (
          <QuestionBubble key={m.id} text={m.text} />
        ) : (
          <li key={m.id} className="overflow-hidden rounded-panel border border-rule bg-paper">
            <p className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-rule bg-methylene-wash px-4 py-2 sm:px-5">
              <span className="flex items-center gap-2 text-sm font-bold text-stain">
                <AiMark className="size-7 bg-paper text-methylene" />
                AI assistant
              </span>
              <span className="rounded-[4px] border border-edge bg-paper px-1.5 text-xs font-semibold">{conversation.label}</span>
            </p>
            <div className="px-4 py-4 sm:px-5">
              <Answer text={m.text} />
            </div>
          </li>
        ))}
        {/* The question shows at once, so the wait is visibly for its answer. */}
        {ask.isPending && <QuestionBubble text={ask.variables} />}
        {ask.isPending && <li><Answering /></li>}
      </ol>
      {conversation.can_ask && (
        <form onSubmit={submit} className="mt-5">
          <label htmlFor={`question-${conversation.id}`} className="block text-sm font-semibold">Ask a follow-up question</label>
          <textarea id={`question-${conversation.id}`} value={question} maxLength={2000} rows={2}
                    onChange={(e) => setQuestion(e.target.value)}
                    className="mt-1 block min-h-18 w-full max-w-[72ch] rounded-control border border-edge bg-paper px-3 py-2 field-sizing-content" />
          <button type="submit" disabled={ask.isPending || !question.trim()}
                  className="mt-2 min-h-10 rounded-control bg-methylene px-4 font-bold text-paper hover:bg-methylene-deep disabled:opacity-70">
            {ask.isPending ? "The AI is answering…" : "Ask"}
          </button>
          <Refusal error={ask.error} />
        </form>
      )}
    </details>
  );
}

function QuestionBubble({ text }: { text: string }) {
  return (
    <li className="ml-auto w-fit max-w-[min(62ch,90%)] rounded-panel rounded-br-md bg-methylene-wash px-4 py-2.5">
      <p className="text-xs font-semibold text-methylene-deep">Question</p>
      <p className="whitespace-pre-wrap">{text}</p>
    </li>
  );
}
