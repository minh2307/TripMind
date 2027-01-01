import * as Linking from "expo-linking";
import { ScrollView, StyleSheet, Text, View } from "react-native";

import { text } from "@/components/ui";
import { SUPPORT_EMAIL } from "@/lib/config";
import { LEGAL_OPERATOR, LEGAL_UPDATED, type LegalSection } from "@/lib/legal";
import { colors, space } from "@/lib/theme";

export function LegalPage({ intro, sections }: { intro: string; sections: LegalSection[] }) {
  return (
    <ScrollView contentContainerStyle={styles.content}>
      <Text style={text.muted}>Cập nhật lần cuối: {LEGAL_UPDATED}</Text>
      <Text style={text.body}>{intro}</Text>
      {sections.map((section) => (
        <View key={section.title} style={styles.section}>
          <Text accessibilityRole="header" style={styles.heading}>
            {section.title}
          </Text>
          {section.paragraphs.map((paragraph) => (
            <Text key={paragraph} style={text.body}>
              {paragraph}
            </Text>
          ))}
        </View>
      ))}
      {LEGAL_OPERATOR ? <Text style={text.body}>Đơn vị vận hành: {LEGAL_OPERATOR}</Text> : null}
      {SUPPORT_EMAIL ? (
        <Text style={text.body}>
          Liên hệ:{" "}
          <Text accessibilityRole="link" style={styles.link} onPress={() => void Linking.openURL(`mailto:${SUPPORT_EMAIL}`)}>
            {SUPPORT_EMAIL}
          </Text>
        </Text>
      ) : null}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  content: { padding: space.lg, gap: space.lg, paddingBottom: space.xxl },
  section: { gap: space.sm },
  heading: { fontSize: 16, fontWeight: "700", color: colors.text },
  link: { color: colors.primary, textDecorationLine: "underline" },
});
