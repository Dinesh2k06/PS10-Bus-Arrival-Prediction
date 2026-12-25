"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { RouteNexaSplash } from "@/components/RouteNexaSplash";
import { apiFetch, hasSessionCookieHint, type UserProfile } from "@/lib/api-client";

const SPLASH_SESSION_KEY = "routenexa_splash_seen";

export default function HomePage() {
  const router = useRouter();
  const [fadingOut, setFadingOut] = useState(false);

  useEffect(() => {
    let active = true;
    const alreadySeen =
      typeof window !== "undefined" &&
      window.sessionStorage.getItem(SPLASH_SESSION_KEY) === "1";

    const reducedMotion =
      typeof window !== "undefined" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    if (!alreadySeen && typeof window !== "undefined") {
      try {
        window.sessionStorage.setItem(SPLASH_SESSION_KEY, "1");
      } catch {
        // ignore storage restrictions
      }
    }

    const sessionPromise = hasSessionCookieHint()
      ? apiFetch<UserProfile>("/api/v1/auth/me")
          .then((user) => (user.role === "ADMIN" ? "/admin" : "/parent"))
          .catch(() => "/login")
      : Promise.resolve("/login");

    const minDelayMs = alreadySeen ? 0 : reducedMotion ? 250 : 1850;
    const timerPromise = new Promise<void>((resolve) => {
      window.setTimeout(resolve, minDelayMs);
    });

    void Promise.all([sessionPromise, timerPromise]).then(([target]) => {
      if (!active) return;
      if (alreadySeen || reducedMotion) {
        router.replace(target);
        return;
      }
      setFadingOut(true);
      window.setTimeout(() => {
        if (active) router.replace(target);
      }, 240);
    });

    return () => {
      active = false;
    };
  }, [router]);

  return (
    <main id="main-content" className="min-h-screen bg-[#081121]">
      <RouteNexaSplash fadingOut={fadingOut} />
    </main>
  );
}
