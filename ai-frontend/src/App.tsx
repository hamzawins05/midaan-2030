import { useCallback, useEffect, useState } from "react";
import { aiClient, AiApiError } from "./api/client";
import { AiStatusBar } from "./components/AiStatusBar";
import { DemandForecastPanel } from "./components/DemandForecastPanel";
import { FraudDetectionPanel } from "./components/FraudDetectionPanel";
import type { AiStatusResponse } from "./types/api";

export function App() {
  const [status, setStatus] = useState<AiStatusResponse | null>(null);
  const [loadingStatus, setLoadingStatus] = useState<boolean>(true);
  const [statusError, setStatusError] = useState<AiApiError | null>(null);

  const fetchStatus = useCallback(async () => {
    setLoadingStatus(true);
    setStatusError(null);
    try {
      const data = await aiClient.getStatus();
      setStatus(data);
    } catch (err) {
      setStatusError(
        err instanceof AiApiError
          ? err
          : new AiApiError("Failed to load /api/v1/ai/status.", 0)
      );
    } finally {
      setLoadingStatus(false);
    }
  }, []);

  useEffect(() => {
    void fetchStatus();
  }, [fetchStatus]);

  return (
    <div className="min-h-screen bg-[#14271F] text-[#F8F4EA] flex flex-col">
      <header className="border-b border-[#D7B56D]/30 bg-[#102D20]">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-5 sm:px-6 lg:px-8">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.24em] text-[#D7B56D]">
              MIDAAN 2030 • PFA Demonstration
            </p>
            <h1 className="mt-1 font-editorial text-3xl font-bold text-[#F8F4EA] sm:text-4xl">
              AI Intelligence Center
            </h1>
          </div>
          <span className="rounded-sm border border-[#D7B56D]/45 bg-[#14271F] px-3 py-1 text-xs font-semibold uppercase tracking-wider text-[#D7B56D]">
            Synthetic-Demo Data Only
          </span>
        </div>
      </header>

      <main className="mx-auto w-full max-w-7xl flex-1 space-y-8 px-4 py-8 sm:px-6 lg:px-8">
        <AiStatusBar
          status={status}
          loading={loadingStatus}
          error={statusError}
          onRefresh={() => void fetchStatus()}
        />

        <div className="grid gap-8 xl:grid-cols-2">
          <FraudDetectionPanel />
          <DemandForecastPanel />
        </div>
      </main>

      <footer className="border-t border-[#D7B56D]/25 bg-[#102D20] px-4 py-5 text-xs text-[#F8F4EA]/70 sm:px-6 lg:px-8">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-2">
          <span>MIDAAN 2030 AI Intelligence Center — Academic Prototype</span>
          <span>Risk signals are for human review only; potential demand is not confirmed sales.</span>
        </div>
      </footer>
    </div>
  );
}

export default App;
