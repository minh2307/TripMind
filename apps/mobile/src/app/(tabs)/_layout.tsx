import { Ionicons } from "@expo/vector-icons";
import { Tabs } from "expo-router";
import type { ColorValue } from "react-native";

import type { IconName } from "@/components/ui";
import { colors } from "@/lib/theme";

function icon(name: IconName) {
  return function TabIcon({ color, size }: { color: ColorValue; size: number }) {
    return <Ionicons name={name} size={size} color={typeof color === "string" ? color : undefined} />;
  };
}

export default function TabsLayout() {
  return (
    <Tabs
      screenOptions={{
        tabBarActiveTintColor: colors.primary,
        tabBarInactiveTintColor: colors.textMuted,
        headerTitleStyle: { color: colors.text },
        sceneStyle: { backgroundColor: colors.background },
      }}
    >
      <Tabs.Screen name="index" options={{ title: "Khám phá", tabBarIcon: icon("compass-outline") }} />
      <Tabs.Screen name="assistant" options={{ title: "Trợ lý AI", tabBarIcon: icon("sparkles-outline") }} />
      <Tabs.Screen name="trips" options={{ title: "Chuyến đi", tabBarIcon: icon("map-outline") }} />
      <Tabs.Screen name="account" options={{ title: "Tài khoản", tabBarIcon: icon("person-circle-outline") }} />
    </Tabs>
  );
}
