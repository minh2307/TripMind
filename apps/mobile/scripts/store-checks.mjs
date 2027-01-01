/**
 * The rules behind `npm run check:store`, kept free of I/O so they can be tested.
 * Each rule mirrors something App Store or Google Play review checks; see STORE_SUBMISSION.md.
 *
 * A finding is { level: "fail" | "todo", message }:
 *   fail - the project contradicts what the store listings will declare, in any mode.
 *   todo - a value only the publisher can supply; it becomes a failure with --release.
 */

export const ALLOWED_ANDROID_PERMISSIONS = [
  "android.permission.INTERNET",
  "android.permission.VIBRATE",
  "android.permission.ACCESS_COARSE_LOCATION",
];

export const ALLOWED_IOS_PURPOSE_KEYS = ["NSLocationWhenInUseUsageDescription"];

/** SHA-256 of the icons that `create-expo-app` ships. Apple rejects placeholder icons (guideline 2.3.8). */
export const TEMPLATE_ASSET_HASHES = {
  "assets/icon.png": "119462bb78eb240a65c869fc067ee599639b3cb5a41953f25c07b17d2a8c7e0f",
  "assets/android-icon-foreground.png": "9e3d0315a33c6799de601dd34cd8bf8cc3a8d16f3bf75592baec2ceb7240b391",
  "assets/android-icon-background.png": "fb139c2dee362ebf2070e23b96da6fc0d43f8492de38b8af1fd7223e19b5861d",
  "assets/android-icon-monochrome.png": "6371fc2c12e33ad2215a86c281db3d682a81bebe7c957a842c13b8bf00cceb83",
};

/** Packages that collect advertising or tracking data. The listings declare "no tracking", so none may be installed. */
const TRACKING_PACKAGES = [
  "expo-tracking-transparency",
  "expo-ads-admob",
  "react-native-google-mobile-ads",
  "react-native-fbsdk-next",
  "@react-native-firebase/analytics",
  "react-native-appsflyer",
  "react-native-adjust",
  "react-native-branch",
  "@amplitude/analytics-react-native",
  "mixpanel-react-native",
  "@segment/analytics-react-native",
];

/** Features both stores require for an app with accounts and AI answers. The text must stay in the source. */
export const REQUIRED_SOURCE_MARKERS = [
  { file: "src/lib/auth.tsx", text: "/api/v1/auth/me", why: "xoá tài khoản trong app (Apple 5.1.1(v), Google Play)" },
  { file: "src/app/delete-account.tsx", text: "deleteAccount", why: "màn hình xoá tài khoản" },
  { file: "src/app/(tabs)/assistant.tsx", text: "/api/v1/ai/answer-reports", why: "báo cáo câu trả lời AI (Google Play AI-generated content)" },
  { file: "src/components/ai-gate.tsx", text: "setAiConsent", why: "xin đồng ý trước khi gửi dữ liệu cho AI bên thứ ba (Apple 5.1.2(i))" },
  { file: "src/app/legal/privacy.tsx", text: "PRIVACY_SECTIONS", why: "chính sách quyền riêng tư trong app" },
];

