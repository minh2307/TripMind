// TripMind AI Performance Benchmark Workload (T052 / NFR-PERF-001, NFR-PERF-002)
// Usage:
//   BASE_URL=http://localhost:8000 DATASET_VERSION=golden_seed_v1 VUS=5 DURATION=30s \
//   AUTH_TOKEN=<bearer_jwt> k6 run tests/performance/k6_workload.js

import http from "k6/http";
import { check } from "k6";

const BASE_URL = __ENV.BASE_URL || "http://localhost:8000";
const DATASET_VERSION = __ENV.DATASET_VERSION || "unspecified";
const VUS = Number(__ENV.VUS || 5);
const DURATION = __ENV.DURATION || "30s";
const AUTH_TOKEN = __ENV.AUTH_TOKEN || "";
const PROVINCE_CODE = __ENV.PROVINCE_CODE || "48";

const authHeaders = AUTH_TOKEN
  ? { Authorization: `Bearer ${AUTH_TOKEN}`, "Content-Type": "application/json" }
  : { "Content-Type": "application/json" };

export const options = {
  scenarios: {
    search_crud: {
      executor: "constant-vus",
      vus: VUS,
      duration: DURATION,
      exec: "runSearchCrud",
    },
    spatial: {
      executor: "constant-vus",
      vus: VUS,
      duration: DURATION,
      exec: "runSpatial",
    },
    rag: {
      executor: "constant-vus",
      vus: Math.max(1, Math.min(VUS, 2)),
      duration: DURATION,
      exec: "runRag",
    },
    planner: {
      executor: "constant-vus",
      vus: 1,
      duration: DURATION,
      exec: "runPlanner",
    },
  },
  thresholds: {
    "http_req_duration{scenario:search_crud}": ["p(95)<300"],
    "http_req_duration{scenario:spatial}": ["p(95)<500"],
    "http_req_duration{scenario:rag}": ["p(95)<6000"],
    "http_req_duration{scenario:planner}": ["p(95)<25000"],
    http_req_failed: ["rate<0.05"],
  },
};

export function runSearchCrud() {
  const res = http.get(`${BASE_URL}/api/v1/destinations?admin_unit=${encodeURIComponent(PROVINCE_CODE)}&page_size=20`);
  check(res, { "search_crud status 200": (r) => r.status === 200 });
}

export function runSpatial() {
  const res = http.get(`${BASE_URL}/api/v1/destinations/nearby?bbox=108.1,15.9,108.4,16.2`);
  check(res, { "spatial status 200": (r) => r.status === 200 });
}

export function runRag() {
  const payload = JSON.stringify({
    question: "Lịch sử Cầu Rồng Đà Nẵng?",
    province_code: PROVINCE_CODE,
    top_k: 3,
  });
  const res = http.post(`${BASE_URL}/api/v1/ai/knowledge-query`, payload, { headers: authHeaders });
  check(res, { "rag status 200": (r) => r.status === 200 });
}

export function runPlanner() {
  const payload = JSON.stringify({
    prompt: "Lịch trình 1 ngày tham quan Đà Nẵng",
    transport_mode: "CAR",
    num_days: 1,
  });
  const res = http.post(`${BASE_URL}/api/v1/demo/agent/plan`, payload, { headers: authHeaders });
  check(res, { "planner status 200": (r) => r.status === 200 });
}

export function handleSummary(data) {
  const summary = {
    tool: "k6",
    dataset_version: DATASET_VERSION,
    vus: VUS,
    duration: DURATION,
    province_code: PROVINCE_CODE,
    timestamp_utc: new Date().toISOString(),
    metrics: data.metrics,
    note: "stream_ingest (<10s) must be measured separately via Kafka-to-Bronze drain benchmark.",
  };
  return {
    "tests/performance/k6-summary.json": JSON.stringify(summary, null, 2),
  };
}
