// The AI assistant on a patient's record (D-144): suggested conditions for the clinician to weigh,
// and follow-up questions. Every answer is labelled as an AI suggestion, kept apart from the
// rule-based comments, and shows exactly what was sent about the patient. This module, with the
// Markdown reader for the answers, loads only when the assistant is opened.

import { useState, type FormEvent, type ReactNode } from "react";
import Markdown from "markdown-to-jsx/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "../api/client";
import type { AssistantStatus, Conversation } from "../api/types";
import { useAnnounce } from "./Announcer";
import { Refusal } from "./Form";
import { Empty, ErrorMessage, Loading } from "./States";
import { formatDateTime } from "../lib/format";

// Answers are drawn in the app's type. A heading becomes a bold line, a link or image the model
// writes is shown as plain text, never followed or fetched, and raw HTML is never read.
function Heading({ children }: { children?: ReactNode }) {
  return <p className="mt-3 font-bold">{children}</p>;
}

function PlainText({ children }: { children?: ReactNode }) {
  return <span>{children}</span>;
}

function Nothing() {
  return null;
}

const OVERRIDES = {
  h1: { component: Heading }, h2: { component: Heading }, h3: { component: Heading }, h4: { component: Heading },
  p: { props: { className: "mt-2 max-w-[72ch] leading-relaxed" } },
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
      <p className="max-w-[72ch] text-sm text-muted">
        The assistant suggests conditions these results are consistent with, and answers your questions about them.
        It receives this patient's results, flags and comments, without the patient's reference, date of birth or
        any calendar date. Its answers are AI suggestions, not a diagnosis, and it does not suggest treatment.
      </p>
      {status.data.available ? (
        <div className="mt-3">
          <button type="button" onClick={() => start.mutate()} disabled={start.isPending}
                  className="min-h-11 rounded-control bg-methylene px-4 font-bold text-paper hover:bg-methylene-deep disabled:opacity-70">
            {start.isPending ? "The AI is answering…" : conversations.data.length ? "Start a new conversation" : "Suggest possible conditions"}
          </button>
          {start.isPending && <p className="mt-2 text-sm text-muted">This can take up to a minute.</p>}
          <Refusal error={start.error} />
        </div>
      ) : (
        <div className="mt-3">
          <Empty title="The AI assistant is not set up">
            An administrator adds a Gemini key and model to the server's settings to turn it on.
          </Empty>
        </div>
      )}
      <div className="mt-6 space-y-6">
        {conversations.data.map((c, n) => <ConversationView key={c.id} conversation={c} open={n === 0} />)}
      </div>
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
    <details open={open} className="surface px-4 py-3 sm:px-5">
      <summary className="cursor-pointer font-semibold">
        Conversation of {formatDateTime(conversation.created_at)}
        <span className="font-normal text-muted"> · {conversation.started_by_name} · {conversation.model}</span>
      </summary>
      <details className="mt-2 text-sm">
        <summary className="cursor-pointer font-semibold text-methylene-deep">What was sent about the patient</summary>
        <pre className="mt-1 overflow-x-auto whitespace-pre-wrap rounded-control bg-bench p-2 text-xs">{conversation.context}</pre>
      </details>
      <ol className="mt-3 space-y-4">
        {conversation.messages.map((m) => m.speaker === "clinician" ? (
          <li key={m.id} className="rounded-control bg-mist px-3 py-2">
            <p className="text-xs font-semibold text-muted">Question</p>
            <p className="whitespace-pre-wrap">{m.text}</p>
          </li>
        ) : (
          <li key={m.id} className="border-l-4 border-methylene pl-3">
            <p className="flex flex-wrap items-baseline gap-x-3">
              <span className="text-xs font-semibold text-muted">AI assistant</span>
              <span className="rounded-[4px] border border-edge bg-bench px-1.5 text-xs font-semibold">{conversation.label}</span>
            </p>
            <Answer text={m.text} />
          </li>
        ))}
      </ol>
      {conversation.can_ask && (
        <form onSubmit={submit} className="mt-4">
          <label htmlFor={`question-${conversation.id}`} className="block text-sm font-semibold">Ask a follow-up question</label>
          <textarea id={`question-${conversation.id}`} value={question} maxLength={2000} rows={2}
                    onChange={(e) => setQuestion(e.target.value)}
                    className="mt-1 block w-full max-w-[72ch] rounded-control border border-edge bg-paper px-3 py-2" />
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
