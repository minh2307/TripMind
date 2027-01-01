import assert from "node:assert/strict";
import { test } from "node:test";

import { REQUIRED_SOURCE_MARKERS, TEMPLATE_ASSET_HASHES, evaluate, exitCode } from "./store-checks.mjs";

const permission = (name, removed = false) => ({ $: { "android:name": name, ...(removed ? { "tools:node": "remove" } : {}) } });

/** A project that is ready for both stores; each test breaks one thing. */
function ready() {
  return {
    config: {
      name: "TripMind AI",
      version: "1.0.0",
      ios: {
        bundleIdentifier: "vn.tripmind.app",
        privacyManifests: {
          NSPrivacyTracking: false,
          NSPrivacyCollectedDataTypes: [{ NSPrivacyCollectedDataTypeTracking: false }],
          NSPrivacyAccessedAPITypes: [{ NSPrivacyAccessedAPIType: "NSPrivacyAccessedAPICategoryUserDefaults" }],
        },
      },
      android: { package: "vn.tripmind.app" },
      _internal: {
        modResults: {
          ios: {
            infoPlist: {
              ITSAppUsesNonExemptEncryption: false,
              NSAppTransportSecurity: { NSAllowsArbitraryLoads: false },
              NSLocationWhenInUseUsageDescription: "TripMind dùng vị trí của bạn một lần để gợi ý điểm đến gần bạn.",
            },
          },
          android: {
            manifest: {
              manifest: {
                "uses-permission": [
                  permission("android.permission.INTERNET"),
                  permission("android.permission.ACCESS_COARSE_LOCATION"),
                  permission("android.permission.CAMERA", true),
                ],
                application: [{ $: { "android:usesCleartextTraffic": "false" } }],
              },
            },
          },
        },
      },
    },
    eas: { build: { production: { autoIncrement: true } } },
    packageJson: { dependencies: { expo: "~58.0.0" } },
    env: {
      EXPO_PUBLIC_API_URL: "https://api.tripmind.vn",
      EXPO_PUBLIC_WEB_URL: "https://tripmind.vn",
      EXPO_PUBLIC_SUPPORT_EMAIL: "hotro@tripmind.vn",
      EXPO_PUBLIC_AI_PROVIDER_NAME: "Google (Gemini)",
    },
    assetHashes: Object.fromEntries(Object.keys(TEMPLATE_ASSET_HASHES).map((file) => [file, "a-real-icon"])),
    legalCopiesMatch: true,
    legalOperator: "Công ty TNHH TripMind, 1 Lê Lợi, Đà Nẵng",
    sources: Object.fromEntries(REQUIRED_SOURCE_MARKERS.map((marker) => [marker.file, marker.text])),
  };
}

test("a fully prepared project has nothing to report", () => {
  const findings = evaluate(ready());
  assert.deepEqual(findings, []);
  assert.equal(exitCode(findings, true), 0);
});

test("a permission a library merged in blocks the build until it is removed or declared", () => {
  const input = ready();
  input.config._internal.modResults.android.manifest.manifest["uses-permission"].push(permission("android.permission.RECORD_AUDIO"));
  const findings = evaluate(input);
  assert.equal(findings.length, 1);
  assert.equal(findings[0].level, "fail");
  assert.match(findings[0].message, /RECORD_AUDIO/);
  assert.equal(exitCode(findings, false), 1);
});

test("an unused iOS purpose string is reported", () => {
  const input = ready();
  input.config._internal.modResults.ios.infoPlist.NSFaceIDUsageDescription = "Allow $(PRODUCT_NAME) to access your Face ID biometric data.";
  assert.match(evaluate(input)[0].message, /NSFaceIDUsageDescription/);
});

test("removing in-app account deletion or the AI report button is caught", () => {
  const input = ready();
  input.sources["src/lib/auth.tsx"] = "";
  input.sources["src/app/(tabs)/assistant.tsx"] = "";
  const messages = evaluate(input).map((finding) => finding.message).join("\n");
  assert.match(messages, /xoá tài khoản trong app/);
  assert.match(messages, /báo cáo câu trả lời AI/);
});

test("a tracking SDK contradicts the no-tracking declarations", () => {
  const input = ready();
  input.packageJson.dependencies["react-native-google-mobile-ads"] = "^15.0.0";
  assert.equal(evaluate(input)[0].level, "fail");
});

test("publisher inputs only block a release check", () => {
  const input = ready();
  input.env = { EXPO_PUBLIC_API_URL: "http://localhost:8000", EXPO_PUBLIC_WEB_URL: "https://tripmind.example.org" };
  input.assetHashes["assets/icon.png"] = TEMPLATE_ASSET_HASHES["assets/icon.png"];
  input.legalOperator = "";
  const findings = evaluate(input);
  assert.deepEqual([...new Set(findings.map((finding) => finding.level))], ["todo"]);
  assert.equal(findings.length, 6);
  assert.equal(exitCode(findings, false), 0);
  assert.equal(exitCode(findings, true), 1);
});

test("a custom map server must be public https; empty means the default one", () => {
  const input = ready();
  input.env.EXPO_PUBLIC_MAP_STYLE_URL = "http://192.168.1.5/style.json";
  assert.match(evaluate(input)[0].message, /EXPO_PUBLIC_MAP_STYLE_URL/);
  input.env.EXPO_PUBLIC_MAP_STYLE_URL = "";
  assert.deepEqual(evaluate(input), []);
});

test("the web and in-app policy texts must be the same", () => {
  const input = ready();
  input.legalCopiesMatch = false;
  assert.match(evaluate(input)[0].message, /legal\.ts/);
});
