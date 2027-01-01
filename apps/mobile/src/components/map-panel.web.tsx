import { createElement, useEffect, useMemo, useRef } from "react";
import { StyleSheet, View } from "react-native";

import { Loading } from "@/components/ui";
import { buildMapHtml } from "@/lib/map-html";
import { useMapStyle } from "@/lib/map-style";
import { colors, radius } from "@/lib/theme";

import type { MapPanelProps } from "./map-panel";

/** Browser build of the map: the same generated page, in an iframe instead of a WebView. */
export function MapPanel({ points, connect = false, height = 240, onSelect }: MapPanelProps) {
  const { ready, style, attempt, retry } = useMapStyle();
  const html = useMemo(() => (ready ? buildMapHtml(points, style, connect) : ""), [points, style, ready, connect]);
  const frame = useRef<HTMLIFrameElement | null>(null);

  useEffect(() => {
    function receive(event: MessageEvent) {
      if (event.source !== frame.current?.contentWindow || typeof event.data !== "string") return;
      try {
        const message = JSON.parse(event.data) as { type?: string; id?: string };
        if (message.type === "select" && typeof message.id === "string") onSelect?.(message.id);
        else if (message.type === "retry") retry();
      } catch {
        // Not a message from the map page.
      }
    }
    window.addEventListener("message", receive);
    return () => window.removeEventListener("message", receive);
  }, [onSelect, retry]);

  return (
    <View style={[styles.frame, { height }]}>
      {ready ? createElement("iframe", {
        key: attempt,
        ref: frame,
        srcDoc: html,
        title: `Bản đồ có ${points.length} điểm`,
        sandbox: "allow-scripts",
        style: { border: 0, width: "100%", height: "100%" },
      }) : <Loading label="Đang tải bản đồ..." />}
    </View>
  );
}

const styles = StyleSheet.create({
  frame: { borderRadius: radius.lg, overflow: "hidden", borderWidth: 1, borderColor: colors.border, backgroundColor: colors.background },
});
