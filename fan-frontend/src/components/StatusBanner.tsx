import { ApiClientError } from "../api/client";

interface StatusBannerProps {
  error: ApiClientError | Error | string | null;
  onRetry?: () => void;
}

export function ErrorBanner({ error, onRetry }: StatusBannerProps) {
  if (!error) return null;

  const message =
    typeof error === "string"
      ? error
      : error instanceof ApiClientError
        ? error.message
        : error.message || "An unexpected error occurred.";

  const badge =
    error instanceof ApiClientError && !error.isNetworkError && error.status > 0
      ? `HTTP ${error.status}`
      : error instanceof ApiClientError && error.isNetworkError
        ? "Network Error"
        : "Notice";

  return (
    <div
      role="alert"
      className="rounded-sm border border-[#C1273A]/60 bg-[#171717] p-4 text-sm text-[#F8F4EA]"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1">
          <span className="inline-block rounded-sm bg-[#C1273A] px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-[#F8F4EA]">
            {badge}
          </span>
          <p className="text-sm text-[#F8F4EA]">{message}</p>
        </div>
        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="rounded-sm border border-[#D7B56D]/50 bg-[#14271F] px-3 py-1.5 text-xs font-semibold text-[#D7B56D] hover:bg-[#08734B]/30 transition-colors cursor-pointer"
          >
            Retry
          </button>
        )}
      </div>
    </div>
  );
}

export function LoadingPanel({ label = "Loading live data from MIDAAN 2030 API..." }: { label?: string }) {
  return (
    <div
      aria-live="polite"
      className="rounded-sm border border-[#D7B56D]/25 bg-[#102D20]/80 p-6 text-sm text-[#F8F4EA]/85"
    >
      <div className="flex items-center gap-3">
        <span className="h-2.5 w-2.5 animate-pulse rounded-full bg-[#D7B56D]" />
        <span>{label}</span>
      </div>
    </div>
  );
}
