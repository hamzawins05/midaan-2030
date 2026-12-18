import { AiApiError } from "../api/client";

export function ErrorNotice({
  error,
  onRetry,
}: {
  error: AiApiError | Error | string | null;
  onRetry?: () => void;
}) {
  if (!error) return null;

  const message =
    typeof error === "string"
      ? error
      : error instanceof AiApiError
        ? error.message
        : error.message || "Unexpected error.";

  const badge =
    error instanceof AiApiError && !error.isNetworkError && error.status > 0
      ? `HTTP ${error.status}`
      : error instanceof AiApiError && error.isNetworkError
        ? "Connection Error"
        : "Validation / Error";

  return (
    <div
      role="alert"
      className="rounded-sm border border-[#C1273A]/70 bg-[#171717] p-4 text-sm text-[#F8F4EA]"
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
            className="rounded-sm border border-[#D7B56D]/50 bg-[#14271F] px-3 py-1.5 text-xs font-semibold text-[#D7B56D] hover:bg-[#08734B]/30 cursor-pointer"
          >
            Retry
          </button>
        )}
      </div>
    </div>
  );
}
