import { Link } from "react-router-dom";

import { LanguageSwitcher } from "@/components/shell/LanguageSwitcher";
import { Wordmark } from "@/components/shell/Logo";
import { ScenarioSelector } from "@/components/shell/ScenarioSelector";
import { SystemStatus } from "@/components/shell/SystemStatus";
import { ThemeToggle } from "@/components/shell/ThemeToggle";
import { Separator } from "@/components/ui/separator";

/**
 * Global top bar: product identity, the active-scenario selector, and the live
 * system-status indicator. Fixed height, sits above the sidebar + workspace.
 */
export function Topbar() {
  return (
    <header className="flex h-14 shrink-0 items-center gap-2 border-b border-border bg-surface px-3 md:gap-4 md:px-4">
      <Link to="/" className="flex shrink-0 items-center rounded-md md:w-56">
        <Wordmark className="[&>span]:hidden md:[&>span]:inline" />
      </Link>

      <Separator orientation="vertical" className="hidden h-8 md:block" />

      <ScenarioSelector />

      <div className="ml-auto flex shrink-0 items-center gap-1 md:gap-2">
        <div className="hidden items-center gap-2 md:flex">
          <SystemStatus />
          <Separator orientation="vertical" className="h-6" />
        </div>
        <LanguageSwitcher />
        <ThemeToggle />
      </div>
    </header>
  );
}
