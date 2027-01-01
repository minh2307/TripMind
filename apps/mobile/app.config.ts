import type { ConfigContext, ExpoConfig } from "expo/config";

/**
 * One config for both stores. Everything a reviewer checks (permissions, usage strings,
 * encryption declaration, privacy manifest) is declared here, so `npm run check:store`
 * can verify it before a build is uploaded.
 *
 * APP_VARIANT=development builds a separate app id that may talk to a local HTTP API.
 * Store builds never allow cleartext traffic.
 */
const isDev = process.env.APP_VARIANT === "development";

// Both ids are permanent once the first build is uploaded. Change them before that, never after.
const APP_ID = isDev ? "com.tripmind.app.dev" : "com.tripmind.app";

const LOCATION_PURPOSE =
  "TripMind dùng vị trí của bạn một lần để gợi ý điểm đến gần bạn khi bạn chọn “Gần tôi”. Vị trí không được lưu lại và không dùng để theo dõi.";

export default ({ config }: ConfigContext): ExpoConfig => ({
  ...config,
  name: isDev ? "TripMind (dev)" : "TripMind AI",
  slug: "tripmind",
  scheme: "tripmind",
  version: "1.0.0",
  orientation: "portrait",
  icon: "./assets/icon.png",
  userInterfaceStyle: "light",
  ios: {
    bundleIdentifier: APP_ID,
    // Phone layouts only in v1: an iPad build is reviewed on iPad and needs iPad screenshots.
    supportsTablet: false,
    config: { usesNonExemptEncryption: false },
    infoPlist: {
      CFBundleDevelopmentRegion: "vi",
      CFBundleAllowMixedLocalizations: true,
      // HTTPS only, no own cryptography: answers the export-compliance question for every upload.
      ITSAppUsesNonExemptEncryption: false,
      NSLocationWhenInUseUsageDescription: LOCATION_PURPOSE,
      // Store builds talk HTTPS only; the development variant may also reach an API on the local network.
      NSAppTransportSecurity: { NSAllowsArbitraryLoads: false, ...(isDev ? { NSAllowsLocalNetworking: true } : {}) },
    },
    privacyManifests: {
      NSPrivacyTracking: false,
      NSPrivacyTrackingDomains: [],
      NSPrivacyCollectedDataTypes: [
        collected("NSPrivacyCollectedDataTypeEmailAddress", true),
        collected("NSPrivacyCollectedDataTypeName", true),
        collected("NSPrivacyCollectedDataTypeOtherUserContent", true),
        collected("NSPrivacyCollectedDataTypeCoarseLocation", false),
        // Search terms are logged without any user or device id, to see what travelers look for.
        collected("NSPrivacyCollectedDataTypeSearchHistory", false, "NSPrivacyCollectedDataTypePurposeAnalytics"),
      ],
      NSPrivacyAccessedAPITypes: [
        {
          NSPrivacyAccessedAPIType: "NSPrivacyAccessedAPICategoryUserDefaults",
          NSPrivacyAccessedAPITypeReasons: ["CA92.1"],
        },
      ],
    },
  },
  android: {
    package: APP_ID,
    adaptiveIcon: {
      backgroundColor: "#E6F4FE",
      foregroundImage: "./assets/android-icon-foreground.png",
      backgroundImage: "./assets/android-icon-background.png",
      monochromeImage: "./assets/android-icon-monochrome.png",
    },
    predictiveBackGestureEnabled: false,
    // "Gần tôi" searches a 20 km radius, so approximate location is enough (Play: request the minimum scope).
    permissions: ["ACCESS_COARSE_LOCATION"],
    // Libraries may merge these in; none of them is used, and each one must be justified in Play Console.
    blockedPermissions: [
      "android.permission.ACCESS_FINE_LOCATION",
      "android.permission.ACCESS_BACKGROUND_LOCATION",
      "android.permission.FOREGROUND_SERVICE",
      "android.permission.FOREGROUND_SERVICE_LOCATION",
      "android.permission.READ_EXTERNAL_STORAGE",
      "android.permission.WRITE_EXTERNAL_STORAGE",
      "android.permission.SYSTEM_ALERT_WINDOW",
      "android.permission.RECORD_AUDIO",
      "android.permission.CAMERA",
      "com.google.android.gms.permission.AD_ID",
    ],
  },
  web: { favicon: "./assets/favicon.png", bundler: "metro", output: "single" },
  plugins: [
    "expo-router",
    // The session token is stored without biometrics, so no Face ID purpose string is declared.
    ["expo-secure-store", { faceIDPermission: false }],
    "expo-web-browser",
    [
      "expo-location",
      {
        locationWhenInUsePermission: LOCATION_PURPOSE,
        // Approximate location is enough on iOS too; the app never asks for temporary full accuracy.
        isIosReducedAccuracyByDefault: true,
        locationFullAccuracyPermission: false,
        locationAlwaysAndWhenInUsePermission: false,
        locationAlwaysPermission: false,
        motionUsagePermission: false,
        isIosBackgroundLocationEnabled: false,
        isAndroidBackgroundLocationEnabled: false,
        isAndroidForegroundServiceEnabled: false,
      },
    ],
    ["expo-build-properties", { android: { usesCleartextTraffic: isDev } }],
  ],
  experiments: { typedRoutes: true },
  extra: {
    ...config.extra,
    // Shown in the AI consent sheet. It must name the company that actually receives the text.
    aiProviderName: process.env.EXPO_PUBLIC_AI_PROVIDER_NAME ?? "",
  },
});

/** Data sent to the TripMind API, tied to the account when `linked`. Never used for tracking. */
function collected(type: string, linked: boolean, purpose = "NSPrivacyCollectedDataTypePurposeAppFunctionality") {
  return {
    NSPrivacyCollectedDataType: type,
    NSPrivacyCollectedDataTypeLinked: linked,
    NSPrivacyCollectedDataTypeTracking: false,
    NSPrivacyCollectedDataTypePurposes: [purpose],
  };
}
