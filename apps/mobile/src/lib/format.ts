/** Display formatting shared with apps/web/src/lib/api.ts. Pure: no React Native imports, so `node --test` can load it. */

export function formatVnd(amount: number | null | undefined): string {
  if (amount === null || amount === undefined) return "Chưa rõ";
  return `${new Intl.NumberFormat("vi-VN").format(amount)} ₫`;
}

export function formatTicketPrice(amount: number | null | undefined): string {
  return amount === 0 ? "Miễn phí" : formatVnd(amount);
}

/** ISO date to dd/mm/yyyy without going through a time zone. */
export function formatDate(value: string | null | undefined): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value ?? "");
  return match ? `${match[3]}/${match[2]}/${match[1]}` : value ?? "";
}

export function formatOpeningHours(value: Record<string, unknown> | null | undefined): string {
  const unknown = "Chưa có dữ liệu xác minh";
  const days = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"];
  const labels = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật"];
  if (!Array.isArray(value?.rules) || !value.rules.length || value.rules.length > 32) return unknown;
  const result: string[] = [];
  for (const rule of value.rules) {
    if (!rule || !Array.isArray(rule.days) || !rule.days.length || rule.days.length > 7
      || rule.days.some((day: unknown) => typeof day !== "string" || !days.includes(day))) return unknown;
    const indices: number[] = rule.days.map((day: string) => days.indexOf(day));
    if (new Set(indices).size !== indices.length) return unknown;
    const continuous = indices.every((day, index) => !index || day === indices[index - 1] + 1);
    const dayText = continuous && indices.length === 7 ? "Hằng ngày"
      : continuous && indices.length > 1 ? `${labels[indices[0]]}–${labels[indices[indices.length - 1]]}`
      : indices.map((day) => labels[day]).join(", ");
    if (rule.state === "closed") {
      result.push(`${dayText}: Đóng cửa`);
      continue;
    }
    if (rule.state !== "open" || !Array.isArray(rule.intervals) || !rule.intervals.length || rule.intervals.length > 8) return unknown;
    const intervals: string[] = [];
    for (const interval of rule.intervals) {
      if (!interval || typeof interval.start !== "string" || typeof interval.end !== "string"
        || !/^([01]\d|2[0-3]):[0-5]\d$/.test(interval.start)
        || !/^(([01]\d|2[0-3]):[0-5]\d|24:00)$/.test(interval.end)
        || typeof interval.ends_next_day !== "boolean") return unknown;
      intervals.push(interval.start === "00:00" && interval.end === "24:00" ? "Mở cả ngày"
        : `${interval.start}–${interval.end}${interval.ends_next_day ? " (ngày hôm sau)" : ""}`);
    }
    result.push(`${dayText}: ${intervals.join(", ")}`);
  }
  return result.join("; ");
}

export function formatTransportMode(mode: string): string {
  return ({ CAR: "Ô tô", MOTORCYCLE: "Xe máy", WALKING: "Đi bộ" } as Record<string, string>)[mode] || "Di chuyển";
}

export function getDateForDayNumber(startDate: string | undefined, dayNumber: number): string | null {
  if (!startDate) return null;
  const parts = startDate.split("-").map((n) => parseInt(n, 10));
  if (parts.length !== 3 || parts.some((n) => !Number.isFinite(n))) return null;
  const dt = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2] + Math.max(0, dayNumber - 1)));
  return dt.toISOString().slice(0, 10);
}

export function isOutdoorCategory(category: string | undefined): boolean {
  return category === "BEACH" || category === "MOUNTAIN";
}

export const CATEGORY_LABELS: Record<string, string> = {
  BEACH: "Biển",
  MOUNTAIN: "Núi",
  CULTURE: "Văn hóa",
  FOOD: "Ẩm thực",
  ENTERTAINMENT: "Giải trí",
};

export const CATEGORY_CHIPS = [
  { value: "", label: "Tất cả" },
  ...Object.entries(CATEGORY_LABELS).map(([value, label]) => ({ value, label })),
];

export const TRANSPORT_MODES = ["CAR", "MOTORCYCLE", "WALKING"] as const;

/** Local calendar date; toISOString would give yesterday during a Vietnamese morning. */
export function dateFromToday(days: number): string {
  const date = new Date();
  date.setDate(date.getDate() + days);
  return [date.getFullYear(), date.getMonth() + 1, date.getDate()].map((part) => String(part).padStart(2, "0")).join("-");
}

export function formatDuration(minutes: number | null | undefined): string {
  if (minutes === null || minutes === undefined) return "Chưa rõ";
  const rounded = Math.round(minutes);
  if (rounded < 60) return `${rounded} phút`;
  const rest = rounded % 60;
  return rest ? `${Math.floor(rounded / 60)} giờ ${rest} phút` : `${Math.floor(rounded / 60)} giờ`;
}

export function formatDistance(km: number | null | undefined): string {
  if (km === null || km === undefined) return "Chưa rõ";
  return `${new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 1 }).format(km)} km`;
}
