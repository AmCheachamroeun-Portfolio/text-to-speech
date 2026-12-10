import type { ApiErrorBody } from "./types";

export class ApiError extends Error {
  readonly code: string;
  readonly hint: string | null;
  readonly status: number;
  readonly details: Record<string, unknown>;
  constructor(status: number, body: ApiErrorBody) {
    super(body.message);
    this.name = "ApiError";
    this.status = status;
    this.code = body.code;
    this.hint = body.hint ?? null;
    this.details = body.details ?? {};
  }
}

const BASE = "/api";

async function parseError(res: Response): Promise<ApiError> {
  try {
    const data = (await res.json()) as { error?: ApiErrorBody };
    if (data.error) return new ApiError(res.status, data.error);
  } catch {
    /* not JSON */
  }
  return new ApiError(res.status, { code: "http_error", message: `The request failed (${res.status}).`, hint: "Check that the backend is running." });
}

async function request<T>(method: string, path: string, body?: unknown, form?: FormData, as: "json" | "blob" = "json"): Promise<T> {
  const init: RequestInit = { method };
  if (form) init.body = form;
  else if (body !== undefined) {
    init.body = JSON.stringify(body);
    init.headers = { "Content-Type": "application/json" };
  }
  let res: Response;
  try {
    res = await fetch(BASE + path, init);
  } catch {
    throw new ApiError(0, { code: "offline", message: "Cannot reach the local Voice Cloning Studio backend.", hint: "Start it with ./start.sh and reload this page." });
  }
  if (!res.ok) throw await parseError(res);
  if (res.status === 204) return undefined as T;
  if (as === "blob") return (await res.blob()) as T;
  return (await res.json()) as T;
}

export const api = {
  get: <T>(path: string) => request<T>("GET", path),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, body ?? {}),
  put: <T>(path: string, body: unknown) => request<T>("PUT", path, body),
  patch: <T>(path: string, body: unknown) => request<T>("PATCH", path, body),
  del: <T>(path: string, confirm = true) => request<T>("DELETE", path + (confirm ? (path.includes("?") ? "&" : "?") + "confirm=true" : "")),
  upload: <T>(path: string, form: FormData) => request<T>("POST", path, undefined, form),
  blob: (path: string, body: unknown) => request<Blob>("POST", path, body, undefined, "blob"),
};

export const url = (path: string) => BASE + path;

export function errorMessage(err: unknown): { message: string; hint: string | null } {
  if (err instanceof ApiError) return { message: err.message, hint: err.hint };
  if (err instanceof Error) return { message: err.message, hint: null };
  return { message: "Something went wrong.", hint: null };
}
