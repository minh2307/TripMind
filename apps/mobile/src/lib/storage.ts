import AsyncStorage from "@react-native-async-storage/async-storage";
import * as SecureStore from "expo-secure-store";
import { Platform } from "react-native";

const TOKEN_KEY = "tripmind_token";
const OFFLINE_PREFIX = "tripmind_offline_trip_";
const AI_CONSENT_KEY = "tripmind_ai_consent_v1";

/** The session token lives in the Keychain / Keystore. Browsers have neither, so web falls back to AsyncStorage. */
const secure = Platform.OS !== "web";

export async function loadToken(): Promise<string | null> {
  try {
    return secure ? await SecureStore.getItemAsync(TOKEN_KEY) : await AsyncStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export async function saveToken(token: string | null): Promise<void> {
  try {
    if (token === null) {
      await (secure ? SecureStore.deleteItemAsync(TOKEN_KEY) : AsyncStorage.removeItem(TOKEN_KEY));
    } else {
      await (secure ? SecureStore.setItemAsync(TOKEN_KEY, token) : AsyncStorage.setItem(TOKEN_KEY, token));
    }
  } catch {
    // The session still works for this launch; it just will not survive a restart.
  }
}

export interface OfflineCopy<T> {
  savedAt: string;
  data: T;
}

export async function saveOfflineTrip<T>(tripId: string, data: T): Promise<void> {
  const copy: OfflineCopy<T> = { savedAt: new Date().toISOString(), data };
  await AsyncStorage.setItem(OFFLINE_PREFIX + tripId, JSON.stringify(copy));
}

export async function loadOfflineTrip<T>(tripId: string): Promise<OfflineCopy<T> | null> {
  try {
    const raw = await AsyncStorage.getItem(OFFLINE_PREFIX + tripId);
    return raw ? (JSON.parse(raw) as OfflineCopy<T>) : null;
  } catch {
    return null;
  }
}

export async function removeOfflineTrip(tripId: string): Promise<void> {
  await AsyncStorage.removeItem(OFFLINE_PREFIX + tripId).catch(() => {});
}

/** Sign-out and account deletion must leave no personal trip on the device. */
export async function removeAllOfflineTrips(): Promise<void> {
  try {
    const keys = await AsyncStorage.getAllKeys();
    await AsyncStorage.multiRemove(keys.filter((key) => key.startsWith(OFFLINE_PREFIX)));
  } catch {
    // Nothing readable means nothing to remove.
  }
}

export async function loadAiConsent(): Promise<boolean> {
  return (await AsyncStorage.getItem(AI_CONSENT_KEY).catch(() => null)) === "granted";
}

export async function saveAiConsent(granted: boolean): Promise<void> {
  await (granted ? AsyncStorage.setItem(AI_CONSENT_KEY, "granted") : AsyncStorage.removeItem(AI_CONSENT_KEY)).catch(() => {});
}
