"use client";

import React from "react";

interface RouteNexaSplashProps {
  fadingOut?: boolean;
}

export function RouteNexaSplash({ fadingOut = false }: RouteNexaSplashProps) {
  return (
    <div
      role="status"
      aria-label="Loading RouteNexa"
      className={`fixed inset-0 z-50 flex flex-col items-center justify-center bg-[#081121] px-6 transition-opacity duration-300 ${
        fadingOut ? "opacity-0" : "opacity-100"
      }`}
    >
      <div className="routenexa-splash-logo flex flex-col items-center">
        <div className="relative overflow-hidden rounded-3xl shadow-[0_0_55px_rgba(37,99,235,0.22)]">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src="/branding/routenexa-logo.png"
            alt="RouteNexa – Smarter Journeys. Safer Connections."
            className="h-auto w-56 max-w-[75vw] object-contain sm:w-72"
          />
        </div>

        <div
          className="mt-7 h-1 w-36 overflow-hidden rounded-full bg-slate-800/90"
          aria-hidden="true"
        >
          <div className="routenexa-splash-bar h-full w-1/2 rounded-full bg-gradient-to-r from-[#2563EB] to-[#60A5FA]" />
        </div>
        <span className="sr-only">Loading RouteNexa...</span>
      </div>
    </div>
  );
}
