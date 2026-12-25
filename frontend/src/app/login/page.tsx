"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation } from "@tanstack/react-query";
import {
  BellRing,
  Clock,
  Eye,
  EyeOff,
  Lock,
  Mail,
  MapPin,
  ShieldCheck,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Ps10Logo } from "@/components/Ps10Logo";
import { ThemeToggle } from "@/components/ThemeToggle";
import { Button, Card, ErrorBanner, SkeletonBlock } from "@/components/ui";
import {
  ApiError,
  apiFetch,
  hasSessionCookieHint,
  type AuthStatus,
  type UserProfile,
} from "@/lib/api-client";

const loginSchema = z.object({
  email: z.string().email("Please enter a valid email address."),
  password: z.string().min(1, "Password is required."),
});

type LoginFormValues = z.infer<typeof loginSchema>;

export default function LoginPage() {
  const router = useRouter();
  const [checkingSession, setCheckingSession] = useState(true);
  const [showPassword, setShowPassword] = useState(false);
  const [serverError, setServerError] = useState<string | null>(null);

  useEffect(() => {
    if (!hasSessionCookieHint()) {
      setCheckingSession(false);
      return;
    }
    let active = true;
    apiFetch<UserProfile>("/api/v1/auth/me")
      .then((user) => {
        if (!active) return;
        router.replace(user.role === "ADMIN" ? "/admin" : "/parent");
      })
      .catch(() => {
        if (active) setCheckingSession(false);
      });
    return () => {
      active = false;
    };
  }, [router]);

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<LoginFormValues>({
    resolver: zodResolver(loginSchema),
  });

  const loginMutation = useMutation({
    mutationFn: (values: LoginFormValues) =>
      apiFetch<AuthStatus>("/api/v1/auth/login", {
        method: "POST",
        body: JSON.stringify(values),
      }),
    onSuccess: (data) => {
      setServerError(null);
      router.replace(data.user.role === "ADMIN" ? "/admin" : "/parent");
    },
    onError: (err) => {
      if (err instanceof ApiError) {
        setServerError(err.message);
      } else {
        setServerError("Unable to connect to authentication service.");
      }
    },
  });

  if (checkingSession) {
    return (
      <main
        id="main-content"
        className="flex min-h-screen items-center justify-center bg-[#F8FAFC] px-4 dark:bg-[#0B1220]"
      >
        <div className="w-full max-w-md space-y-4">
          <SkeletonBlock className="h-12 w-48" />
          <SkeletonBlock className="h-80 w-full" />
        </div>
      </main>
    );
  }

  return (
    <main
      id="main-content"
      className="min-h-screen bg-[#F8FAFC] text-[#0F172A] dark:bg-[#0B1220] dark:text-[#F1F5F9]"
    >
      <div className="mx-auto flex min-h-screen max-w-6xl flex-col justify-center px-4 py-8 sm:px-6 lg:grid lg:grid-cols-12 lg:items-center lg:gap-10">
        {/* Desktop Branded Visual Panel */}
        <section
          aria-label="Platform overview"
          className="hidden lg:col-span-6 lg:flex lg:flex-col lg:justify-between lg:rounded-3xl lg:bg-[#163D91] lg:p-10 lg:text-white lg:shadow-lg"
        >
          <div className="space-y-6">
            <div className="inline-flex items-center gap-4">
              <div className="overflow-hidden rounded-2xl bg-[#081121] p-1.5 shadow-sm">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src="/branding/routenexa-logo.png"
                  alt="RouteNexa"
                  className="h-14 w-14 object-contain"
                />
              </div>
              <Ps10Logo inverted showTagline />
            </div>
            <div className="space-y-3 pt-2">
              <p className="text-xs font-semibold tracking-wider text-blue-200 uppercase">
                Coimbatore Synthetic Academy · Prototype Environment
              </p>
              <h1 className="text-2xl font-bold leading-snug text-white">
                Parent Bus Arrival &amp; Delay Prediction Portal
              </h1>
              <p className="text-sm leading-relaxed text-blue-100">
                Real-time simulated bus tracking, stop-specific LightGBM ETA
                predictions, and reliable historical fallback when GPS signal
                is interrupted.
              </p>
            </div>

            <ul className="space-y-3 pt-2 text-sm text-blue-50">
              <li className="flex items-start gap-3">
                <MapPin
                  className="mt-0.5 h-4 w-4 shrink-0 text-[#60A5FA]"
                  aria-hidden="true"
                />
                <span>
                  Linear Smart Journey View &amp; Leaflet map grounded solely in
                  verified GPS observations.
                </span>
              </li>
              <li className="flex items-start gap-3">
                <Clock
                  className="mt-0.5 h-4 w-4 shrink-0 text-[#60A5FA]"
                  aria-hidden="true"
                />
                <span>
                  Synchronized IST arrival countdowns with automatic delay
                  detection (&gt; 5 minutes).
                </span>
              </li>
              <li className="flex items-start gap-3">
                <BellRing
                  className="mt-0.5 h-4 w-4 shrink-0 text-[#60A5FA]"
                  aria-hidden="true"
                />
                <span>
                  Student-specific journey notifications across morning pickup
                  and evening drop-off.
                </span>
              </li>
            </ul>
          </div>

          <p className="mt-10 border-t border-blue-800/70 pt-4 text-xs text-blue-200">
            Synthetic demonstration environment. No real student or school data
            is stored.
          </p>
        </section>

        {/* Authentication Panel */}
        <section className="mx-auto w-full max-w-md lg:col-span-6">
          <div className="mb-5 flex items-center justify-between">
            <div className="lg:hidden">
              <Ps10Logo showTagline />
            </div>
            <div className="hidden lg:block">
              <p className="text-xs font-semibold tracking-wide text-[#2563EB] uppercase dark:text-[#60A5FA]">
                Secure Portal Sign-In
              </p>
            </div>
            <ThemeToggle compact />
          </div>

          <Card className="p-6 sm:p-8">
            <div className="mb-5">
              <h2 className="text-xl font-bold text-[#0F172A] dark:text-[#F1F5F9]">
                Sign in to RouteNexa
              </h2>
              <p className="mt-1 text-sm text-[#64748B] dark:text-[#94A3B8]">
                Use your school-issued parent or administrator account.
              </p>
            </div>

            {serverError && (
              <div className="mb-5">
                <ErrorBanner message={serverError} />
              </div>
            )}

            <form
              onSubmit={handleSubmit((values) => loginMutation.mutate(values))}
              className="space-y-4"
              noValidate
            >
              <div>
                <label
                  htmlFor="email"
                  className="block text-sm font-medium text-[#0F172A] dark:text-[#F1F5F9]"
                >
                  Email Address
                </label>
                <div className="relative mt-1.5">
                  <Mail
                    className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#64748B] dark:text-[#94A3B8]"
                    aria-hidden="true"
                  />
                  <input
                    id="email"
                    type="email"
                    autoComplete="email"
                    placeholder="parent@school.example"
                    aria-invalid={Boolean(errors.email)}
                    className="block w-full rounded-xl border border-slate-300 bg-white py-2.5 pl-10 pr-3 text-sm text-[#0F172A] placeholder:text-slate-400 focus:border-[#2563EB] focus:outline-none focus:ring-2 focus:ring-[#2563EB]/20 dark:border-[#29384D] dark:bg-[#18263B] dark:text-[#F1F5F9] dark:placeholder:text-slate-500"
                    {...register("email")}
                  />
                </div>
                {errors.email && (
                  <p
                    role="alert"
                    className="mt-1 text-xs font-medium text-[#DC2626]"
                  >
                    {errors.email.message}
                  </p>
                )}
              </div>

              <div>
                <label
                  htmlFor="password"
                  className="block text-sm font-medium text-[#0F172A] dark:text-[#F1F5F9]"
                >
                  Password
                </label>
                <div className="relative mt-1.5">
                  <Lock
                    className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#64748B] dark:text-[#94A3B8]"
                    aria-hidden="true"
                  />
                  <input
                    id="password"
                    type={showPassword ? "text" : "password"}
                    autoComplete="current-password"
                    aria-invalid={Boolean(errors.password)}
                    className="block w-full rounded-xl border border-slate-300 bg-white py-2.5 pl-10 pr-10 text-sm text-[#0F172A] focus:border-[#2563EB] focus:outline-none focus:ring-2 focus:ring-[#2563EB]/20 dark:border-[#29384D] dark:bg-[#18263B] dark:text-[#F1F5F9]"
                    {...register("password")}
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-lg p-1.5 text-[#64748B] hover:bg-slate-100 hover:text-[#0F172A] dark:text-[#94A3B8] dark:hover:bg-[#21334E] dark:hover:text-[#F1F5F9]"
                  >
                    {showPassword ? (
                      <EyeOff className="h-4 w-4" aria-hidden="true" />
                    ) : (
                      <Eye className="h-4 w-4" aria-hidden="true" />
                    )}
                  </button>
                </div>
                {errors.password && (
                  <p
                    role="alert"
                    className="mt-1 text-xs font-medium text-[#DC2626]"
                  >
                    {errors.password.message}
                  </p>
                )}
              </div>

              <Button
                type="submit"
                disabled={loginMutation.isPending}
                className="w-full"
              >
                {loginMutation.isPending ? "Signing in..." : "Sign In"}
              </Button>
            </form>

            <div className="mt-6 flex items-center justify-between border-t border-slate-100 pt-4 text-xs text-[#64748B] dark:border-[#29384D] dark:text-[#94A3B8]">
              <span className="inline-flex items-center gap-1.5">
                <ShieldCheck
                  className="h-4 w-4 text-[#16A34A]"
                  aria-hidden="true"
                />
                Protected HTTP-only session
              </span>
              <Link
                href="/"
                className="font-medium text-[#2563EB] hover:underline dark:text-[#60A5FA]"
              >
                System Status
              </Link>
            </div>
          </Card>
        </section>
      </div>
    </main>
  );
}
