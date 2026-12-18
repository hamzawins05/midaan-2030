import { useState, type FormEvent } from "react";
import { aiClient, AiApiError } from "../api/client";
import type { FraudPredictRequest, FraudPredictResponse } from "../types/api";
import { ErrorNotice } from "./ErrorNotice";

const ALLOWED_TIERS = ["Standard", "Premium", "VIP"] as const;

const INITIAL_FRAUD_FORM: FraudPredictRequest = {
  tx_count_1h: 2,
  tx_count_24h: 4,
  failed_payments_24h: 0,
  avg_seconds_between_tx: 420,
  account_age_days: 45,
  ticket_qty: 2,
  shared_signal_accounts: 1,
  category_tier: "Premium",
  is_high_demand_match: 1,
};

export function FraudDetectionPanel() {
  const [form, setForm] = useState<FraudPredictRequest>(INITIAL_FRAUD_FORM);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [apiError, setApiError] = useState<AiApiError | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<FraudPredictResponse | null>(null);

  const updateNumber = (field: keyof FraudPredictRequest, raw: string) => {
    const parsed = Number(raw);
    setForm((prev) => ({
      ...prev,
      [field]: Number.isFinite(parsed) ? parsed : 0,
    }));
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setValidationError(null);
    setApiError(null);

    if (form.tx_count_24h < form.tx_count_1h) {
      setValidationError("Transactions (24h) must be greater than or equal to Transactions (1h).");
      return;
    }
    if (form.ticket_qty < 1 || form.shared_signal_accounts < 1) {
      setValidationError("Ticket quantity and shared signal accounts must be at least 1.");
      return;
    }

    setSubmitting(true);
    try {
      const payload: FraudPredictRequest = {
        ...form,
        is_high_demand_match: form.is_high_demand_match ? 1 : 0,
      };
      const res = await aiClient.predictFraud(payload);
      setResult(res);
    } catch (err) {
      setApiError(
        err instanceof AiApiError
          ? err
          : new AiApiError("Failed to run fraud prediction against backend.", 0)
      );
    } finally {
      setSubmitting(false);
    }
  };

  const probabilityPct = result ? (Number(result.suspicious_probability) * 100).toFixed(2) : null;

  return (
    <section
      aria-labelledby="fraud-heading"
      className="rounded-sm border border-[#D7B56D]/30 bg-[#102D20] p-6 space-y-6"
    >
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#D7B56D]/20 pb-4">
        <div className="space-y-1">
          <p className="text-xs font-semibold uppercase tracking-[0.2em] text-[#D7B56D]">
            Feature 1 • POST /api/v1/ai/fraud/predict
          </p>
          <h2 id="fraud-heading" className="font-editorial text-3xl font-bold text-[#F8F4EA]">
            Fraud Risk Signal &amp; Human Review
          </h2>
        </div>
        <span className="rounded-sm border border-[#D7B56D]/40 bg-[#14271F] px-2.5 py-1 text-[11px] uppercase tracking-wider text-[#D7B56D]">
          Synthetic-Demo Scoring
        </span>
      </div>

      <div className="rounded-sm border border-[#08734B]/50 bg-[#14271F] p-4 text-xs leading-relaxed text-[#F8F4EA]/90 space-y-1">
        <p className="font-semibold uppercase tracking-wider text-[#D7B56D]">
          Risk Signal Only — No Automatic Account Bans
        </p>
        <p>
          Model scores indicate statistical risk patterns for analyst review only; a prediction is a
          risk signal, not proof of confirmed fraud, and never automatically bans, blocks, or
          punishes a user account.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <label className="block text-xs">
            <span className="font-semibold text-[#F8F4EA]/85">Transactions (1h)</span>
            <input
              type="number"
              min={0}
              max={10000}
              step={1}
              required
              value={form.tx_count_1h}
              onChange={(e) => updateNumber("tx_count_1h", e.target.value)}
              className="mt-1 w-full rounded-sm border border-[#D7B56D]/35 bg-[#14271F] px-3 py-2 text-sm text-[#F8F4EA]"
            />
          </label>

          <label className="block text-xs">
            <span className="font-semibold text-[#F8F4EA]/85">Transactions (24h)</span>
            <input
              type="number"
              min={0}
              max={100000}
              step={1}
              required
              value={form.tx_count_24h}
              onChange={(e) => updateNumber("tx_count_24h", e.target.value)}
              className="mt-1 w-full rounded-sm border border-[#D7B56D]/35 bg-[#14271F] px-3 py-2 text-sm text-[#F8F4EA]"
            />
          </label>

          <label className="block text-xs">
            <span className="font-semibold text-[#F8F4EA]/85">Failed Payments (24h)</span>
            <input
              type="number"
              min={0}
              max={10000}
              step={1}
              required
              value={form.failed_payments_24h}
              onChange={(e) => updateNumber("failed_payments_24h", e.target.value)}
              className="mt-1 w-full rounded-sm border border-[#D7B56D]/35 bg-[#14271F] px-3 py-2 text-sm text-[#F8F4EA]"
            />
          </label>

          <label className="block text-xs">
            <span className="font-semibold text-[#F8F4EA]/85">Avg Seconds Between Tx</span>
            <input
              type="number"
              min={0}
              max={10000000}
              step="any"
              required
              value={form.avg_seconds_between_tx}
              onChange={(e) => updateNumber("avg_seconds_between_tx", e.target.value)}
              className="mt-1 w-full rounded-sm border border-[#D7B56D]/35 bg-[#14271F] px-3 py-2 text-sm text-[#F8F4EA]"
            />
          </label>

          <label className="block text-xs">
            <span className="font-semibold text-[#F8F4EA]/85">Account Age (Days)</span>
            <input
              type="number"
              min={0}
              max={50000}
              step="any"
              required
              value={form.account_age_days}
              onChange={(e) => updateNumber("account_age_days", e.target.value)}
              className="mt-1 w-full rounded-sm border border-[#D7B56D]/35 bg-[#14271F] px-3 py-2 text-sm text-[#F8F4EA]"
            />
          </label>

          <label className="block text-xs">
            <span className="font-semibold text-[#F8F4EA]/85">Ticket Quantity</span>
            <input
              type="number"
              min={1}
              max={500}
              step={1}
              required
              value={form.ticket_qty}
              onChange={(e) => updateNumber("ticket_qty", e.target.value)}
              className="mt-1 w-full rounded-sm border border-[#D7B56D]/35 bg-[#14271F] px-3 py-2 text-sm text-[#F8F4EA]"
            />
          </label>

          <label className="block text-xs">
            <span className="font-semibold text-[#F8F4EA]/85">Shared Signal Accounts</span>
            <input
              type="number"
              min={1}
              max={100000}
              step={1}
              required
              value={form.shared_signal_accounts}
              onChange={(e) => updateNumber("shared_signal_accounts", e.target.value)}
              className="mt-1 w-full rounded-sm border border-[#D7B56D]/35 bg-[#14271F] px-3 py-2 text-sm text-[#F8F4EA]"
            />
          </label>

          <label className="block text-xs">
            <span className="font-semibold text-[#F8F4EA]/85">Category Tier</span>
            <select
              value={form.category_tier}
              onChange={(e) => setForm((prev) => ({ ...prev, category_tier: e.target.value }))}
              className="mt-1 w-full rounded-sm border border-[#D7B56D]/35 bg-[#14271F] px-3 py-2 text-sm text-[#F8F4EA]"
            >
              {ALLOWED_TIERS.map((tier) => (
                <option key={tier} value={tier}>
                  {tier}
                </option>
              ))}
            </select>
          </label>

          <label className="block text-xs">
            <span className="font-semibold text-[#F8F4EA]/85">High Demand Match Flag</span>
            <select
              value={String(form.is_high_demand_match)}
              onChange={(e) => updateNumber("is_high_demand_match", e.target.value)}
              className="mt-1 w-full rounded-sm border border-[#D7B56D]/35 bg-[#14271F] px-3 py-2 text-sm text-[#F8F4EA]"
            >
              <option value="1">1 — High Demand Demo Fixture</option>
              <option value="0">0 — Standard Fixture</option>
            </select>
          </label>
        </div>

        {validationError && <ErrorNotice error={validationError} />}
        {apiError && <ErrorNotice error={apiError} />}

        <div className="flex flex-wrap items-center gap-3 pt-1">
          <button
            type="submit"
            disabled={submitting}
            className="rounded-sm bg-[#08734B] px-5 py-2.5 text-xs font-semibold uppercase tracking-wider text-[#F8F4EA] hover:bg-[#065c3c] disabled:opacity-50 transition-colors cursor-pointer"
          >
            {submitting ? "Scoring Payload..." : "Evaluate Fraud Risk"}
          </button>
          <button
            type="button"
            onClick={() => {
              setForm(INITIAL_FRAUD_FORM);
              setValidationError(null);
              setApiError(null);
            }}
            className="rounded-sm border border-[#D7B56D]/35 bg-[#14271F] px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-[#D7B56D] hover:border-[#D7B56D] cursor-pointer"
          >
            Reset Inputs
          </button>
        </div>
      </form>

      {!result ? (
        <div className="rounded-sm border border-[#D7B56D]/20 bg-[#14271F]/70 p-5 text-xs text-[#F8F4EA]/70">
          No fraud score submitted yet. Submit the form above to query{" "}
          <code className="text-[#D7B56D]">POST /api/v1/ai/fraud/predict</code>.
        </div>
      ) : (
        <div className="rounded-sm border border-[#D7B56D]/30 bg-[#14271F] p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <p className="text-xs uppercase tracking-wider text-[#F8F4EA]/65">
                Suspicious Risk Probability
              </p>
              <p className="mt-1 font-mono text-3xl font-bold text-[#D7B56D]">{probabilityPct}%</p>
            </div>
            <div className="text-right">
              <span className="inline-block rounded-sm bg-[#08734B] px-3 py-1 text-xs font-bold uppercase tracking-wider text-[#F8F4EA]">
                {result.risk_category}
              </span>
              <p className="mt-1 font-mono text-xs text-[#F8F4EA]/70">
                Model: {result.model_version}
              </p>
            </div>
          </div>

          <div className="rounded-sm border border-[#D7B56D]/20 bg-[#102D20] p-3.5 text-sm text-[#F8F4EA]">
            <span className="text-xs font-semibold uppercase tracking-wider text-[#D7B56D] block mb-1">
              Human Review Recommendation
            </span>
            {result.human_review_recommendation}
          </div>

          {result.risk_indicators && result.risk_indicators.length > 0 && (
            <div className="space-y-2">
              <p className="text-xs font-semibold uppercase tracking-wider text-[#D7B56D]">
                Returned Risk Indicators
              </p>
              <div className="space-y-2">
                {result.risk_indicators.map((ind) => {
                  const mag = Math.min(100, Math.abs(Number(ind.contribution)) * 100);
                  const positive = Number(ind.contribution) >= 0;
                  return (
                    <div key={ind.feature} className="space-y-1 text-xs">
                      <div className="flex justify-between">
                        <span className="font-mono text-[#F8F4EA]/85">{ind.feature}</span>
                        <span className="font-mono text-[#D7B56D]">
                          {Number(ind.contribution).toFixed(4)}
                        </span>
                      </div>
                      <div className="h-2 w-full rounded-sm bg-[#102D20] overflow-hidden">
                        <div
                          className={`h-full ${positive ? "bg-[#C1273A]" : "bg-[#D7B56D]"}`}
                          style={{ width: `${Math.max(4, mag)}%` }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
