import type { AiStatusResponse } from "../types/api";
import { AiApiError } from "../api/client";
import { ErrorNotice } from "./ErrorNotice";

interface AiStatusBarProps {
  status: AiStatusResponse | null;
  loading: boolean;
  error: AiApiError | null;
  onRefresh: () => void;
}

export function AiStatusBar({ status, loading, error, onRefresh }: AiStatusBarProps) {
  return (
    <section
      aria-label="AI Model Status"
      className="rounded-sm border border-[#D7B56D]/30 bg-[#102D20] p-5 space-y-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#D7B56D]/20 pb-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.2em] text-[#D7B56D]">
            GET /api/v1/ai/status
          </p>
          <h2 className="font-editorial text-2xl font-bold text-[#F8F4EA]">
            Model Registry Status
          </h2>
        </div>
        <button
          type="button"
          onClick={onRefresh}
          disabled={loading}
          className="rounded-sm border border-[#D7B56D]/50 bg-[#14271F] px-3.5 py-1.5 text-xs font-semibold uppercase tracking-wider text-[#D7B56D] hover:border-[#08734B] hover:text-[#F8F4EA] disabled:opacity-50 transition-colors cursor-pointer"
        >
          {loading ? "Checking..." : "Refresh Status"}
        </button>
      </div>

      {error && <ErrorNotice error={error} onRetry={onRefresh} />}

      {loading && !status ? (
        <p className="text-sm text-[#F8F4EA]/75">Querying model registry status...</p>
      ) : !status ? (
        <p className="text-sm text-[#F8F4EA]/70">No status payload received yet.</p>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          <div className="rounded-sm border border-[#D7B56D]/20 bg-[#14271F] p-4 space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wider text-[#D7B56D]">
                Fraud Model
              </span>
              <span
                className={`rounded-sm px-2.5 py-0.5 text-[11px] font-bold uppercase ${
                  status.fraud_loaded
                    ? "bg-[#08734B] text-[#F8F4EA]"
                    : "bg-[#C1273A]/30 text-[#F8F4EA] border border-[#C1273A]/60"
                }`}
              >
                {status.fraud_loaded ? "Loaded" : "Not Loaded"}
              </span>
            </div>
            <p className="text-xs text-[#F8F4EA]/85">
              Version:{" "}
              <span className="font-mono text-[#D7B56D]">
                {status.fraud_model_version ?? "Unavailable"}
              </span>
            </p>
          </div>

          <div className="rounded-sm border border-[#D7B56D]/20 bg-[#14271F] p-4 space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wider text-[#D7B56D]">
                Demand Model
              </span>
              <span
                className={`rounded-sm px-2.5 py-0.5 text-[11px] font-bold uppercase ${
                  status.demand_loaded
                    ? "bg-[#08734B] text-[#F8F4EA]"
                    : "bg-[#C1273A]/30 text-[#F8F4EA] border border-[#C1273A]/60"
                }`}
              >
                {status.demand_loaded ? "Loaded" : "Not Loaded"}
              </span>
            </div>
            <p className="text-xs text-[#F8F4EA]/85">
              Version:{" "}
              <span className="font-mono text-[#D7B56D]">
                {status.demand_model_version ?? "Unavailable"}
              </span>
            </p>
          </div>
        </div>
      )}
    </section>
  );
}
