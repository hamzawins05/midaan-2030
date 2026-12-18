import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { apiClient, ApiClientError } from "../api/client";
import { ErrorBanner, LoadingPanel } from "../components/StatusBanner";
import type { MatchInventoryResponse, MatchSummary } from "../types/api";

function formatPrice(val: string | number, currency: string): string {
  const num = typeof val === "number" ? val : Number(val);
  if (Number.isNaN(num)) return `${val} ${currency}`;
  return `${num.toFixed(2)} ${currency}`;
}

export function MatchDetailsPage() {
  const { matchId } = useParams<{ matchId: string }>();
  const numericId = Number(matchId);
  const validId = Number.isInteger(numericId) && numericId > 0;

  const [match, setMatch] = useState<MatchSummary | null>(null);
  const [inventory, setInventory] = useState<MatchInventoryResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<ApiClientError | null>(null);

  const loadDetails = useCallback(async () => {
    if (!validId) {
      setError(new ApiClientError("Invalid match identifier.", 400));
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const [matchData, inventoryData] = await Promise.all([
        apiClient.getMatch(numericId),
        apiClient.getMatchInventory(numericId),
      ]);
      setMatch(matchData);
      setInventory(inventoryData);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("Failed to load match details and inventory.", 0)
      );
    } finally {
      setLoading(false);
    }
  }, [numericId, validId]);

  useEffect(() => {
    void loadDetails();
  }, [loadDetails]);

  return (
    <div className="mx-auto max-w-7xl space-y-8 px-4 py-12 sm:px-6 lg:px-8">
      <div>
        <Link
          to="/"
          className="inline-flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[#D7B56D] hover:underline"
        >
          ← Back to Matches
        </Link>
      </div>

      {loading ? (
        <LoadingPanel label="Loading match details and category availability..." />
      ) : error ? (
        <ErrorBanner error={error} onRetry={() => void loadDetails()} />
      ) : !match ? (
        <div className="rounded-sm border border-[#D7B56D]/25 bg-[#102D20] p-8 text-sm text-[#F8F4EA]/80">
          Match record not found.
        </div>
      ) : (
        <>
          <section className="rounded-sm border border-[#D7B56D]/30 bg-[#102D20] p-6 sm:p-8 space-y-6">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#D7B56D]/20 pb-4">
              <div className="space-y-1">
                <p className="text-xs font-semibold uppercase tracking-[0.2em] text-[#D7B56D]">
                  {match.stage} • {match.match_code}
                </p>
                <h1 className="font-editorial text-3xl font-bold text-[#F8F4EA] sm:text-5xl">
                  {match.home_team.name} vs {match.away_team.name}
                </h1>
              </div>

              {(match.is_demo_data || match.data_origin) && (
                <span className="rounded-sm border border-[#D7B56D]/45 bg-[#14271F] px-3 py-1 text-xs font-semibold uppercase tracking-wider text-[#D7B56D]">
                  {match.is_demo_data ? "Demo Data" : match.data_origin}
                </span>
              )}
            </div>

            <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4 text-sm">
              <div className="rounded-sm bg-[#14271F] p-4 border border-[#D7B56D]/15">
                <dt className="text-xs text-[#F8F4EA]/65">Host City</dt>
                <dd className="mt-1 font-semibold text-[#F8F4EA]">{match.stadium.city}</dd>
              </div>
              <div className="rounded-sm bg-[#14271F] p-4 border border-[#D7B56D]/15">
                <dt className="text-xs text-[#F8F4EA]/65">Stadium</dt>
                <dd className="mt-1 font-semibold text-[#F8F4EA]">{match.stadium.name}</dd>
              </div>
              <div className="rounded-sm bg-[#14271F] p-4 border border-[#D7B56D]/15">
                <dt className="text-xs text-[#F8F4EA]/65">Reported Net Capacity</dt>
                <dd className="mt-1 font-semibold text-[#F8F4EA]">
                  {match.stadium.reported_net_capacity.toLocaleString()}
                </dd>
              </div>
              <div className="rounded-sm bg-[#14271F] p-4 border border-[#D7B56D]/15">
                <dt className="text-xs text-[#F8F4EA]/65">Kickoff</dt>
                <dd className="mt-1 font-semibold text-[#F8F4EA]">
                  {new Date(match.kickoff_at).toLocaleString()}
                </dd>
              </div>
            </dl>

            {match.demo_notice && (
              <p className="rounded-sm border border-[#D7B56D]/25 bg-[#14271F]/80 p-3 text-xs text-[#F8F4EA]/75">
                {match.demo_notice}
              </p>
            )}
          </section>

          <section className="rounded-sm border border-[#D7B56D]/30 bg-[#102D20] p-6 sm:p-8 space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="text-xs font-semibold uppercase tracking-[0.2em] text-[#D7B56D]">
                  Ticket Categories &amp; Availability
                </p>
                <h2 className="mt-1 font-editorial text-2xl font-bold text-[#F8F4EA]">
                  Category Availability
                </h2>
              </div>
              {inventory?.is_demo_data && (
                <span className="rounded-sm border border-[#D7B56D]/40 bg-[#14271F] px-2.5 py-1 text-[11px] uppercase tracking-wider text-[#D7B56D]">
                  Illustrative Demo Inventory
                </span>
              )}
            </div>

            {!inventory || inventory.categories.length === 0 ? (
              <div className="rounded-sm border border-[#D7B56D]/20 bg-[#14271F] p-6 text-sm text-[#F8F4EA]/75">
                No category inventory items returned for this match.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-sm">
                  <thead>
                    <tr className="border-b border-[#D7B56D]/25 text-xs uppercase tracking-wider text-[#D7B56D]">
                      <th className="py-3 pr-4">Category</th>
                      <th className="py-3 pr-4">Demo Price</th>
                      <th className="py-3 pr-4">Available</th>
                      <th className="py-3 pr-4">Total Allocatable</th>
                      <th className="py-3">Data Origin</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#D7B56D]/15">
                    {inventory.categories.map((cat) => (
                      <tr key={cat.category_id} className="text-[#F8F4EA]">
                        <td className="py-3.5 pr-4 font-semibold">{cat.category_code}</td>
                        <td className="py-3.5 pr-4 font-mono text-[#D7B56D]">
                          {formatPrice(cat.demo_price_usd, cat.currency || "USD")}
                        </td>
                        <td className="py-3.5 pr-4 font-mono">
                          {cat.available_count.toLocaleString()}
                        </td>
                        <td className="py-3.5 pr-4 font-mono text-[#F8F4EA]/75">
                          {cat.total_allocatable.toLocaleString()}
                        </td>
                        <td className="py-3.5 text-xs text-[#F8F4EA]/70">{cat.data_origin}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {inventory?.data_distinction_note && (
              <p className="rounded-sm border border-[#D7B56D]/20 bg-[#14271F]/80 p-3 text-xs text-[#F8F4EA]/75">
                {inventory.data_distinction_note}
              </p>
            )}
          </section>
        </>
      )}
    </div>
  );
}
