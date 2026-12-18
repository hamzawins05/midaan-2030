import type {
  HealthResponse,
  MatchInventoryResponse,
  MatchListResponse,
  MatchSummary,
  StadiumListResponse,
  TokenResponse,
  UserProfileResponse,
} from "../types/api";

export class ApiClientError extends Error {
  readonly status: number;
  readonly detail: unknown;
  readonly isNetworkError: boolean;

  constructor(message: string, status: number, detail: unknown = null, isNetworkError = false) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.detail = detail;
    this.isNetworkError = isNetworkError;
  }
}

const TOKEN_STORAGE_KEY = "midaan_2030_fan_token";

export function getStoredToken(): string | null {
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token: string | null): void {
  try {
    if (token) {
      window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      window.localStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // Ignore storage quota or privacy mode errors
  }
}

function buildUrl(path: string): string {
  const configuredBase = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() ?? "";
  const normalizedBase = configuredBase.replace(/\/+$/, "");
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  return normalizedBase ? `${normalizedBase}${normalizedPath}` : normalizedPath;
}

function formatErrorMessage(status: number, detail: unknown): string {
  const fallbackByStatus: Record<number, string> = {
    401: "Authentication required or session expired (HTTP 401).",
    403: "You do not have permission to perform this action (HTTP 403).",
    404: "Requested resource was not found (HTTP 404).",
    409: "Request conflicted with current resource state (HTTP 409).",
    422: "Please check your submitted fields and try again (HTTP 422).",
  };

  if (typeof detail === "string" && detail.trim().length > 0) {
    return detail;
  }
  if (Array.isArray(detail) && detail.length > 0) {
    const messages = detail
      .map((item) => {
        if (item && typeof item === "object" && "msg" in item) {
          return String((item as { msg: unknown }).msg);
        }
        return String(item);
      })
      .filter(Boolean);
    if (messages.length > 0) {
      return messages.join(" • ");
    }
  }
  if (detail && typeof detail === "object" && "message" in detail) {
    return String((detail as { message: unknown }).message);
  }
  return fallbackByStatus[status] ?? `Request failed with HTTP ${status}.`;
}

async function requestJson<T>(
  path: string,
  options: RequestInit & { auth?: boolean } = {}
): Promise<T> {
  const { auth = false, headers: customHeaders, ...fetchOptions } = options;
  const headers = new Headers(customHeaders);

  if (fetchOptions.body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (auth) {
    const token = getStoredToken();
    if (token && !headers.has("Authorization")) {
      headers.set("Authorization", `Bearer ${token}`);
    }
  }

  let response: Response;
  try {
    response = await fetch(buildUrl(path), {
      ...fetchOptions,
      headers,
    });
  } catch (err) {
    throw new ApiClientError(
      "Unable to reach the MIDAAN 2030 API server. Check that FastAPI is running and reachable.",
      0,
      err instanceof Error ? err.message : String(err),
      true
    );
  }

  let parsedBody: unknown = null;
  const contentType = response.headers.get("content-type") ?? "";
  if (contentType.includes("application/json")) {
    try {
      parsedBody = await response.json();
    } catch {
      parsedBody = null;
    }
  } else {
    const textBody = await response.text().catch(() => "");
    parsedBody = textBody || null;
  }

  if (!response.ok) {
    const detail =
      parsedBody && typeof parsedBody === "object" && "detail" in parsedBody
        ? (parsedBody as { detail: unknown }).detail
        : parsedBody;
    throw new ApiClientError(formatErrorMessage(response.status, detail), response.status, detail, false);
  }

  return parsedBody as T;
}

export const apiClient = {
  getHealth(): Promise<HealthResponse> {
    return requestJson<HealthResponse>("/health");
  },

  listMatches(params: { city?: string; limit?: number; offset?: number } = {}): Promise<MatchListResponse> {
    const search = new URLSearchParams();
    if (params.city && params.city.trim()) search.set("city", params.city.trim());
    if (typeof params.limit === "number") search.set("limit", String(params.limit));
    if (typeof params.offset === "number") search.set("offset", String(params.offset));
    const qs = search.toString();
    return requestJson<MatchListResponse>(`/api/v1/matches${qs ? `?${qs}` : ""}`);
  },

  getMatch(matchId: number): Promise<MatchSummary> {
    return requestJson<MatchSummary>(`/api/v1/matches/${matchId}`);
  },

  getMatchInventory(matchId: number): Promise<MatchInventoryResponse> {
    return requestJson<MatchInventoryResponse>(`/api/v1/matches/${matchId}/inventory`);
  },

  listStadiums(params: { city?: string; limit?: number; offset?: number } = {}): Promise<StadiumListResponse> {
    const search = new URLSearchParams();
    if (params.city && params.city.trim()) search.set("city", params.city.trim());
    if (typeof params.limit === "number") search.set("limit", String(params.limit));
    if (typeof params.offset === "number") search.set("offset", String(params.offset));
    const qs = search.toString();
    return requestJson<StadiumListResponse>(`/api/v1/stadiums${qs ? `?${qs}` : ""}`);
  },

  login(payload: { email: string; password: string }): Promise<TokenResponse> {
    return requestJson<TokenResponse>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  register(payload: {
    email: string;
    password: string;
    full_name?: string;
    nationality_code?: string;
  }): Promise<UserProfileResponse> {
    return requestJson<UserProfileResponse>("/api/v1/auth/register", {
      method: "POST",
      body: JSON.stringify({ ...payload, role: "fan" }),
    });
  },

  getMe(): Promise<UserProfileResponse> {
    return requestJson<UserProfileResponse>("/api/v1/auth/me", { auth: true });
  },
};