function isPublicHttps(value) {
  try {
    const url = new URL(value);
    const host = url.hostname;
    const local = host === "localhost" || host.endsWith(".local") || /^(127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(host);
    return url.protocol === "https:" && !local && !host.endsWith("example.org") && !host.endsWith("example.com");
  } catch {
    return false;
  }
}

/**
 * @param input.config      output of `expo config --type introspect` for the production variant
 * @param input.eas         parsed eas.json
 * @param input.packageJson parsed package.json
 * @param input.env         EXPO_PUBLIC_* values the production build will use
 * @param input.assetHashes { "assets/icon.png": sha256, ... }
 * @param input.legalCopiesMatch whether the web and mobile legal.ts files are byte-identical
 * @param input.legalOperator the publisher named in the policy (LEGAL_OPERATOR in legal.ts)
 * @param input.sources     { relativePath: fileText } for REQUIRED_SOURCE_MARKERS
 */
export function evaluate(input) {
  const findings = [];
  const fail = (message) => findings.push({ level: "fail", message });
  const todo = (message) => findings.push({ level: "todo", message });

  const { config, eas, packageJson, env, assetHashes, legalCopiesMatch, legalOperator, sources } = input;
  const plist = config?._internal?.modResults?.ios?.infoPlist ?? {};
  const manifest = config?._internal?.modResults?.android?.manifest?.manifest ?? {};

  // --- Identity -------------------------------------------------------------------------
  const bundleId = config?.ios?.bundleIdentifier;
  const packageName = config?.android?.package;
  const idPattern = /^[a-z][a-z0-9]*(\.[a-z][a-z0-9]*)+$/;
  if (!idPattern.test(bundleId ?? "")) fail(`ios.bundleIdentifier không hợp lệ: ${bundleId}`);
  if (!idPattern.test(packageName ?? "")) fail(`android.package không hợp lệ: ${packageName}`);
  if (/\.dev$/.test(bundleId ?? "") || /\.dev$/.test(packageName ?? "")) fail("Đang kiểm tra biến thể development; bỏ APP_VARIANT khi kiểm tra bản store.");
  if (!/^\d+\.\d+\.\d+$/.test(config?.version ?? "")) fail(`version phải có dạng 1.2.3, đang là ${config?.version}`);
  if (!config?.name || config.name.length > 30) fail("Tên app phải có và không quá 30 ký tự (giới hạn của cả hai store).");

  // --- iOS ------------------------------------------------------------------------------
  if (plist.ITSAppUsesNonExemptEncryption !== false) fail("Thiếu ITSAppUsesNonExemptEncryption=false (khai báo mã hoá khi tải bản build lên).");
  if (plist.NSAppTransportSecurity?.NSAllowsArbitraryLoads !== false) fail("Bản store không được cho phép tải HTTP thường (NSAllowsArbitraryLoads phải là false).");
  if (plist.NSAppTransportSecurity?.NSAllowsLocalNetworking) fail("NSAllowsLocalNetworking chỉ dành cho biến thể development.");
  for (const key of Object.keys(plist)) {
    if (/^NS.*UsageDescription$/.test(key) && !ALLOWED_IOS_PURPOSE_KEYS.includes(key)) {
      fail(`Info.plist khai báo ${key} nhưng app không dùng quyền này (Apple 5.1.1: chỉ xin quyền thật sự cần).`);
    }
  }
  const locationPurpose = plist.NSLocationWhenInUseUsageDescription ?? "";
  if (locationPurpose.length < 40 || /\$\(PRODUCT_NAME\)|^Allow /.test(locationPurpose)) {
    fail("Chuỗi giải thích quyền vị trí phải nói rõ app dùng vị trí để làm gì (Apple 5.1.1(ii)).");
  }
  if (plist.UIBackgroundModes?.length) fail(`App khai báo chạy nền (${plist.UIBackgroundModes.join(", ")}) nhưng không có tính năng chạy nền.`);

  const privacy = config?.ios?.privacyManifests;
  if (!privacy) fail("Thiếu ios.privacyManifests (PrivacyInfo.xcprivacy).");
  else {
    if (privacy.NSPrivacyTracking !== false) fail("Privacy manifest phải khai NSPrivacyTracking=false.");
    if ((privacy.NSPrivacyCollectedDataTypes ?? []).some((item) => item.NSPrivacyCollectedDataTypeTracking)) {
      fail("Privacy manifest khai có dữ liệu dùng để theo dõi; app không theo dõi người dùng.");
    }
    if (!(privacy.NSPrivacyAccessedAPITypes ?? []).length) fail("Privacy manifest thiếu lý do dùng API bắt buộc (UserDefaults).");
  }

  // --- Android --------------------------------------------------------------------------
  const granted = (manifest["uses-permission"] ?? [])
    .filter((item) => item.$?.["tools:node"] !== "remove")
    .map((item) => item.$?.["android:name"]);
  for (const permission of granted) {
    if (!ALLOWED_ANDROID_PERMISSIONS.includes(permission)) {
      fail(`AndroidManifest có quyền ${permission} chưa được khai báo trong hồ sơ Google Play. Chặn nó trong blockedPermissions hoặc cập nhật hồ sơ.`);
    }
  }
  if (manifest.application?.[0]?.$?.["android:usesCleartextTraffic"] !== "false") fail("Bản store phải tắt usesCleartextTraffic.");

  // --- Dependencies -----------------------------------------------------------------------
  const dependencies = { ...packageJson?.dependencies, ...packageJson?.devDependencies };
  for (const name of TRACKING_PACKAGES) {
    if (dependencies[name]) fail(`Gói ${name} thu thập dữ liệu theo dõi/quảng cáo, trái với khai báo "không theo dõi" ở cả hai store.`);
  }

  // --- EAS ------------------------------------------------------------------------------
  const production = eas?.build?.production;
  if (!production) fail("eas.json thiếu cấu hình build production.");
  else {
    if (production.developmentClient) fail("Build production không được bật developmentClient.");
    if (production.android?.buildType === "apk") fail("Google Play chỉ nhận AAB; bỏ buildType apk khỏi build production.");
    if (production.distribution === "internal") fail("Build production phải là bản phát hành store, không phải internal.");
    if (production.env?.APP_VARIANT === "development") fail("Build production đang dùng biến thể development.");
  }

  // --- Required features ------------------------------------------------------------------
  for (const marker of REQUIRED_SOURCE_MARKERS) {
    if (!(sources?.[marker.file] ?? "").includes(marker.text)) fail(`Không còn thấy ${marker.why} trong ${marker.file}.`);
  }
  if (!legalCopiesMatch) fail("apps/web/src/lib/legal.ts khác apps/mobile/src/lib/legal.ts. Chính sách trong app và trên web phải giống nhau.");

  // --- Values only the publisher can supply -------------------------------------------------
  if (!isPublicHttps(env?.EXPO_PUBLIC_API_URL ?? "")) todo("EXPO_PUBLIC_API_URL phải là địa chỉ https:// công khai của API production (reviewer phải gọi được).");
  if (!isPublicHttps(env?.EXPO_PUBLIC_WEB_URL ?? "")) todo("EXPO_PUBLIC_WEB_URL phải là địa chỉ https:// công khai có /privacy, /terms và /account/delete.");
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(env?.EXPO_PUBLIC_SUPPORT_EMAIL ?? "") || /@example\.(org|com)$/.test(env?.EXPO_PUBLIC_SUPPORT_EMAIL ?? "")) {
    todo("EXPO_PUBLIC_SUPPORT_EMAIL phải là email hỗ trợ thật (hiện trong app và trong hồ sơ store).");
  }
  if (!(env?.EXPO_PUBLIC_AI_PROVIDER_NAME ?? "").trim()) {
    todo("EXPO_PUBLIC_AI_PROVIDER_NAME phải nêu tên công ty cung cấp mô hình AI mà API production dùng (Apple 5.1.2(i)).");
  }
  // Empty means the default OpenFreeMap server, which allows commercial apps.
  const mapStyle = (env?.EXPO_PUBLIC_MAP_STYLE_URL ?? "").trim();
  if (mapStyle && !isPublicHttps(mapStyle)) {
    todo("EXPO_PUBLIC_MAP_STYLE_URL phải là địa chỉ https:// công khai, hoặc để trống để dùng OpenFreeMap.");
  }
  if (!(legalOperator ?? "").trim()) {
    todo("LEGAL_OPERATOR trong src/lib/legal.ts (và bản sao ở apps/web) phải ghi tên pháp lý và địa chỉ của đơn vị phát hành app.");
  }
  for (const [file, templateHash] of Object.entries(TEMPLATE_ASSET_HASHES)) {
    if (assetHashes?.[file] === templateHash) todo(`${file} vẫn là icon mẫu của Expo. Thay bằng icon thật của TripMind (Apple 2.3.8).`);
    else if (!assetHashes?.[file]) fail(`Thiếu ${file}.`);
  }

  return findings;
}

/** Exit status for a list of findings: todos block only a release check. */
export function exitCode(findings, release) {
  return findings.some((finding) => finding.level === "fail" || (release && finding.level === "todo")) ? 1 : 0;
}
