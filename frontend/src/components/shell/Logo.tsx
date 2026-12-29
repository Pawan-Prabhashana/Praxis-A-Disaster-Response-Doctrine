import { useId } from "react";

import {
  LOGO_MAP,
  LOGO_NAVY,
  LOGO_ORANGE,
  LOGO_TOP,
  LOGO_VIEWBOX,
} from "@/components/shell/logoPaths";
import { cn } from "@/lib/utils";

/** Two hands closing a ring around Sri Lanka. The navy half lightens in dark mode. */
export function LogoMark({ className }: { className?: string }) {
  const gradient = useId();
  return (
    <svg
      viewBox={LOGO_VIEWBOX}
      xmlns="http://www.w3.org/2000/svg"
      className={cn("h-8 w-8", className)}
      role="img"
      aria-label="Praxis"
    >
      <defs>
        <linearGradient id={gradient} gradientUnits="userSpaceOnUse" x1="195" x2="325">
          <stop stopColor="hsl(var(--brand-orange))" />
          <stop offset="1" stopColor="hsl(var(--brand-navy))" />
        </linearGradient>
      </defs>
      <path fill={`url(#${gradient})`} d={LOGO_TOP} />
      <path fill="hsl(var(--brand-orange))" d={LOGO_ORANGE} />
      <path fill="hsl(var(--brand-navy))" d={LOGO_NAVY} />
      <path fill="hsl(var(--brand-navy))" d={LOGO_MAP} />
    </svg>
  );
}

/** Mark and product name, for the top bar. */
export function Wordmark({ className }: { className?: string }) {
  return (
    <div className={cn("flex items-center gap-2.5", className)}>
      <LogoMark />
      <span className="text-base font-semibold tracking-tight text-foreground">Praxis</span>
    </div>
  );
}
