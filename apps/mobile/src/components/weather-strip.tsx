import { Ionicons } from "@expo/vector-icons";
import { ScrollView, StyleSheet, Text, View } from "react-native";

import { Notice, text, type IconName } from "@/components/ui";
import { colors, radius, space } from "@/lib/theme";
import type { DailyWeatherResponse } from "@/lib/types";

const ICONS: Record<string, IconName> = {
  sun: "sunny-outline",
  cloud_sun: "partly-sunny-outline",
  fog: "cloud-outline",
  rain: "rainy-outline",
  storm: "thunderstorm-outline",
  cloud: "cloudy-outline",
};

export function WeatherStrip({ weather }: { weather: DailyWeatherResponse | null }) {
  if (!weather) return null;
  if (weather.days.length === 0) return weather.message ? <Notice>{weather.message}</Notice> : null;
  return (
    <View style={styles.box}>
      <Text style={text.strong}>Dự báo thời tiết các ngày đi</Text>
      {weather.has_rain_warning ? <Text style={styles.warning}>Có ngày mưa. Cân nhắc đổi sang điểm trong nhà.</Text> : null}
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.days}>
        {weather.days.map((day) => {
          const [, month, date] = day.date.split("-");
          const range =
            day.temp_min_c === null || day.temp_max_c === null ? "" : `${Math.round(day.temp_min_c)}–${Math.round(day.temp_max_c)}°C`;
          const rain = day.precip_prob_pct === null ? "" : `Mưa ${day.precip_prob_pct}%`;
          return (
            <View
              key={day.date}
              accessible
              accessibilityLabel={`${date}/${month}: ${day.condition_label}. ${range}. ${rain}`}
              style={[styles.day, day.is_rain_warning && styles.dayWarning]}
            >
              <Text style={text.muted}>
                {date}/{month}
              </Text>
              <Ionicons name={ICONS[day.icon] ?? "cloudy-outline"} size={22} color={day.is_rain_warning ? colors.warning : colors.primary} />
              <Text style={styles.small}>{range}</Text>
              <Text style={styles.small}>{rain}</Text>
            </View>
          );
        })}
      </ScrollView>
      <Text style={text.muted}>Nguồn: {weather.source}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  box: { gap: space.sm, padding: space.lg, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surface },
  warning: { fontSize: 13, color: colors.warning },
  days: { gap: space.sm },
  day: { minWidth: 76, alignItems: "center", gap: 2, padding: space.sm, borderRadius: radius.md, backgroundColor: colors.background },
  dayWarning: { backgroundColor: colors.warningTint },
  small: { fontSize: 12, color: colors.text },
});
