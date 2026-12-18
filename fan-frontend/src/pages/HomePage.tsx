import { useCallback, useEffect, useMemo, useState } from "react";
import { apiClient, ApiClientError } from "../api/client";
import { MatchCard } from "../components/MatchCard";
import { ErrorBanner, LoadingPanel } from "../components/StatusBanner";
import type { MatchSummary, StadiumSummary } from "../types/api";

export function HomePage() {
  const [matches, setMatches] = useState<MatchSummary[]>([]);
  const [stadiums, setStadiums] = useState<StadiumSummary[]>([]);
  const [selectedCity, setSelectedCity] = useState<string>("");
  const [loadingMatches, setLoadingMatches] = useState<boolean>(true);
  const [loadingStadiums, setLoadingStadiums] = useState<boolean>(true);
  const [matchesError, setMatchesError] = useState<ApiClientError | null>(null);
  const [stadiumsError, setStadiumsError] = useState<ApiClientError | null>(null);

  const loadStadiums = useCallback(async () => {
    setLoadingStadiums(true);
    setStadiumsError(null);
    try {
      const res = await apiClient.listStadiums({ limit: 50 });
      setStadiums(res.items ?? []);
    } catch (err) {
      setStadiumsError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("Failed to load host stadiums.", 0)
      );
    } finally {
      setLoadingStadiums(false);
    }
  }, []);

  const loadMatches = useCallback(async (cityFilter: string) => {
    setLoadingMatches(true);
    setMatchesError(null);
    try {
      const res = await apiClient.listMatches({
        city: cityFilter || undefined,
        limit: 24,
      });
      setMatches(res.items ?? []);
    } catch (err) {
      setMatchesError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("Failed to load matches.", 0)
      );
    } finally {
      setLoadingMatches(false);
    }
  }, []);

  useEffect(() => {
    void loadStadiums();
  }, [loadStadiums]);

  useEffect(() => {
    void loadMatches(selectedCity);
  }, [loadMatches, selectedCity]);

  const cities = useMemo(() => {
    const set = new Set<string>();
    for (const st of stadiums) {
      if (st.city) set.add(st.city);
    }
    for (const m of matches) {
      if (m.stadium?.city) set.add(m.stadium.city);
    }
    return Array.from(set).sort((a, b) => a.localeCompare(b));
  }, [stadiums, matches]);

  return (
    <div className="space-y-20 pb-16">
      {/* Cinematic Hero Section */}
      <section className="relative overflow-hidden border-b border-[#D7B56D]/20 bg-[#102D20]">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_top_right,rgba(193,39,58,0.22),transparent_55%),radial-gradient(circle_at_bottom_left,rgba(8,115,75,0.28),transparent_60%)]"
        />
        <div className="relative mx-auto grid max-w-7xl gap-10 px-4 py-16 sm:px-6 lg:grid-cols-12 lg:items-center lg:py-24 lg:px-8">
          <div className="space-y-6 lg:col-span-7">
            <p className="text-xs font-semibold uppercase tracking-[0.28em] text-[#D7B56D]">
              MIDAAN 2030 • Academic Fan Experience
            </p>
            <h1 className="font-editorial text-4xl font-bold leading-[1.05] tracking-tight text-[#F8F4EA] sm:text-6xl">
              ONE WORLD. ONE GAME. ONE DESTINATION: MOROCCO.
            </h1>
            <p className="font-editorial text-2xl italic text-[#D7B56D]">
              Your match. Your moment. Your place.
            </p>
            <p className="max-w-2xl text-base leading-relaxed text-[#F8F4EA]/85">
              Explore match fixtures, host venues, and category availability across Morocco through
              the MIDAAN 2030 fan platform connected directly to our FastAPI backend.
            </p>
            <div className="flex flex-wrap items-center gap-4 pt-2">
              <a
                href="#explore-matches"
                className="rounded-sm bg-[#C1273A] px-6 py-3 text-sm font-semibold uppercase tracking-wider text-[#F8F4EA] hover:bg-[#a61f30] transition-colors"
              >
                Explore Matches
              </a>
              <a
                href="#host-cities"
                className="rounded-sm border border-[#D7B56D]/60 bg-[#14271F] px-6 py-3 text-sm font-semibold uppercase tracking-wider text-[#D7B56D] hover:border-[#D7B56D] hover:bg-[#14271F]/80 transition-colors"
              >
                Discover Morocco
              </a>
            </div>
          </div>

          <div className="lg:col-span-5">
            <div className="rounded-sm border border-[#D7B56D]/35 bg-[#14271F] p-6 shadow-2xl">
              <div className="flex items-center justify-between border-b border-[#D7B56D]/20 pb-3">
                <span className="text-xs font-semibold uppercase tracking-widest text-[#D7B56D]">
                  Atlas &amp; Coast Matchday
                </span>
                <span className="rounded-sm bg-[#08734B]/30 px-2 py-0.5 text-[11px] font-medium text-[#F8F4EA]">
                  Live Backend Feed
                </span>
              </div>
              <div className="mt-5 space-y-4">
                <div className="rounded-sm border border-[#D7B56D]/15 bg-[#102D20] p-4">
                  <p className="text-xs uppercase tracking-wider text-[#D7B56D]">
                    Stadium &amp; Fixture Catalog
                  </p>
                  <p className="mt-1 font-editorial text-2xl font-bold text-[#F8F4EA]">
                    {loadingMatches ? "…" : matches.length} Match{matches.length === 1 ? "" : "es"}{" "}
                    Listed
                  </p>
                  <p className="mt-1 text-xs text-[#F8F4EA]/70">
                    {loadingStadiums
                      ? "Loading stadiums…"
                      : `${stadiums.length} Host Venue${stadiums.length === 1 ? "" : "s"} in Catalog`}
                  </p>
                </div>
                <p className="text-xs leading-relaxed text-[#F8F4EA]/70">
                  All fixture and inventory numbers below come directly from{" "}
                  <code className="text-[#D7B56D]">/api/v1/matches</code> and{" "}
                  <code className="text-[#D7B56D]">/api/v1/stadiums</code>.
                </p>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Match Discovery Section */}
      <section id="explore-matches" className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="flex flex-col justify-between gap-4 border-b border-[#D7B56D]/20 pb-6 md:flex-row md:items-end">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.22em] text-[#D7B56D]">
              Fixtures &amp; Venues
            </p>
            <h2 className="mt-1 font-editorial text-3xl font-bold text-[#F8F4EA] sm:text-4xl">
              Explore Matches
            </h2>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <label htmlFor="city-filter" className="text-xs font-semibold uppercase tracking-wider text-[#D7B56D]">
              Host City
            </label>
            <select
              id="city-filter"
              value={selectedCity}
              onChange={(e) => setSelectedCity(e.target.value)}
              className="rounded-sm border border-[#D7B56D]/40 bg-[#102D20] px-3 py-2 text-sm text-[#F8F4EA] focus:border-[#D7B56D] focus:outline-none"
            >
              <option value="">All Host Cities</option>
              {cities.map((city) => (
                <option key={city} value={city}>
                  {city}
                </option>
              ))}
            </select>
            {selectedCity && (
              <button
                type="button"
                onClick={() => setSelectedCity("")}
                className="rounded-sm border border-[#D7B56D]/30 px-3 py-2 text-xs text-[#F8F4EA]/80 hover:text-[#D7B56D] cursor-pointer"
              >
                Reset
              </button>
            )}
          </div>
        </div>

        <div className="mt-8">
          {loadingMatches ? (
            <LoadingPanel label="Fetching matches from /api/v1/matches..." />
          ) : matchesError ? (
            <ErrorBanner error={matchesError} onRetry={() => void loadMatches(selectedCity)} />
          ) : matches.length === 0 ? (
            <div className="rounded-sm border border-[#D7B56D]/25 bg-[#102D20] p-10 text-center">
              <h3 className="font-editorial text-2xl font-bold text-[#D7B56D]">
                No Matches Available
              </h3>
              <p className="mx-auto mt-2 max-w-lg text-sm text-[#F8F4EA]/75">
                {selectedCity
                  ? `No matches were returned for "${selectedCity}" from /api/v1/matches.`
                  : "No matches are currently returned by /api/v1/matches."}
              </p>
              {selectedCity && (
                <button
                  type="button"
                  onClick={() => setSelectedCity("")}
                  className="mt-5 rounded-sm bg-[#08734B] px-4 py-2 text-xs font-semibold uppercase tracking-wider text-[#F8F4EA] hover:bg-[#065c3c] cursor-pointer"
                >
                  Show All Matches
                </button>
              )}
            </div>
          ) : (
            <div className="grid gap-6 md:grid-cols-2 lg:grid-cols-3">
              {matches.map((match) => (
                <MatchCard key={match.id} match={match} />
              ))}
            </div>
          )}
        </div>
      </section>

      {/* Host Cities Section */}
      <section id="host-cities" className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="border-b border-[#D7B56D]/20 pb-6">
          <p className="text-xs font-semibold uppercase tracking-[0.22em] text-[#D7B56D]">
            Discover Morocco
          </p>
          <h2 className="mt-1 font-editorial text-3xl font-bold text-[#F8F4EA] sm:text-4xl">
            Host Stadiums in Catalog
          </h2>
        </div>

        <div className="mt-8">
          {loadingStadiums ? (
            <LoadingPanel label="Fetching stadiums from /api/v1/stadiums..." />
          ) : stadiumsError ? (
            <ErrorBanner error={stadiumsError} onRetry={() => void loadStadiums()} />
          ) : stadiums.length === 0 ? (
            <div className="rounded-sm border border-[#D7B56D]/25 bg-[#102D20] p-8 text-center text-sm text-[#F8F4EA]/75">
              No stadiums returned by /api/v1/stadiums.
            </div>
          ) : (
            <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
              {stadiums.map((st) => (
                <div
                  key={st.id}
                  className="rounded-sm border border-[#D7B56D]/25 bg-[#102D20] p-5 space-y-2"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold uppercase tracking-wider text-[#D7B56D]">
                      {st.city}
                    </span>
                    {st.is_demo_data && (
                      <span className="rounded-sm border border-[#D7B56D]/35 bg-[#14271F] px-2 py-0.5 text-[10px] uppercase text-[#D7B56D]">
                        Demo Data
                      </span>
                    )}
                  </div>
                  <h3 className="font-editorial text-xl font-bold text-[#F8F4EA]">{st.name}</h3>
                  <p className="text-xs text-[#F8F4EA]/80">
                    Reported net capacity:{" "}
                    <span className="font-semibold text-[#F8F4EA]">
                      {st.reported_net_capacity.toLocaleString()}
                    </span>
                  </p>
                  {st.capacity_disclaimer && (
                    <p className="text-[11px] text-[#F8F4EA]/60">{st.capacity_disclaimer}</p>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </section>

      {/* About Section */}
      <section id="about-midaan" className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="rounded-sm border border-[#D7B56D]/25 bg-[#102D20] p-8 space-y-3">
          <p className="text-xs font-semibold uppercase tracking-[0.22em] text-[#D7B56D]">
            About MIDAAN 2030
          </p>
          <h2 className="font-editorial text-2xl font-bold text-[#F8F4EA]">
            Academic Engineering Prototype
          </h2>
          <p className="max-w-3xl text-sm leading-relaxed text-[#F8F4EA]/80">
            MIDAAN 2030 is a student PFA software engineering prototype demonstrating match catalog
            discovery, category inventory visibility, and account authentication against a FastAPI
            backend. It is not an official FIFA website and does not represent official ticket
            sales or official tournament operations.
          </p>
        </div>
      </section>
    </div>
  );
}
