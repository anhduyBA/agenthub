import { expireSession, session } from "./session";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
  }
}

const TEXT: Record<string, string> = {
  forbidden: "Your account cannot do this.",
  conflict: "This action is not available in the current state.",
  idempotency_conflict: "This request changed since it was first sent. Please submit again.",
  payload_too_large: "The input is larger than the allowed size.",
  payment_failed: "Your payment could not be confirmed, so the task was not sent.",
  internal_error: "Something went wrong. Please try again.",
};

/** Câu hiển thị cho người dùng. Mã không có câu riêng thì dùng message của API. */
export function errorText(error: unknown): string {
  if (error instanceof ApiError) return TEXT[error.code] ?? error.message;
  return "Could not reach AgentHub. Check your connection and try again.";
}

export function newKey(): string {
  if (typeof crypto.randomUUID === "function") return crypto.randomUUID();
  // randomUUID chỉ có trên https hoặc localhost; bản demo mở bằng IP nội bộ thì không.
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6]! & 0x0f) | 0x40;
  b[8] = (b[8]! & 0x3f) | 0x80;
  const hex = Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
  return hex.replace(/^(.{8})(.{4})(.{4})(.{4})(.{12})$/, "$1-$2-$3-$4-$5");
}

/**
 * Giữ nguyên Idempotency-Key khi gửi lại cùng nội dung, đổi khoá khi nội dung đổi.
 * Gọi `clear` sau khi thành công để lần gửi kế tiếp là một yêu cầu mới.
 */
export class RetryKey {
  private body = "";
  private key = "";

  for(body: unknown): string {
    const text = JSON.stringify(body);
    if (!this.key || text !== this.body) {
      this.body = text;
      this.key = newKey();
    }
    return this.key;
  }

  clear(): void {
    this.body = "";
    this.key = "";
  }
}

export async function toError(response: Response): Promise<ApiError> {
  const body = await response.json().catch(() => null);
  return new ApiError(
    response.status,
    typeof body?.code === "string" ? body.code : response.status >= 500 ? "internal_error" : "unknown",
    typeof body?.message === "string" ? body.message : "Something went wrong. Please try again.",
  );
}

/** Mọi lời gọi có token đi qua đây: 401 nghĩa là phiên hết hạn. */
export async function authFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const token = path === "/v1/auth/login" ? undefined : session.get()?.access_token;
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(path, { ...init, headers, cache: "no-store" });
  // Chỉ xoá đúng phiên đã gửi: tab khác có thể vừa đăng nhập lại.
  if (response.status === 401 && token && session.get()?.access_token === token) expireSession();
  if (!response.ok) throw await toError(response);
  return response;
}

export async function get<T>(path: string): Promise<T> {
  return (await authFetch(path)).json();
}

export async function post<T>(path: string, body: unknown, key: string): Promise<T> {
  const user = session.get()?.account.user_id;
  const response = await authFetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "Idempotency-Key": key },
    body: JSON.stringify(body),
  });
  const result = await response.json();
  // Tab khác vừa đổi tài khoản: không ghi lịch sử vào tài khoản mới.
  if (session.get()?.account.user_id !== user) throw new ApiError(409, "", "The account changed. Please reload.");
  return result;
}
