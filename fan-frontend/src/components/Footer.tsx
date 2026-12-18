import { Link } from "react-router-dom";

export function Footer() {
  return (
    <footer className="border-t border-[#D7B56D]/25 bg-[#102D20] text-[#F8F4EA]/80">
      <div className="mx-auto grid max-w-7xl gap-8 px-4 py-10 sm:px-6 lg:grid-cols-3 lg:px-8">
        <div className="space-y-2">
          <div className="font-editorial text-2xl font-bold tracking-wide text-[#D7B56D]">
            MIDAAN 2030
          </div>
          <p className="text-xs uppercase tracking-[0.2em] text-[#F8F4EA]/70">
            Your match. Your moment. Your place.
          </p>
          <p className="text-xs leading-relaxed text-[#F8F4EA]/65">
            Independent academic engineering prototype (PFA) for Morocco football match discovery.
            Not an official FIFA platform and not affiliated with FIFA.
          </p>
        </div>

        <div className="space-y-2 text-sm">
          <div className="text-xs font-semibold uppercase tracking-widest text-[#D7B56D]">
            Navigation
          </div>
          <ul className="space-y-1.5 text-xs">
            <li><Link to="/" className="hover:text-[#D7B56D]">Home</Link></li>
            <li><a href="/#explore-matches" className="hover:text-[#D7B56D]">Explore Matches</a></li>
            <li><a href="/#host-cities" className="hover:text-[#D7B56D]">Host Cities</a></li>
            <li><Link to="/login" className="hover:text-[#D7B56D]">Login</Link></li>
            <li><Link to="/register" className="hover:text-[#D7B56D]">Register</Link></li>
          </ul>
        </div>

        <div className="space-y-2 text-xs">
          <div className="font-semibold uppercase tracking-widest text-[#D7B56D]">
            Data &amp; Demo Disclosure
          </div>
          <p className="leading-relaxed text-[#F8F4EA]/65">
            Fixtures, stadiums, categories, and availability figures shown are served from the local
            MIDAAN 2030 backend database for academic demonstration and may represent illustrative
            demo records.
          </p>
        </div>
      </div>
    </footer>
  );
}
