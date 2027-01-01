import DateTimePicker, { DateTimePickerAndroid } from "@react-native-community/datetimepicker";
import { Platform, Pressable, StyleSheet, Text, View } from "react-native";

import { formatDate } from "@/lib/format";
import { MIN_TOUCH, colors, radius, space } from "@/lib/theme";

export interface DateFieldProps {
  label: string;
  /** YYYY-MM-DD */
  value: string;
  onChange: (value: string) => void;
  error?: string;
}

function toDate(value: string): Date {
  const [y, m, d] = value.split("-").map(Number);
  return Number.isFinite(y) && m && d ? new Date(y, m - 1, d) : new Date();
}

function toIso(date: Date): string {
  return [date.getFullYear(), date.getMonth() + 1, date.getDate()].map((part) => String(part).padStart(2, "0")).join("-");
}

export function DateField({ label, value, onChange, error }: DateFieldProps) {
  return (
    <View style={styles.field}>
      <Text style={styles.label}>{label}</Text>
      {Platform.OS === "ios" ? (
        <View style={styles.iosRow}>
          <DateTimePicker
            accessibilityLabel={label}
            mode="date"
            display="compact"
            locale="vi-VN"
            value={toDate(value)}
            onChange={(_event, date) => date && onChange(toIso(date))}
          />
        </View>
      ) : (
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={`${label}: ${formatDate(value)}`}
          style={[styles.input, error ? styles.inputError : null]}
          onPress={() =>
            DateTimePickerAndroid.open({
              mode: "date",
              value: toDate(value),
              onChange: (event, date) => event.type === "set" && date && onChange(toIso(date)),
            })
          }
        >
          <Text style={styles.value}>{formatDate(value)}</Text>
        </Pressable>
      )}
      {error ? (
        <Text accessibilityRole="alert" style={styles.error}>
          {error}
        </Text>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  field: { gap: space.xs, flex: 1 },
  label: { fontSize: 13, fontWeight: "600", color: colors.text },
  iosRow: { minHeight: MIN_TOUCH, justifyContent: "center", alignItems: "flex-start" },
  input: {
    minHeight: MIN_TOUCH,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius.md,
    paddingHorizontal: space.md,
    justifyContent: "center",
    backgroundColor: colors.surface,
  },
  inputError: { borderColor: colors.danger },
  value: { fontSize: 16, color: colors.text },
  error: { fontSize: 13, color: colors.danger },
});
