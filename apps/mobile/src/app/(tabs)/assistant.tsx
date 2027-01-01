import { useRouter } from "expo-router";
import { useRef, useState, type ComponentRef } from "react";
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";

import { AiGate } from "@/components/ai-gate";
import { Button, Card, Chip, Notice, text } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { MIN_TOUCH, colors, radius, space } from "@/lib/theme";
import type { KnowledgeCitation, KnowledgeQueryResponse } from "@/lib/types";

interface Turn {
  id: string;
  question: string;
  answer: string;
  citations: KnowledgeCitation[];
  failed: boolean;
  report: "idle" | "choosing" | "sending" | "sent" | "failed";
}

const SUGGESTIONS = ["3 ngày ở Đà Nẵng ăn gì?", "Bãi biển ở Khánh Hòa", "Trời mưa: bảo tàng ở Hà Nội"];

const REPORT_REASONS = [
  { value: "INACCURATE", label: "Sai thông tin" },
  { value: "OFFENSIVE", label: "Phản cảm" },
  { value: "UNSAFE", label: "Nguy hiểm" },
  { value: "OTHER", label: "Khác" },
] as const;

export default function AssistantScreen() {
  return (
    <AiGate>
      <Conversation />
    </AiGate>
  );
}

function Conversation() {
  const router = useRouter();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const scroll = useRef<ComponentRef<typeof ScrollView>>(null);

  const patch = (id: string, change: Partial<Turn>) =>
    setTurns((previous) => previous.map((turn) => (turn.id === id ? { ...turn, ...change } : turn)));

  async function ask(raw: string) {
    const question = raw.trim();
    if (question.length < 2 || busy) return;
    setDraft("");
    setBusy(true);
    const id = `${Date.now()}`;
    try {
      const res = await apiFetch<KnowledgeQueryResponse>("/api/v1/ai/knowledge-query", {
        method: "POST",
        body: { question, top_k: 4 },
        timeoutMs: 60_000,
      });
      setTurns((previous) => [
        ...previous,
        { id, question, answer: res.answer, citations: Array.isArray(res.citations) ? res.citations : [], failed: false, report: "idle" },
      ]);
    } catch (err) {
      const answer = err instanceof ApiError ? err.message : "Chưa xử lý được câu hỏi. Vui lòng thử lại.";
      setTurns((previous) => [...previous, { id, question, answer, citations: [], failed: true, report: "idle" }]);
    } finally {
      setBusy(false);
      setTimeout(() => scroll.current?.scrollToEnd({ animated: true }), 50);
    }
  }

  async function report(turn: Turn, reason: string) {
    patch(turn.id, { report: "sending" });
    try {
      await apiFetch("/api/v1/ai/answer-reports", {
        method: "POST",
        body: { reason, question: turn.question.slice(0, 1000), answer: turn.answer.slice(0, 6000) },
      });
      patch(turn.id, { report: "sent" });
    } catch {
      patch(turn.id, { report: "failed" });
    }
  }

  return (
    <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} keyboardVerticalOffset={90} style={styles.flex}>
      <ScrollView ref={scroll} contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
        <Notice>Câu trả lời do AI tạo ra và có thể chưa chính xác. Hãy kiểm tra giờ mở cửa, giá vé trước khi đi.</Notice>
        <Button label="Lập lịch trình bằng AI" icon="calendar-outline" variant="secondary" onPress={() => router.push("/planner")} />

        {turns.length === 0 ? (
          <View style={styles.suggestions}>
            <Text style={text.muted}>Thử hỏi:</Text>
            {SUGGESTIONS.map((suggestion) => (
              <Chip key={suggestion} label={suggestion} selected={false} onPress={() => void ask(suggestion)} />
            ))}
          </View>
        ) : null}

        {turns.map((turn) => (
          <View key={turn.id} style={styles.turn}>
            <View style={styles.question}>
              <Text style={styles.questionText}>{turn.question}</Text>
            </View>
            <Card>
              <Text style={text.muted}>{turn.failed ? "Thông báo" : "Trợ lý AI"}</Text>
              <Text selectable style={text.body}>
                {turn.answer}
              </Text>
              {turn.citations.length > 0 ? (
                <View style={styles.citations}>
                  <Text style={text.muted}>Điểm đến để đối chiếu:</Text>
                  {turn.citations.map((citation) => (
                    <Chip
                      key={citation.destination_id}
                      label={citation.canonical_name}
                      selected={false}
                      onPress={() => router.push({ pathname: "/destination/[id]", params: { id: citation.destination_id } })}
                    />
                  ))}
                </View>
              ) : null}
              {turn.failed ? null : turn.report === "sent" ? (
                <Text style={text.muted}>Đã gửi báo cáo. Cảm ơn bạn.</Text>
              ) : turn.report === "choosing" || turn.report === "sending" || turn.report === "failed" ? (
                <View style={styles.citations}>
                  <Text style={text.muted}>
                    {turn.report === "failed" ? "Chưa gửi được báo cáo. Chọn lại lý do để thử lại:" : "Câu trả lời này có vấn đề gì?"}
                  </Text>
                  <View style={styles.reasons}>
                    {REPORT_REASONS.map((reason) => (
                      <Chip key={reason.value} label={reason.label} selected={false} onPress={() => void report(turn, reason.value)} />
                    ))}
                  </View>
                </View>
              ) : (
                <Button label="Báo cáo câu trả lời" icon="flag-outline" variant="ghost" onPress={() => patch(turn.id, { report: "choosing" })} />
              )}
            </Card>
          </View>
        ))}
        {busy ? <Text style={text.muted}>Trợ lý đang trả lời...</Text> : null}
      </ScrollView>

      <View style={styles.composer}>
        <TextInput
          accessibilityLabel="Câu hỏi cho trợ lý AI"
          placeholder="Hỏi về điểm đến, ẩm thực, chi phí..."
          placeholderTextColor="#94A3B8"
          value={draft}
          onChangeText={setDraft}
          maxLength={1000}
          multiline
          style={styles.input}
        />
        <Button label="Gửi" icon="send" loading={busy} disabled={draft.trim().length < 2} onPress={() => void ask(draft)} />
      </View>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  content: { padding: space.lg, gap: space.md },
  suggestions: { gap: space.sm, alignItems: "flex-start" },
  turn: { gap: space.sm },
  question: { alignSelf: "flex-end", maxWidth: "85%", backgroundColor: colors.primary, borderRadius: radius.lg, padding: space.md },
  questionText: { color: "#FFFFFF", fontSize: 15, lineHeight: 21 },
  citations: { gap: space.sm, alignItems: "flex-start" },
  reasons: { flexDirection: "row", flexWrap: "wrap", gap: space.sm },
  composer: {
    flexDirection: "row",
    alignItems: "flex-end",
    gap: space.sm,
    padding: space.md,
    borderTopWidth: 1,
    borderTopColor: colors.border,
    backgroundColor: colors.surface,
  },
  input: {
    flex: 1,
    minHeight: MIN_TOUCH,
    maxHeight: 120,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius.md,
    paddingHorizontal: space.md,
    paddingVertical: space.sm,
    fontSize: 16,
    color: colors.text,
  },
});
