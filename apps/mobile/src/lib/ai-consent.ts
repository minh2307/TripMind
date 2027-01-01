import { useEffect, useSyncExternalStore } from "react";

import { loadAiConsent, saveAiConsent } from "@/lib/storage";

/**
 * Consent to send questions to the third-party AI provider (App Store guideline 5.1.2(i)).
 * One shared value, so withdrawing it on the account screen closes the assistant at once.
 */
type Consent = "loading" | "granted" | "missing";

let state: Consent = "loading";
let loadStarted = false;
const listeners = new Set<() => void>();

function set(next: Consent) {
  state = next;
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export async function setAiConsent(granted: boolean): Promise<void> {
  set(granted ? "granted" : "missing");
  await saveAiConsent(granted);
}

export function useAiConsent(): Consent {
  useEffect(() => {
    if (loadStarted) return;
    loadStarted = true;
    void loadAiConsent().then((granted) => {
      if (state === "loading") set(granted ? "granted" : "missing");
    });
  }, []);
  return useSyncExternalStore(subscribe, () => state, () => state);
}
