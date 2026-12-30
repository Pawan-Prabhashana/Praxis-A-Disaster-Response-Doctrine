import { MapPinOff } from "lucide-react";
import { Component, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

function MapUnavailable() {
  const { t } = useTranslation();
  return (
    <div className="flex h-full flex-col items-center justify-center gap-2 bg-surface px-6 text-center">
      <MapPinOff className="h-6 w-6 text-muted-foreground" />
      <p className="max-w-xs text-sm text-muted-foreground">{t("common.mapUnavailable")}</p>
    </div>
  );
}

/**
 * Keeps the rest of the page working when a map cannot start. MapLibre throws
 * on creation without WebGL, as in remote desktops and some locked-down browsers.
 */
export class MapBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  override state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  override render() {
    return this.state.failed ? <MapUnavailable /> : this.props.children;
  }
}
