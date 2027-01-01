/** One palette and spacing scale, matching the web app's brand colours. */
export const colors = {
  primary: "#006591",
  primaryPressed: "#004E70",
  accent: "#0EA5E9",
  tint: "#E0F2FE",
  background: "#F8FAFC",
  surface: "#FFFFFF",
  border: "#E2E8F0",
  text: "#0F172A",
  textMuted: "#475569",
  danger: "#B91C1C",
  dangerTint: "#FEE2E2",
  warning: "#92400E",
  warningTint: "#FEF3C7",
  success: "#166534",
  successTint: "#DCFCE7",
} as const;

export const space = { xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 32 } as const;
export const radius = { sm: 8, md: 12, lg: 16, pill: 999 } as const;
/** Smallest touch target both platforms accept (44pt iOS, 48dp Android). */
export const MIN_TOUCH = 48;
