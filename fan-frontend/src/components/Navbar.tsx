import { Link, NavLink } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

const navItemClass = ({ isActive }: { isActive: boolean }) =>
  `text-sm font-medium transition-colors whitespace-nowrap ${
    isActive
      ? "text-[#D7B56D] underline underline-offset-8 decoration-[#C1273A]"
      : "text-[#F8F4EA]/85 hover:text-[#D7B56D]"
  }`;

export function Navbar() {
  const { user, isAuthenticated, logout } = useAuth();

  return (
    <header className="sticky top-0 z-30 border-b border-[#D7B56D]/25 bg-[#102D20]/95 backdrop-blur-md">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-4 sm:px-6 lg:px-8">
        <div className="flex items-center gap-3">
          <Link to="/" className="group flex items-center gap-3 focus:outline-none">
            <span className="flex h-9 w-9 items-center justify-center rounded-sm border border-[#D7B56D]/60 bg-[#14271F] font-editorial text-lg font-bold text-[#D7B56D]">
              M
            </span>
            <span className="flex flex-col">
              <span className="font-editorial text-xl font-bold tracking-wider text-[#F8F4EA] group-hover:text-[#D7B56D] transition-colors">
                MIDAAN 2030
              </span>
              <span className="text-[10px] font-semibold uppercase tracking-[0.22em] text-[#D7B56D]/85">
                Morocco Fan Platform
              </span>
            </span>
          </Link>
          <span className="hidden rounded-sm border border-[#D7B56D]/30 bg-[#14271F] px-2 py-0.5 text-[10px] uppercase tracking-wider text-[#D7B56D] sm:inline-block">
            Academic Demo
          </span>
        </div>

        <nav aria-label="Primary Navigation" className="flex flex-wrap items-center gap-5">
          <NavLink to="/" end className={navItemClass}>
            Home
          </NavLink>
          <a
            href="/#explore-matches"
            className="text-sm font-medium text-[#F8F4EA]/85 hover:text-[#D7B56D] transition-colors whitespace-nowrap"
          >
            Explore Matches
          </a>
          <a
            href="/#host-cities"
            className="text-sm font-medium text-[#F8F4EA]/85 hover:text-[#D7B56D] transition-colors whitespace-nowrap"
          >
            Host Cities
          </a>
          <a
            href="/#about-midaan"
            className="text-sm font-medium text-[#F8F4EA]/85 hover:text-[#D7B56D] transition-colors whitespace-nowrap"
          >
            About
          </a>

          {isAuthenticated && user ? (
            <div className="flex items-center gap-3 border-l border-[#D7B56D]/25 pl-4">
              <span className="text-xs text-[#D7B56D]">{user.email}</span>
              <button
                type="button"
                onClick={logout}
                className="rounded-sm border border-[#D7B56D]/40 bg-[#14271F] px-3 py-1.5 text-xs font-semibold text-[#F8F4EA] hover:border-[#C1273A] hover:text-[#D7B56D] transition-colors cursor-pointer"
              >
                Logout
              </button>
            </div>
          ) : (
            <div className="flex items-center gap-3 border-l border-[#D7B56D]/25 pl-4">
              <NavLink to="/login" className={navItemClass}>
                Login
              </NavLink>
              <Link
                to="/register"
                className="rounded-sm bg-[#C1273A] px-3.5 py-1.5 text-xs font-semibold uppercase tracking-wider text-[#F8F4EA] hover:bg-[#a61f30] transition-colors"
              >
                Register
              </Link>
            </div>
          )}
        </nav>
      </div>
    </header>
  );
}
