import { z } from "zod";
import { TokenPairSchema } from "./schemas";

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") ?? "";
const ACCESS_KEY = "modelmesh_access_token";
const REFRESH_KEY = "modelmesh_refresh_token";
const ACTIVE_ORG_KEY = "modelmesh_active_org_id";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId?: string;

  constructor(message: string, status: number, code = "api_error", requestId?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
  }
}

export const tokenStorage = {
  getAccess(): string | null {
    return window.sessionStorage.getItem(ACCESS_KEY);
  },
  getRefresh(): string | null {
    return window.sessionStorage.getItem(REFRESH_KEY);
  },
  setTokens(access: string, refresh: string): void {
    window.sessionStorage.setItem(ACCESS_KEY, access);
    window.sessionStorage.setItem(REFRESH_KEY, refresh);
  },
  clear(): void {
    window.sessionStorage.removeItem(ACCESS_KEY);
    window.sessionStorage.removeItem(REFRESH_KEY);
  },
  getActiveOrg(): string | null {
    return window.sessionStorage.getItem(ACTIVE_ORG_KEY);
  },
  setActiveOrg(orgId: string | null): void {
    if (orgId) {
      window.sessionStorage.setItem(ACTIVE_ORG_KEY, orgId);
    } else {
      window.sessionStorage.removeItem(ACTIVE_ORG_KEY);
    }
  },
};

let inflightRefresh: Promise<string | null> | null = null;

async function tryRefreshAccessToken(): Promise<string | null> {
  const refresh = tokenStorage.getRefresh();
  if (!refresh) return null;

  if (!inflightRefresh) {
    inflightRefresh = (async () => {
      try {
        const res = await fetch(`${API_BASE}/api/v1/auth/refresh`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ refresh_token: refresh }),
        });
        if (!res.ok) {
          tokenStorage.clear();
          return null;
        }
        const parsed = TokenPairSchema.parse(await res.json());
        tokenStorage.setTokens(parsed.access_token, parsed.refresh_token);
        return parsed.access_token;
      } catch {
        tokenStorage.clear();
        return null;
      } finally {
        inflightRefresh = null;
      }
    })();
  }
  return inflightRefresh;
}

interface RequestOptions {
  method?: "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
  body?: unknown;
  auth?: boolean;
  retryOn401?: boolean;
}

async function parseErrorResponse(res: Response): Promise<ApiError> {
  try {
    const json = (await res.json()) as {
      error?: { code?: string; message?: string; request_id?: string };
    };
    const err = json.error;
    if (err?.message) {
      return new ApiError(err.message, res.status, err.code ?? "api_error", err.request_id);
    }
  } catch {
    // Fallback to HTTP status text when error body is not JSON.
  }
  return new ApiError(res.statusText || `Request failed (${res.status})`, res.status);
}

export async function apiRequest<T>(
  path: string,
  schema: z.ZodType<T> | null,
  options: RequestOptions = {},
): Promise<T> {
  const { method = "GET", body, auth = true, retryOn401 = true } = options;
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (auth) {
    const token = tokenStorage.getAccess();
    if (token) headers.Authorization = `Bearer ${token}`;
  }

  const res = await fetch(`${API_BASE}${path}`, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });

  if (res.status === 401 && auth && retryOn401) {
    const refreshed = await tryRefreshAccessToken();
    if (refreshed) {
      return apiRequest<T>(path, schema, { ...options, retryOn401: false });
    }
  }

  if (!res.ok) {
    throw await parseErrorResponse(res);
  }

  if (res.status === 204 || schema === null) {
    return undefined as T;
  }

  const data: unknown = await res.json();
  return schema.parse(data);
}
