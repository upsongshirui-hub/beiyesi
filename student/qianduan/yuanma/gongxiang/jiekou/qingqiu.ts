export class ApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
    this.name = "ApiError";
  }
}

// Session credentials stay in an HttpOnly cookie; the CSRF token stays in memory.
let csrfToken = "";
export const setCsrfToken = (value: string) => { csrfToken = value; };

function errorMessage(body: unknown, status: number): string {
  if (body && typeof body === "object") {
    const value = body as { message?: unknown; detail?: unknown; error?: { message?: unknown } };
    for (const message of [value.error?.message, value.message, value.detail]) {
      if (typeof message === "string" && message !== "Not Found") return message;
    }
  }
  if (status === 404) return "请求的内容不存在或尚未开放，请返回课程列表确认。";
  if (status === 403) return "你暂时没有访问权限，请确认班级与课程授权。";
  if (status === 429) return "请求过于频繁，请稍后重试。";
  return "暂时无法完成请求，请稍后重试。";
}

export async function apiResponse(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  headers.set("X-Jinke-Portal", "student");
  if (init.body) headers.set("Content-Type", "application/json");
  const method = (init.method || "GET").toUpperCase();
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    if (csrfToken) headers.set("X-CSRF-Token", csrfToken);
    if (!headers.has("Idempotency-Key")) headers.set("Idempotency-Key", crypto.randomUUID());
  }
  const response = await fetch(`/api/v1${path}`, {
    ...init,
    credentials: "same-origin",
    headers,
  });
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    if (response.status === 401 && path !== "/auth/me") {
      setCsrfToken("");
      window.dispatchEvent(new Event("jinke-session-expired"));
    }
    throw new ApiError(errorMessage(body, response.status), response.status);
  }
  return response;
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const timeout = AbortSignal.timeout(20_000);
  const response = await apiResponse(path, {
    ...init,
    signal: init.signal ? AbortSignal.any([init.signal, timeout]) : timeout,
  });
  if (response.status === 204) return undefined as T;
  if (!response.headers.get("Content-Type")?.includes("application/json"))
    throw new ApiError("服务返回格式异常，请重新载入或联系管理员。", 502);
  const body: unknown = await response.json();
  return body as T;
}

export const post = <T>(path: string, body: unknown = {}, method = "POST", idempotencyKey?: string) =>
  api<T>(path, {
    method,
    body: JSON.stringify(body),
    headers: idempotencyKey ? { "Idempotency-Key": idempotencyKey } : undefined,
  });
export const scope = (scene: string) => `?scene=${encodeURIComponent(scene)}`;
