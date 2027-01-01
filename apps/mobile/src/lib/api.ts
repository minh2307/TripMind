import { API_BASE_URL } from "@/lib/config";

export class ApiError extends Error {
  status: number;
  errorCode: string;

  constructor(message: string, status: number, errorCode = "API_ERROR") {
    super(message);
    this.status = status;
    this.errorCode = errorCode;
  }
}

/** The signed-in session, owned by AuthProvider. Kept here so every request can read it. */
let sessionToken: string | null = null;
let onSessionExpired: (() => void) | null = null;

export function setSession(token: string | null, expired?: () => void): void {
  sessionToken = token;
  if (expired) onSessionExpired = expired;
}

type ApiRequest = Omit<RequestInit, "body" | "signal"> & {
  /** `null` sends the request signed out; omitted uses the current session. */
  token?: string | null;
  body?: unknown;
  timeoutMs?: number;
};

export async function apiFetch<T>(path: string, options: ApiRequest = {}): Promise<T> {
  const { token, headers, body, timeoutMs = 20_000, ...rest } = options;
  const authToken = token !== undefined ? token : sessionToken;
  const merged = new Headers(headers);
  merged.set("Accept", "application/json");
  if (body !== undefined) merged.set("Content-Type", "application/json");
  if (authToken) merged.set("Authorization", `Bearer ${authToken}`);

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  let res: Response;
  try {
    res = await fetch(`${API_BASE_URL}${path}`, {
      ...rest,
      headers: merged,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: controller.signal,
    });
  } catch {
    throw new ApiError(
      controller.signal.aborted
        ? "Máy chủ phản hồi quá lâu. Vui lòng thử lại."
        : "Không kết nối được tới máy chủ. Kiểm tra mạng rồi thử lại.",
      0,
      "NETWORK_ERROR",
    );
  } finally {
    clearTimeout(timer);
  }

  if (res.status === 204) return undefined as T;

  const text = await res.text();
  let data: Record<string, unknown> = {};
  try {
    data = text ? (JSON.parse(text) as Record<string, unknown>) : {};
  } catch {
    data = {};
  }

  if (!res.ok) {
    const code = typeof data.error_code === "string" ? data.error_code : "HTTP_ERROR";
    // A rejected session ends the sign-in; a wrong password on the sign-in form does not.
    if (res.status === 401 && authToken && authToken === sessionToken) onSessionExpired?.();
    throw new ApiError(messageFor(res.status, code, data.detail), res.status, code);
  }
  return data as T;
}

/** Traveler-facing wording. Server details are English and written for developers. */
function messageFor(status: number, code: string, detail: unknown): string {
  const known: Record<string, string> = {
    INVALID_CREDENTIALS: "Email hoặc mật khẩu không đúng.",
    EMAIL_ALREADY_EXISTS: "Email này đã có tài khoản. Hãy đăng nhập.",
    PASSWORD_CONFIRMATION_FAILED: "Mật khẩu không đúng. Tài khoản chưa bị xoá.",
    ACCOUNT_DELETION_NOT_SELF_SERVICE: "Tài khoản quản trị không tự xoá được trong ứng dụng. Hãy liên hệ hỗ trợ.",
    SECURITY_STORE_UNAVAILABLE: "Dịch vụ đăng nhập đang tạm gián đoạn. Vui lòng thử lại sau.",
    VALIDATION_ERROR: "Thông tin gửi đi chưa hợp lệ. Vui lòng kiểm tra lại.",
  };
  if (known[code]) return known[code];
  if (status === 401) return "Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.";
  if (status === 429) return "Bạn thao tác quá nhanh. Vui lòng chờ một phút rồi thử lại.";
  if (status >= 500) return "Máy chủ đang gặp sự cố. Vui lòng thử lại sau.";
  return typeof detail === "string" && detail ? detail : `Yêu cầu không thành công (mã ${status}).`;
}
