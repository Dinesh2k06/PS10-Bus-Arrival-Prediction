"use client";

import React from "react";

interface Ps10LogoProps {
  compact?: boolean;
  showTagline?: boolean;
  inverted?: boolean;
  className?: string;
}

export function Ps10LogoMark({ className = "h-9 w-9" }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 36 36"
      fill="none"
      aria-hidden="true"
      className={className}
    >
      <rect width="36" height="36" rx="10" fill="#163D91" />
      <path
        d="M10 13C10 10.7909 11.7909 9 14 9H22C24.2091 9 26 10.7909 26 13V22C26 23.1046 25.1046 24 24 24H12C10.8954 24 10 23.1046 10 22V13Z"
        fill="#FFFFFF"
      />
      <rect x="12" y="11.5" width="12" height="5.5" rx="1.5" fill="#2563EB" />
      <circle cx="13.5" cy="20.5" r="1.5" fill="#163D91" />
      <circle cx="22.5" cy="20.5" r="1.5" fill="#163D91" />
      <path
        d="M12 24V26.5M24 24V26.5"
        stroke="#FFFFFF"
        strokeWidth="2"
        strokeLinecap="round"
      />
      <path
        d="M27.5 8.5C29.2 10.2 29.2 12.8 27.5 14.5"
        stroke="#60A5FA"
        strokeWidth="2"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function Ps10Logo({
  compact = false,
  showTagline = false,
  inverted = false,
  className = "",
}: Ps10LogoProps) {
  return (
    <div className={`inline-flex items-center gap-2.5 ${className}`}>
      <Ps10LogoMark className={compact ? "h-8 w-8 shrink-0" : "h-9 w-9 shrink-0"} />
      {!compact && (
        <div className="min-w-0 leading-tight">
          <span
            className={`block text-base font-bold tracking-tight ${
              inverted ? "text-white" : "text-[#0F172A] dark:text-[#F1F5F9]"
            }`}
          >
            PS10 Transit
          </span>
          {showTagline && (
            <span
              className={`block text-[11px] font-medium ${
                inverted
                  ? "text-blue-100"
                  : "text-[#64748B] dark:text-[#94A3B8]"
              }`}
            >
              Smarter Journeys. Safer Connections.
            </span>
          )}
        </div>
      )}
    </div>
  );
}
