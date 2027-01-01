import * as Linking from "expo-linking";
import { useState } from "react";
import { Platform, StyleSheet, View } from "react-native";

import { Button, Notice } from "@/components/ui";
import { dayRouteLegs, navigationLinks, type NavPlace } from "@/lib/navigation";
import { space } from "@/lib/theme";

/** Opens map links and reports a phone that has nothing to open them with. */
function useMapLink() {
  const [failed, setFailed] = useState(false);
  async function open(url: string) {
    setFailed(false);
    try {
      await Linking.openURL(url);
    } catch {
      setFailed(true);
    }
  }
  return { open, error: failed ? <Notice tone="error">Không mở được ứng dụng bản đồ trên máy này.</Notice> : null };
}

/** "Chỉ đường" button that unfolds into the map apps this phone can use. */
export function Directions({ place, variant = "ghost" }: { place: NavPlace; variant?: "ghost" | "secondary" }) {
  const [expanded, setExpanded] = useState(false);
  const { open, error } = useMapLink();
  return (
    <View style={styles.block}>
      <Button
        label="Chỉ đường"
        accessibilityLabel={`Chỉ đường đến ${place.label}`}
        expanded={expanded}
        icon="navigate-outline"
        variant={variant}
        onPress={() => setExpanded((value) => !value)}
      />
      {expanded ? (
        <View style={styles.apps}>
          {navigationLinks(place, Platform.OS).map(({ app, url }) => (
            <Button key={app} label={app} accessibilityLabel={`Mở ${place.label} bằng ${app}`} variant="secondary" onPress={() => void open(url)} />
          ))}
        </View>
      ) : null}
      {error}
    </View>
  );
}

/** One button per Google Maps leg of a day's route. */
export function DayRoute({ places }: { places: NavPlace[] }) {
  const { open, error } = useMapLink();
  const legs = dayRouteLegs(places);
  if (legs.length === 0) return null;
  return (
    <View style={styles.block}>
      {legs.map(({ label, url }) => (
        <Button key={label} label={label} icon="map-outline" variant="secondary" onPress={() => void open(url)} />
      ))}
      {error}
    </View>
  );
}

const styles = StyleSheet.create({
  block: { gap: space.sm },
  apps: { flexDirection: "row", flexWrap: "wrap", gap: space.sm },
});
