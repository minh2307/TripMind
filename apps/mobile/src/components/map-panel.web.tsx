import { createElement, useEffect, useMemo, useRef } from "react";
import { StyleSheet, View } from "react-native";

import { MAP_TILE_URL } from "@/lib/config";
import { buildMapHtml } from "@/lib/map-html";
import { colors, radius } from "@/lib/theme";

import type { MapPanelProps } from "./map-panel";

/** Browser build of the map: the same generated page, in an iframe instead of a WebView. */
export function MapPanel({ points, connect = false, height = 240, onSelect }: MapPanelProps) {
  const html = useMemo(() => buildMapHtml(points, MAP_TILE_URL, connect), [points, connect]);
  const frame = useRef<HTMLIFrameElement | null>(null);

  useEffect(() => {
    function receive(event: MessageEvent) {
      if (event.source !== frame.current?.contentWindow || typeof event.data !== "string") return;
      try {
        const message = JSON.parse(event.data) as { type?: string; id?: string };
        if (message.type === "select" && typeof message.id === "string") onSelect?.(message.id);
      } catch {
        // Not a message from the map page.
      }
    }
    window.addEventListener("message", receive);
    return () => window.removeEventListener("message", receive);
  }, [onSelect]);

  return (
    <View style={[styles.frame, { height }]}>
      {createElement("iframe", {
        ref: frame,
        srcDoc: html,
        title: `Bản đồ có ${points.length} điểm`,
        sandbox: "allow-scripts",
        style: { border: 0, width: "100%", height: "100%" },
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  frame: { borderRadius: radius.lg, overflow: "hidden", borderWidth: 1, borderColor: colors.border, backgroundColor: colors.background },
});
