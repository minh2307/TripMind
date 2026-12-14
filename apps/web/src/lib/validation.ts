export type FieldErrors<K extends string = string> = Partial<Record<K, string>>;

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const TIME_HHMM_RE = /^([01]\d|2[0-3]):[0-5]\d$/;
const INT_RE = /^-?\d+$/;

function capitalizeFirst(text: string): string {
  if (!text) return text;
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function hasValidationErrors<K extends string>(errors: FieldErrors<K>): boolean {
  return Object.values(errors).some((msg) => Boolean(msg));
}

export function validateRequiredText(
  value: string,
  label: string,
  opts: { min?: number; max?: number } = {}
): string | undefined {
  const trimmed = value.trim();
  const cap = capitalizeFirst(label);
  if (!trimmed) {
    return `Vui lòng nhập ${label}.`;
  }
  if (opts.min !== undefined && trimmed.length < opts.min) {
    return `${cap} phải có ít nhất ${opts.min} ký tự.`;
  }
  if (opts.max !== undefined && trimmed.length > opts.max) {
    return `${cap} không được vượt quá ${opts.max} ký tự.`;
  }
  return undefined;
}

export function validateOptionalText(
  value: string,
  label: string,
  max: number
): string | undefined {
  const trimmed = value.trim();
  if (trimmed.length > max) {
    return `${capitalizeFirst(label)} không được vượt quá ${max} ký tự.`;
  }
  return undefined;
}

export function validateEmail(value: string): string | undefined {
  const trimmed = value.trim();
  if (!trimmed) {
    return "Vui lòng nhập email.";
  }
  if (trimmed.length > 254) {
    return "Email không được vượt quá 254 ký tự.";
  }
  if (!EMAIL_RE.test(trimmed) || trimmed.includes("..")) {
    return "Email không đúng định dạng (ví dụ: ten@tripmind.vn).";
  }
  const [local, domain] = trimmed.split("@");
  if (!local || !domain || local.startsWith(".") || local.endsWith(".") || domain.startsWith(".") || domain.endsWith(".")) {
    return "Email không đúng định dạng (ví dụ: ten@tripmind.vn).";
  }
  return undefined;
}

export function validatePassword(
  value: string,
  opts: { min?: number; max?: number } = {}
): string | undefined {
  const min = opts.min ?? 8;
  const max = opts.max ?? 128;
  if (value.length === 0) {
    return "Vui lòng nhập mật khẩu.";
  }
  if (!value.trim()) {
    return "Mật khẩu không được chỉ chứa khoảng trắng.";
  }
  if (value.length < min) {
    return `Mật khẩu phải có ít nhất ${min} ký tự.`;
  }
  if (value.length > max) {
    return `Mật khẩu không được vượt quá ${max} ký tự.`;
  }
  return undefined;
}

export function validateInt(
  value: string,
  label: string,
  opts: { min?: number; max?: number } = {}
): string | undefined {
  const trimmed = value.trim();
  const cap = capitalizeFirst(label);
  if (!trimmed) {
    return `Vui lòng nhập ${label}.`;
  }
  if (!INT_RE.test(trimmed)) {
    if (opts.min === 0) {
      return `${cap} phải là số nguyên không âm (≥ 0).`;
    }
    if (opts.min === 1) {
      return `${cap} phải là số nguyên dương (> 0).`;
    }
    return `${cap} phải là số nguyên hợp lệ.`;
  }
  const parsed = Number(trimmed);
  if (!Number.isSafeInteger(parsed)) {
    return `${cap} vượt quá giới hạn số hợp lệ.`;
  }
  if (opts.min !== undefined && parsed < opts.min) {
    if (opts.min === 0) {
      return `${cap} phải là số nguyên không âm (≥ 0).`;
    }
    if (opts.min === 1) {
      return `${cap} phải là số nguyên dương (> 0).`;
    }
    return `${cap} phải lớn hơn hoặc bằng ${opts.min.toLocaleString("vi-VN")}.`;
  }
  if (opts.max !== undefined && parsed > opts.max) {
    return `${cap} không được vượt quá ${opts.max.toLocaleString("vi-VN")}.`;
  }
  return undefined;
}

export function validateIsoDate(value: string, label: string): string | undefined {
  const trimmed = value.trim();
  const cap = capitalizeFirst(label);
  if (!trimmed) {
    return `Vui lòng chọn ${label}.`;
  }
  if (!ISO_DATE_RE.test(trimmed)) {
    return `${cap} không đúng định dạng ngày hợp lệ (YYYY-MM-DD).`;
  }
  const [yStr, mStr, dStr] = trimmed.split("-");
  const y = Number(yStr);
  const m = Number(mStr);
  const d = Number(dStr);
  const dt = new Date(Date.UTC(y, m - 1, d));
  if (
    dt.getUTCFullYear() !== y ||
    dt.getUTCMonth() !== m - 1 ||
    dt.getUTCDate() !== d
  ) {
    return `${cap} không phải ngày lịch hợp lệ.`;
  }
  return undefined;
}

export function validateDateRange(
  startDate: string,
  endDate: string
): { startDate?: string; endDate?: string } {
  const startErr = validateIsoDate(startDate, "ngày bắt đầu");
  const endErr = validateIsoDate(endDate, "ngày kết thúc");
  if (!startErr && !endErr && endDate.trim() < startDate.trim()) {
    return {
      endDate: "Ngày kết thúc phải lớn hơn hoặc bằng ngày bắt đầu.",
    };
  }
  return {
    ...(startErr ? { startDate: startErr } : {}),
    ...(endErr ? { endDate: endErr } : {}),
  };
}

export function validateTimeHHMM(
  value: string,
  label: string,
  required = false
): string | undefined {
  const trimmed = value.trim();
  const cap = capitalizeFirst(label);
  if (!trimmed) {
    return required ? `Vui lòng nhập ${label}.` : undefined;
  }
  if (trimmed.length > 20 || !TIME_HHMM_RE.test(trimmed)) {
    return `${cap} phải theo định dạng HH:MM (00:00–23:59).`;
  }
  return undefined;
}

export function validateUuid(value: string, label: string): string | undefined {
  const trimmed = value.trim();
  const cap = capitalizeFirst(label);
  if (!trimmed) {
    return `Vui lòng nhập ${label}.`;
  }
  if (!UUID_RE.test(trimmed)) {
    return `${cap} không đúng định dạng mã hợp lệ.`;
  }
  return undefined;
}

export function validateOneOf(
  value: string,
  allowed: readonly string[],
  label: string
): string | undefined {
  if (!allowed.includes(value)) {
    return `${capitalizeFirst(label)} đã chọn không hợp lệ.`;
  }
  return undefined;
}

export function validateJsonObject(value: string, label: string): string | undefined {
  const trimmed = value.trim();
  const cap = capitalizeFirst(label);
  if (!trimmed) {
    return `Vui lòng nhập ${label}.`;
  }
  try {
    const parsed: unknown = JSON.parse(trimmed);
    if (!parsed || Array.isArray(parsed) || typeof parsed !== "object" || Object.keys(parsed).length === 0) {
      return `${cap} phải là đối tượng JSON khác rỗng.`;
    }
  } catch {
    return `${cap} không phải JSON hợp lệ.`;
  }
  return undefined;
}
