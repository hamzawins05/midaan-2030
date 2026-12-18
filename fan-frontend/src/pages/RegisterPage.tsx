import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { ApiClientError } from "../api/client";
import { ErrorBanner } from "../components/StatusBanner";
import { useAuth } from "../context/AuthContext";

export function RegisterPage() {
  const { register } = useAuth();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [nationalityCode, setNationalityCode] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<ApiClientError | null>(null);
  const [createdEmail, setCreatedEmail] = useState<string | null>(null);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    setCreatedEmail(null);
    try {
      const profile = await register({
        email: email.trim(),
        password,
        full_name: fullName.trim() || undefined,
        nationality_code: nationalityCode.trim().toUpperCase() || undefined,
      });
      setCreatedEmail(profile.email);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err
          : new ApiClientError("Registration failed. Please check your details.", 0)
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
            Create Fan Profile
          </p>
          <h1 className="font-editorial text-3xl font-bold text-[#F8F4EA]">Register</h1>
        </div>

        <ErrorBanner error={error} />

        {createdEmail && (
          <div className="rounded-sm border border-[#08734B] bg-[#14271F] p-4 text-sm text-[#F8F4EA] space-y-2">
            <p>
              Account created for <strong className="text-[#D7B56D]">{createdEmail}</strong>.
            </p>
            <Link
              to="/login"
              className="inline-block rounded-sm bg-[#08734B] px-3.5 py-1.5 text-xs font-semibold uppercase tracking-wider text-[#F8F4EA]"
            >
              Proceed to Login
            </Link>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label htmlFor="reg-email" className="block text-xs font-semibold uppercase tracking-wider text-[#F8F4EA]/80">
              Email
            </label>
            <input
              id="reg-email"
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="mt-1.5 w-full rounded-sm border border-[#D7B56D]/35 bg-[#14271F] px-3.5 py-2.5 text-sm text-[#F8F4EA] focus:border-[#D7B56D] focus:outline-none"
            />
          </div>

          <div>
            <label htmlFor="reg-password" className="block text-xs font-semibold uppercase tracking-wider text-[#F8F4EA]/80">
              Password
            </label>
            <input
              id="reg-password"
              type="password"
              required
              minLength={8}
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="mt-1.5 w-full rounded-sm border border-[#D7B56D]/35 bg-[#14271F] px-3.5 py-2.5 text-sm text-[#F8F4EA] focus:border-[#D7B56D] focus:outline-none"
            />
          </div>

          <div>
            <label htmlFor="reg-name" className="block text-xs font-semibold uppercase tracking-wider text-[#F8F4EA]/80">
              Full Name (Optional)
            </label>
            <input
              id="reg-name"
              type="text"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="mt-1.5 w-full rounded-sm border border-[#D7B56D]/35 bg-[#14271F] px-3.5 py-2.5 text-sm text-[#F8F4EA] focus:border-[#D7B56D] focus:outline-none"
            />
          </div>

          <div>
            <label htmlFor="reg-nat" className="block text-xs font-semibold uppercase tracking-wider text-[#F8F4EA]/80">
              Nationality Code (Optional, e.g. MA)
            </label>
            <input
              id="reg-nat"
              type="text"
              maxLength={8}
              value={nationalityCode}
              onChange={(e) => setNationalityCode(e.target.value)}
              className="mt-1.5 w-full rounded-sm border border-[#D7B56D]/35 bg-[#14271F] px-3.5 py-2.5 text-sm uppercase text-[#F8F4EA] focus:border-[#D7B56D] focus:outline-none"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-sm bg-[#C1273A] px-4 py-2.5 text-sm font-semibold uppercase tracking-wider text-[#F8F4EA] hover:bg-[#a61f30] disabled:opacity-50 transition-colors cursor-pointer"
          >
            {submitting ? "Creating Account..." : "Register"}
          </button>
        </form>

        <p className="text-xs text-[#F8F4EA]/70">
          Already have an account?{" "}
          <Link to="/login" className="font-semibold text-[#D7B56D] hover:underline">
            Login here
          </Link>
        </p>
      </div>
    </div>
  );
}
