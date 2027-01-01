/** Build-time settings. EXPO_PUBLIC_* values are inlined by Metro; see .env.example. */

import { MAP_STYLE_URL as DEFAULT_MAP_STYLE_URL } from "./vietnamMap";

function origin(value: string | undefined, fallback: string): string {
  return (value?.trim() || fallback).replace(/\/+$/, "");
}

export const API_BASE_URL = origin(process.env.EXPO_PUBLIC_API_URL, "http://localhost:8000");
export const WEB_BASE_URL = origin(process.env.EXPO_PUBLIC_WEB_URL, "http://localhost:3000");
export const SUPPORT_EMAIL = process.env.EXPO_PUBLIC_SUPPORT_EMAIL?.trim() ?? "";
export const AI_PROVIDER_NAME = process.env.EXPO_PUBLIC_AI_PROVIDER_NAME?.trim() ?? "";
export const MAP_STYLE_URL = process.env.EXPO_PUBLIC_MAP_STYLE_URL?.trim() || DEFAULT_MAP_STYLE_URL;
