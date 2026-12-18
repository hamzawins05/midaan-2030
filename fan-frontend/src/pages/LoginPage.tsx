import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ApiClientError } from "../api/client";
import { ErrorBanner } from "../components/StatusBanner";
import { useAuth } from "../context/AuthContext";

export function LoginPage() {
  const { login, user, isAuthenticated, logout } = useAuth();
  const navigate = useNavigate();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<ApiClientError | null>(null);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      await login(email.trim(), password);
      navigate("/");
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("Login failed. Please verify your credentials.", 0)
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="mx-auto max-w-md px-4 py-14 sm:px-6">
      <div className="rounded-sm border border-[#D7B56D]/30 bg-[#102D20] p-6 sm:p-8 space-y-6">
        <div className="space-y-1">
          <p className="text-xs font-semibold uppercase tracking-[0.2em] text-[#D7B56D]">
            Fan Account Access
          </p>
          <h1 className="font-editorial text-3xl font-bold text-[#F8F4EA]">Sign In</h1>
        </div>

        {isAuthenticated && user && (
          <div className="rounded-sm border border-[#08734B] bg-[#14271F] p-4 text-xs text-[#F8F4EA] space-y-2">
            <p>
              Signed in as <strong className="text-[#D7B56D]">{user.email}</strong> (role:{" "}
              {user.role}).
            </p>
            <button
              type="button"
              onClick={logout}
              className="rounded-sm border border-[#D7B56D]/40 px-3 py-1 text-xs hover:border-[#C1273A] cursor-pointer"
            >
              Sign Out
            </button>
          </div>
        )}

        <ErrorBanner error={error} />

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label htmlFor="login-email" className="block text-xs font-semibold uppercase tracking-wider text-[#F8F4EA]/80">
              Email
            </label>
            <input
              id="login-email"
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="mt-1.5 w-full rounded-sm border border-[#D7B56D]/35 bg-[#14271F] px-3.5 py-2.5 text-sm text-[#F8F4EA] focus:border-[#D7B56D] focus:outline-none"
            />
          </div>

          <div>
            <label htmlFor="login-password" className="block text-xs font-semibold uppercase tracking-wider text-[#F8F4EA]/80">
              Password
            </label>
            <input
              id="login-password"
              type="password"
              required
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="mt-1.5 w-full rounded-sm border border-[#D7B56D]/35 bg-[#14271F] px-3.5 py-2.5 text-sm text-[#F8F4EA] focus:border-[#D7B56D] focus:outline-none"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-sm bg-[#C1273A] px-4 py-2.5 text-sm font-semibold uppercase tracking-wider text-[#F8F4EA] hover:bg-[#a61f30] disabled:opacity-50 transition-colors cursor-pointer"
          >
            {submitting ? "Signing In..." : "Login"}
          </button>
        </form>

        <p className="text-xs text-[#F8F4EA]/70">
          Need a fan account?{" "}
          <Link to="/register" className="font-semibold text-[#D7B56D] hover:underline">
            Register here
          </Link>
        </p>
      </div>
    </div>
  );
}
