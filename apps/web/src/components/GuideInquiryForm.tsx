"use client";

import { useEffect, useState, type FormEvent } from "react";
import { FieldError } from "@/components/FieldError";
import { DailyWeatherStrip } from "@/components/WeatherStrip";
import { ApiError, apiFetch, type DailyWeatherResponse } from "@/lib/api";
import { validateInt, validateIsoDate, validateRequiredText } from "@/lib/validation";

export function GuideInquiryForm({ guideId, guideName, provinceCode, onCancel }: {
  guideId: string;
  guideName: string;
  provinceCode: string;
  onCancel: () => void;
}) {
  const [date, setDate] = useState("");
  const [groupSize, setGroupSize] = useState("2");
  const [message, setMessage] = useState("");
  const [weather, setWeather] = useState<DailyWeatherResponse | null>(null);
  const [error, setError] = useState<string>();
  const [sending, setSending] = useState(false);
  const [sent, setSent] = useState(false);

  useEffect(() => {
    setWeather(null);
    if (validateIsoDate(date, "ngày dự kiến")) return;
    const controller = new AbortController();
    const query = new URLSearchParams({ province_code: provinceCode, start_date: date, end_date: date, mode: "daily" });
    apiFetch<DailyWeatherResponse>(`/api/v1/weather/forecast?${query}`, { signal: controller.signal })
      .then((data) => { if (!controller.signal.aborted) setWeather(data); })
      .catch(() => {});
    return () => controller.abort();
  }, [date, provinceCode]);

  async function send(event: FormEvent) {
    event.preventDefault();
    if (sending) return;
    const invalid = validateIsoDate(date, "ngày dự kiến")
      || validateInt(groupSize, "số khách", { min: 1, max: 50 })
      || validateRequiredText(message, "nội dung yêu cầu", { min: 3, max: 1000 });
    setError(invalid);
    if (invalid) return;
    setSending(true);
    try {
      await apiFetch("/api/v1/guide/micro-tour-inquiries", {
        method: "POST",
        body: JSON.stringify({
          guide_user_id: guideId, province_code: provinceCode, preferred_date: date,
          group_size: Number(groupSize), message: message.trim(),
        }),
      });
      setSent(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Không thể gửi yêu cầu. Vui lòng thử lại.");
    } finally {
      setSending(false);
    }
  }

  if (sent) return <p role="status" className="text-body-sm font-semibold text-primary">Đã gửi yêu cầu đến {guideName}.</p>;

  return (
    <form noValidate onSubmit={send} className="space-y-2 rounded-lg border border-outline-variant p-3 text-body-sm">
      <p className="font-semibold">Gửi yêu cầu đến {guideName}</p>
      <p className="text-on-surface-variant">Bạn liên hệ và thỏa thuận trực tiếp với hướng dẫn viên.</p>
      <label className="grid gap-1">
        Ngày dự kiến
        <input type="date" value={date} onChange={(e) => setDate(e.target.value)}
          className="rounded border border-outline-variant bg-white p-2" />
      </label>
      <label className="grid gap-1">
        Số khách
        <input type="text" inputMode="numeric" value={groupSize} onChange={(e) => setGroupSize(e.target.value)}
          className="rounded border border-outline-variant bg-white p-2" />
      </label>
      {weather && <DailyWeatherStrip weather={weather} compact />}
      <label className="grid gap-1">
        Nội dung yêu cầu
        <textarea rows={2} value={message} onChange={(e) => setMessage(e.target.value)}
          className="rounded border border-outline-variant bg-white p-2" />
      </label>
      <FieldError message={error} />
      <div className="flex gap-2">
        <button type="submit" disabled={sending} className="rounded-lg bg-primary px-3 py-2 text-on-primary">
          {sending ? "Đang gửi…" : "Gửi yêu cầu"}
        </button>
        <button type="button" disabled={sending} onClick={onCancel} className="rounded-lg px-3 py-2">Hủy</button>
      </div>
    </form>
  );
}
