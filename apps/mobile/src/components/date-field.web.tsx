import { createElement } from "react";
import { StyleSheet, Text, View } from "react-native";

import { MIN_TOUCH, colors, radius, space } from "@/lib/theme";

import type { DateFieldProps } from "./date-field";

/** Browser build: the native date picker module has no web implementation. */
export function DateField({ label, value, onChange, error }: DateFieldProps) {
  return (
    <View style={styles.field}>
      <Text style={styles.label}>{label}</Text>
      {createElement("input", {
        type: "date",
        "aria-label": label,
        value,
        onChange: (event: { target: { value: string } }) => event.target.value && onChange(event.target.value),
        style: {
          minHeight: MIN_TOUCH,
          boxSizing: "border-box",
          border: `1px solid ${error ? colors.danger : colors.border}`,
          borderRadius: radius.md,
          padding: `0 ${space.md}px`,
          fontSize: 16,
          color: colors.text,
          background: colors.surface,
        },
      })}
      {error ? <Text style={styles.error}>{error}</Text> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  field: { gap: space.xs, flex: 1 },
  label: { fontSize: 13, fontWeight: "600", color: colors.text },
  error: { fontSize: 13, color: colors.danger },
});
