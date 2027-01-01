import type { StyleSpecification } from "maplibre-gl";
import { useCallback, useEffect, useState } from "react";

import { MAP_STYLE_URL } from "@/lib/config";
import { toVietnameseStyle } from "@/lib/vietnamMap";

const TIMEOUT_MS = 10_000;
let cached: StyleSpecification | null = null;

async function fetchStyle(): Promise<StyleSpecification> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
  try {
    const response = await fetch(MAP_STYLE_URL, { signal: controller.signal });
    if (!response.ok) throw new Error(`Map style ${response.status}`);
    return toVietnameseStyle((await response.json()) as StyleSpecification);
  } finally {
    clearTimeout(timer);
  }
}

/** The base map with Vietnamese names. `style` is null when it could not be loaded; points still show then. */
export function useMapStyle() {
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<{ ready: boolean; style: StyleSpecification | null }>({ ready: cached !== null, style: cached });

  useEffect(() => {
    if (cached) {
      setState({ ready: true, style: cached });
      return;
    }
    let active = true;
    setState({ ready: false, style: null });
    fetchStyle()
      .then((style) => {
        cached = style;
        if (active) setState({ ready: true, style });
      })
      .catch(() => {
        if (active) setState({ ready: true, style: null });
      });
    return () => {
      active = false;
    };
  }, [attempt]);

  const retry = useCallback(() => setAttempt((value) => value + 1), []);
  return { ...state, attempt, retry };
}
