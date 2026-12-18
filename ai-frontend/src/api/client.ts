import type {
  AiStatusResponse,
  DemandForecastRequest,
  DemandForecastResponse,
  FraudPredictRequest,
  FraudPredictResponse,
} from "../types/api";

export class AiApiError extends Error {
  readonly status: number;
  readonly detail: unknown;
  readonly isNetworkError: boolean;

  constructor(message: string, status: number, detail: unknown = null, isNetworkError = false) {
    super(message);
    this.name = "AiApiError";
    this.status = status;
    this.detail = detail;
    this.isNetworkError = isNetworkError;
  }
}

function buildUrl(path: string): string {
  const base = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() ?? "";
  const cleanBase = base.replace(/\/+$/, "");
  const cleanPath = path.startsWith("/") ? path : `/${path}`;
  return cleanBase ? `${cleanBase}${cleanPath}` : cleanPath;
}

function extractMessage(status: number, detail: unknown): string {
  if (typeof detail === "string" && detail.trim().length > 0) return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    const parts = detail
      .map((item) => {
        if (item && typeof item === "object" && "msg" in item) {
          const loc =
            "loc" in item && Array.isArray((item as { loc?: unknown }).loc)
              ? `${(item as { loc: unknown[] }).loc.slice(1).join(".")}: `
              : "";
          return `${loc}${String((item as { msg: unknown }).msg)}`;
        }
        return String(item);
      })
      .filter(Boolean);
    if (parts.length > 0) return parts.join(" • ");
  }
  if (detail && typeof detail === "object" && "message" in detail) {
    return String((detail as { message: unknown }).message);
  }
  return `Backend returned HTTP ${status}.`;
}

async function postJson<TReq, TRes>(path: string, payload: TReq): Promise<TRes> {
  let response: Response;
  try {
    response = await fetch(buildUrl(path), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  } catch (err) {
    throw new AiApiError(
      "Cannot reach FastAPI backend. Start uvicorn on the configured proxy target and retry.",
      0,
      err instanceof Error ? err.message : String(err),
      true
    );
  }

  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }

  if (!response.ok) {
    const detail =
      body && typeof body === "object" && "detail" in body
        ? (body as { detail: unknown }).detail
        : body;
    throw new AiApiError(extractMessage(response.status, detail), response.status, detail, false);
  }

  return body as TRes;
}

export const aiClient = {
  async getStatus(): Promise<AiStatusResponse> {
    let response: Response;
    try {
      response = await fetch(buildUrl("/api/v1/ai/status"));
    } catch (err) {
      throw new AiApiError(
        "Unable to fetch /api/v1/ai/status. Verify FastAPI is running.",
        0,
        err instanceof Error ? err.message : String(err),
        true
      );
    }

    let body: unknown = null;
    try {
      body = await response.json();
    } catch {
      body = null;
    }

    if (!response.ok) {
      const detail =
        body && typeof body === "object" && "detail" in body
          ? (body as { detail: unknown }).detail
          : body;
      throw new AiApiError(extractMessage(response.status, detail), response.status, detail, false);
    }

    return body as AiStatusResponse;
  },

  predictFraud(payload: FraudPredictRequest): Promise<FraudPredictResponse> {
    return postJson<FraudPredictRequest, FraudPredictResponse>("/api/v1/ai/fraud/predict", payload);
  },

  forecastDemand(payload: DemandForecastRequest): Promise<DemandForecastResponse> {
    return postJson<DemandForecastRequest, DemandForecastResponse>("/api/v1/ai/demand/forecast", payload);
  },
};
