import { useState, type FormEvent } from "react";
import { aiClient, AiApiError } from "../api/client";
import type { DemandForecastRequest, DemandForecastResponse } from "../types/api";
import { ErrorNotice } from "./ErrorNotice";

const ALLOWED_CITIES = ["Casablanca", "Rabat", "Marrakech", "Tangier", "Agadir", "Fez"] as const;
const ALLOWED_STAGES = ["Group", "Round of 16", "Quarter-Final", "Semi-Final"] as const;
const ALLOWED_CATEGORIES = ["Standard", "Premium", "VIP"] as const;

const INITIAL_DEMAND_FORM: DemandForecastRequest = {
  host_city: "Casablanca",
  reported_net_capacity: 68000,
  match_stage: "Quarter-Final",
  ticket_category: "Premium",
  price_usd_demo: 85,
  days_before_match: 14,
  is_weekend: 1,
  popularity_proxy: 0.78,
};

export function DemandForecastPanel() {
  const [form, setForm] = useState<DemandForecastRequest>(INITIAL_DEMAND_FORM);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [apiError, setApiError] = useState<AiApiError | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [forecast, setForecast] = useState<DemandForecastResponse | null>(null);

  const updateNumber = (field: keyof DemandForecastRequest, raw: string) => {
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

    if (!form.host_city.trim() || !form.match_stage.trim() || !form.ticket_category.trim()) {
      setValidationError("Host city, match stage, and ticket category are required.");
      return;
    }
    if (form.reported_net_capacity <= 0) {
      setValidationError("Reported net capacity must be greater than zero.");
      return;
    }
    if (form.price_usd_demo < 0 || form.days_before_match < 0) {
      setValidationError("Demo price and days before match cannot be negative.");
      return;
    }
    if (form.popularity_proxy < 0 || form.popularity_proxy > 1) {
      setValidationError("Popularity proxy must be between 0.0 and 1.0.");
      return;
    }

    setSubmitting(true);
    try {
      const payload: DemandForecastRequest = {
        ...form,
        host_city: form.host_city.trim(),
        match_stage: form.match_stage.trim(),
        ticket_category: form.ticket_category.trim(),
        is_weekend: form.is_weekend ? 1 : 0,
      };
      const res = await aiClient.forecastDemand(payload);
      setForecast(res);
    } catch (err) {
      setApiError(
        err instanceof AiApiError
          ? err
          : new AiApiError("Failed to run demand forecast against backend.", 0)
      );
    } finally {
      setSubmitting(false);
    }
  };

  const maxBar = forecast
    ? Math.max(
        1,
        Number(forecast.predicted_potential_demand),
        Number(forecast.reported_stadium_capacity),
        Number(forecast.estimated_unmet_demand ?? 0)
      )
    : 1;

  return (
    <section
      aria-labelledby="demand-heading"
      className="rounded-sm border border-[#D7B56D]/30 bg-[#102D20] p-6 space-y-6"
    >
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#D7B56D]/20 pb-4">
        <div className="space-y-1">
          <p className="text-xs font-semibold uppercase tracking-[0.2em] text-[#D7B56D]">
            Feature 2 • POST /api/v1/ai/demand/forecast
          </p>
          <h2 id="demand-heading" className="font-editorial text-3xl font-bold text-[#F8F4EA]">
            Potential Demand vs. Capacity
          </h2>
        </div>
        <span className="rounded-sm border border-[#D7B56D]/40 bg-[#14271F] px-2.5 py-1 text-[11px] uppercase tracking-wider text-[#D7B56D]">
          Synthetic-Demo Forecast
        </span>
      </div>

      <div className="rounded-sm border border-[#D7B56D]/25 bg-[#14271F] p-4 text-xs leading-relaxed text-[#F8F4EA]/90 space-y-1">
        <p className="font-semibold uppercase tracking-wider text-[#D7B56D]">
          Potential Demand ≠ Actual Ticket Sales or Remaining Inventory
        </p>
        <p>
          Predicted potential demand models unconstrained synthetic-demo interest and is distinct
          from confirmed ticket sales or remaining category inventory holds in the reservation
          database.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <label className="block text-xs">
            <span className="font-semibold text-[#F8F4EA]/85">Host City</span>
            <select
              value={form.host_city}
              onChange={(e) => setForm((prev) => ({ ...prev, host_city: e.target.value }))}
              className="mt-1 w-full rounded-sm border border-[#D7B56D]/35 bg-[#14271F] px-3 py-2 text-sm text-[#F8F4EA]"
            >
              {ALLOWED_CITIES.map((city) => (
                <option key={city} value={city}>
                  {city}
                </option>
              ))}
            </select>
          </label>

          <label className="block text-xs">
            <span className="font-semibold text-[#F8F4EA]/85">Reported Net Capacity</span>
            <input
              type="number"
              min={1}
              max={1000000}
              step={1}
              required
              value={form.reported_net_capacity}
              onChange={(e) => updateNumber("reported_net_capacity", e.target.value)}
              className="mt-1 w-full rounded-sm border border-[#D7B56D]/35 bg-[#14271F] px-3 py-2 text-sm text-[#F8F4EA]"
            />
          </label>

          <label className="block text-xs">
            <span className="font-semibold text-[#F8F4EA]/85">Match Stage</span>
            <select
              value={form.match_stage}
              onChange={(e) => setForm((prev) => ({ ...prev, match_stage: e.target.value }))}
              className="mt-1 w-full rounded-sm border border-[#D7B56D]/35 bg-[#14271F] px-3 py-2 text-sm text-[#F8F4EA]"
            >
              {ALLOWED_STAGES.map((stage) => (
                <option key={stage} value={stage}>
                  {stage}
                </option>
              ))}
            </select>
          </label>

          <label className="block text-xs">
            <span className="font-semibold text-[#F8F4EA]/85">Ticket Category</span>
            <select
              value={form.ticket_category}
              onChange={(e) => setForm((prev) => ({ ...prev, ticket_category: e.target.value }))}
              className="mt-1 w-full rounded-sm border border-[#D7B56D]/35 bg-[#14271F] px-3 py-2 text-sm text-[#F8F4EA]"
            >
              {ALLOWED_CATEGORIES.map((cat) => (
                <option key={cat} value={cat}>
                  {cat}
                </option>
              ))}
            </select>
          </label>

          <label className="block text-xs">
            <span className="font-semibold text-[#F8F4EA]/85">Demo Price (USD)</span>
            <input
              type="number"
              min={0}
              max={1000000}
              step="any"
              required
              value={form.price_usd_demo}
              onChange={(e) => updateNumber("price_usd_demo", e.target.value)}
              className="mt-1 w-full rounded-sm border border-[#D7B56D]/35 bg-[#14271F] px-3 py-2 text-sm text-[#F8F4EA]"
            />
          </label>

          <label className="block text-xs">
            <span className="font-semibold text-[#F8F4EA]/85">Days Before Match</span>
            <input
              type="number"
              min={0}
              max={3650}
              step={1}
              required
              value={form.days_before_match}
              onChange={(e) => updateNumber("days_before_match", e.target.value)}
              className="mt-1 w-full rounded-sm border border-[#D7B56D]/35 bg-[#14271F] px-3 py-2 text-sm text-[#F8F4EA]"
            />
          </label>

          <label className="block text-xs">
            <span className="font-semibold text-[#F8F4EA]/85">Weekend Flag</span>
            <select
              value={String(form.is_weekend)}
              onChange={(e) => updateNumber("is_weekend", e.target.value)}
              className="mt-1 w-full rounded-sm border border-[#D7B56D]/35 bg-[#14271F] px-3 py-2 text-sm text-[#F8F4EA]"
            >
              <option value="1">1 — Weekend</option>
              <option value="0">0 — Weekday</option>
            </select>
          </label>

          <label className="block text-xs">
            <span className="font-semibold text-[#F8F4EA]/85">Popularity Proxy (0.0–1.0)</span>
            <input
              type="number"
              min={0}
              max={1}
              step="0.01"
              required
              value={form.popularity_proxy}
              onChange={(e) => updateNumber("popularity_proxy", e.target.value)}
              className="mt-1 w-full rounded-sm border border-[#D7B56D]/35 bg-[#14271F] px-3 py-2 text-sm text-[#F8F4EA]"
            />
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
            {submitting ? "Forecasting..." : "Run Demand Forecast"}
          </button>
          <button
            type="button"
            onClick={() => {
              setForm(INITIAL_DEMAND_FORM);
              setValidationError(null);
              setApiError(null);
            }}
            className="rounded-sm border border-[#D7B56D]/35 bg-[#14271F] px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-[#D7B56D] hover:border-[#D7B56D] cursor-pointer"
          >
            Reset Inputs
          </button>
        </div>
      </form>

      {!forecast ? (
        <div className="rounded-sm border border-[#D7B56D]/20 bg-[#14271F]/70 p-5 text-xs text-[#F8F4EA]/70">
          No forecast run yet. Submit the form above to query{" "}
          <code className="text-[#D7B56D]">POST /api/v1/ai/demand/forecast</code>.
        </div>
      ) : (
        <div className="rounded-sm border border-[#D7B56D]/30 bg-[#14271F] p-5 space-y-5">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-sm border border-[#D7B56D]/25 bg-[#102D20] p-4">
              <p className="text-[11px] uppercase tracking-wider text-[#D7B56D]">
                Predicted Potential Demand
              </p>
              <p className="mt-1 font-mono text-2xl font-bold text-[#F8F4EA]">
                {Math.round(Number(forecast.predicted_potential_demand)).toLocaleString()}
              </p>
            </div>
            <div className="rounded-sm border border-[#D7B56D]/25 bg-[#102D20] p-4">
              <p className="text-[11px] uppercase tracking-wider text-[#F8F4EA]/70">
                Reported Net Capacity
              </p>
              <p className="mt-1 font-mono text-2xl font-bold text-[#F8F4EA]">
                {Math.round(Number(forecast.reported_stadium_capacity)).toLocaleString()}
              </p>
            </div>
            <div className="rounded-sm border border-[#D7B56D]/25 bg-[#102D20] p-4">
              <p className="text-[11px] uppercase tracking-wider text-[#D7B56D]">
                Capacity Pressure Ratio
              </p>
              <p className="mt-1 font-mono text-2xl font-bold text-[#D7B56D]">
                {forecast.capacity_pressure_ratio !== null
                  ? `${(Number(forecast.capacity_pressure_ratio) * 100).toFixed(1)}%`
                  : "N/A"}
              </p>
            </div>
            <div className="rounded-sm border border-[#D7B56D]/25 bg-[#102D20] p-4">
              <p className="text-[11px] uppercase tracking-wider text-[#F8F4EA]/70">
                Estimated Unmet Demand
              </p>
              <p className="mt-1 font-mono text-2xl font-bold text-[#F8F4EA]">
                {forecast.estimated_unmet_demand !== null
                  ? Math.round(Number(forecast.estimated_unmet_demand)).toLocaleString()
                  : "N/A"}
              </p>
            </div>
          </div>

          <div className="rounded-sm border border-[#D7B56D]/20 bg-[#102D20] p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-semibold uppercase tracking-wider text-[#D7B56D]">
                Capacity Comparison Visualization
              </span>
              <span className="font-mono text-xs text-[#F8F4EA]/70">
                {forecast.model_version} • {forecast.data_origin}
              </span>
            </div>

            <div className="space-y-2.5 text-xs">
              <div>
                <div className="flex justify-between mb-1">
                  <span>Predicted Potential Demand</span>
                  <span className="font-mono text-[#D7B56D]">
                    {Math.round(Number(forecast.predicted_potential_demand)).toLocaleString()}
                  </span>
                </div>
                <div className="h-3 w-full rounded-sm bg-[#14271F] overflow-hidden">
                  <div
                    className="h-full bg-[#D7B56D]"
                    style={{
                      width: `${Math.min(100, (Number(forecast.predicted_potential_demand) / maxBar) * 100)}%`,
                    }}
                  />
                </div>
              </div>

              <div>
                <div className="flex justify-between mb-1">
                  <span>Reported Net Capacity</span>
                  <span className="font-mono text-[#F8F4EA]">
                    {Math.round(Number(forecast.reported_stadium_capacity)).toLocaleString()}
                  </span>
                </div>
                <div className="h-3 w-full rounded-sm bg-[#14271F] overflow-hidden">
                  <div
                    className="h-full bg-[#08734B]"
                    style={{
                      width: `${Math.min(100, (Number(forecast.reported_stadium_capacity) / maxBar) * 100)}%`,
                    }}
                  />
                </div>
              </div>

              {forecast.estimated_unmet_demand !== null && (
                <div>
                  <div className="flex justify-between mb-1">
                    <span>Estimated Unmet Demand</span>
                    <span className="font-mono text-[#C1273A]">
                      {Math.round(Number(forecast.estimated_unmet_demand)).toLocaleString()}
                    </span>
                  </div>
                  <div className="h-3 w-full rounded-sm bg-[#14271F] overflow-hidden">
                    <div
                      className="h-full bg-[#C1273A]"
                      style={{
                        width: `${Math.min(100, (Math.max(0, Number(forecast.estimated_unmet_demand)) / maxBar) * 100)}%`,
                      }}
                    />
                  </div>
                </div>
              )}
            </div>
          </div>

          <p className="rounded-sm border border-[#D7B56D]/20 bg-[#102D20]/80 p-3 text-xs text-[#F8F4EA]/75">
            {forecast.synthetic_data_disclaimer} {forecast.demand_type_note}
          </p>
        </div>
      )}
    </section>
  );
}
