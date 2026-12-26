"use client";

import Link from "next/link";
import { useId, useState, type FormEvent } from "react";
import { FieldError } from "@/components/FieldError";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { validateRequiredText } from "@/lib/validation";

interface KnowledgeAnswer {
  answer: string;
  grounded: boolean;
  refused_out_of_scope: boolean;
  citations: { destination_id: string; canonical_name: string }[];
}

export function DestinationKnowledge({ provinceCode, initialQuestion = "" }: {
  provinceCode?: string;
  initialQuestion?: string;
}) {
  const { token } = useAuth();
  const errorId = useId();
  const [question, setQuestion] = useState(initialQuestion);
  const [answer, setAnswer] = useState<KnowledgeAnswer | null>(null);
  const [fieldError, setFieldError] = useState<string>();
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function ask(event: FormEvent) {
    event.preventDefault();
    if (loading) return;
    setError(null);
    setAnswer(null);
    const validation = validateRequiredText(question, "câu hỏi", { min: 2, max: 1000 });
    setFieldError(validation);
    if (validation) return;
    if (!token) {
      setError("Vui lòng đăng nhập để hỏi trợ lý du lịch.");
      return;
    }
    setLoading(true);
    try {
      setAnswer(await apiFetch<KnowledgeAnswer>("/api/v1/ai/knowledge-query", {
        method: "POST",
        body: JSON.stringify({ question: question.trim(), province_code: provinceCode || null, top_k: 3 }),
      }));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Chưa thể trả lời. Bạn thử lại nhé.");
    } finally {
      setLoading(false);
    }
  }

  const supported = answer?.grounded && !answer.refused_out_of_scope && Boolean(answer.citations?.length);
  return (
    <section className="space-y-3 rounded-xl border border-outline-variant bg-surface-container-low p-4">
      <h3 className="font-headline-sm text-headline-sm text-on-surface">Hỏi đáp về điểm đến</h3>
      <form noValidate onSubmit={ask} className="space-y-2.5">
        <textarea
          rows={2}
          aria-label="Câu hỏi về điểm đến"
          aria-invalid={Boolean(fieldError)}
          aria-describedby={fieldError ? errorId : undefined}
          value={question}
          disabled={loading}
          onChange={(event) => {
            setQuestion(event.target.value);
            setFieldError(undefined);
            setError(null);
            setAnswer(null);
          }}
          placeholder="Nhập câu hỏi về điểm đến..."
          className="w-full rounded-lg border border-outline-variant bg-surface-container-lowest px-3 py-2 text-body-md"
        />
        <FieldError id={errorId} message={fieldError} className="text-xs font-medium text-error" />
        <button type="submit" disabled={loading}
          className="w-full rounded-lg bg-primary px-4 py-2 text-body-sm font-semibold text-on-primary disabled:opacity-60">
          {loading ? "Đang tìm câu trả lời…" : error && token ? "Thử lại" : "Hỏi trợ lý"}
        </button>
      </form>
      {error && <p role="alert" className="rounded-lg bg-error-container p-3 text-body-sm text-on-error-container">{error}</p>}
      {answer && (
        <div className="space-y-3 rounded-xl border border-outline-variant bg-surface-container-lowest p-4">
          {!supported && <p className="text-body-sm font-semibold text-tertiary">Chưa đủ thông tin để trả lời</p>}
          {(supported || answer.refused_out_of_scope) && <p className="whitespace-pre-line text-body-md">{answer.answer}</p>}
          {supported && (
            <ul className="flex flex-wrap gap-2" aria-label="Địa điểm được trích dẫn">
              {answer.citations.map((citation) => (
                <li key={citation.destination_id}>
                  <Link href={`/explore?poi=${encodeURIComponent(citation.destination_id)}`}
                    className="inline-block rounded-full bg-primary-fixed px-3 py-1 text-body-sm text-on-primary-fixed-variant underline">
                    {citation.canonical_name}
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}
