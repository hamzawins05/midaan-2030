import { Link } from "react-router-dom";
import type { MatchSummary } from "../types/api";

interface MatchCardProps {
  match: MatchSummary;
}

function formatKickoff(iso: string): string {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return parsed.toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

export function MatchCard({ match }: MatchCardProps) {
  const showDemoLabel = Boolean(match.is_demo_data || match.demo_notice || match.data_origin);

  return (
    <article className="flex flex-col justify-between rounded-sm border border-[#D7B56D]/25 bg-[#102D20] p-5 text-[#F8F4EA] transition-colors hover:border-[#D7B56D]/60">
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#D7B56D]/15 pb-3">
          <span className="text-xs font-semibold uppercase tracking-[0.18em] text-[#D7B56D]">
            {match.stage || "Match"}
          </span>
          {showDemoLabel && (
            <span className="rounded-sm border border-[#D7B56D]/40 bg-[#14271F] px-2 py-0.5 text-[10px] font-medium uppercase tracking-wider text-[#D7B56D]">
              {match.is_demo_data ? "Demo Data" : match.data_origin}
            </span>
          )}
        </div>

        <div>
          <p className="text-[11px] uppercase tracking-widest text-[#F8F4EA]/60">
            Fixture {match.match_code}
          </p>
          <h3 className="mt-1 font-editorial text-2xl font-bold leading-snug text-[#F8F4EA]">
            {match.home_team.name}{" "}
            <span className="mx-1 text-base font-normal text-[#D7B56D]">vs</span>{" "}
            {match.away_team.name}
          </h3>
        </div>

        <dl className="grid grid-cols-1 gap-2 rounded-sm bg-[#14271F]/80 p-3 text-xs sm:grid-cols-2">
          <div>
            <dt className="text-[#F8F4EA]/60">Host City</dt>
            <dd className="font-semibold text-[#F8F4EA]">{match.stadium.city}</dd>
          </div>
          <div>
            <dt className="text-[#F8F4EA]/60">Stadium</dt>
            <dd className="font-semibold text-[#F8F4EA]">{match.stadium.name}</dd>
          </div>
          <div className="sm:col-span-2">
            <dt className="text-[#F8F4EA]/60">Kickoff</dt>
            <dd className="font-medium text-[#F8F4EA]/90">{formatKickoff(match.kickoff_at)}</dd>
          </div>
        </dl>
      </div>

      <div className="mt-5 flex items-center justify-between gap-3 pt-2">
        <span className="text-[11px] text-[#F8F4EA]/60">
          {match.home_team.code} • {match.away_team.code}
        </span>
        <Link
          to={`/matches/${match.id}`}
          className="rounded-sm bg-[#08734B] px-4 py-2 text-xs font-semibold uppercase tracking-wider text-[#F8F4EA] hover:bg-[#065c3c] transition-colors"
        >
          View details
        </Link>
      </div>
    </article>
  );
}
