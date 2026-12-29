import i18n from "@/lib/i18n";

const STORAGE_KEY = "praxis-edit-key";

export function storedEditKey(): string | null {
  try {
    return sessionStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}

/** Ask for the edit key a protected server wants, and remember it for this tab. */
export function askForEditKey(): string | null {
  const key = window.prompt(i18n.t("common.editKeyPrompt"))?.trim();
  if (!key) return null;
  try {
    sessionStorage.setItem(STORAGE_KEY, key);
  } catch {
    // Private browsing can refuse storage; the key still works for this request.
  }
  return key;
}
