import { AlertTriangle } from "lucide-react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";

/**
 * Shown inside the shell when a page fails. The usual cause is an open tab from
 * before a deployment asking for a file that no longer exists, which a reload fixes.
 */
export default function RouteError() {
  const { t } = useTranslation();
  return (
    <div className="flex h-full flex-col items-center justify-center gap-4 px-6 text-center">
      <AlertTriangle className="h-7 w-7 text-signal-warn" />
      <p className="max-w-md text-sm text-foreground">{t("common.pageError")}</p>
      <Button onClick={() => window.location.reload()}>{t("common.reload")}</Button>
    </div>
  );
}
