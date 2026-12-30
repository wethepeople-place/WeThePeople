/**
 * PoliticsGram strict read-only launch gate.
 *
 * Run only against an explicitly approved production or candidate base URL:
 *   k6 run -e BASE_URL=https://api.example.com tests/load/launch-gate.js
 */

import http from "k6/http";
import { check, sleep } from "k6";
import { Counter, Rate, Trend } from "k6/metrics";

const BASE_URL = (__ENV.BASE_URL || "").replace(/\/$/, "");
if (!BASE_URL.startsWith("https://")) throw new Error("BASE_URL must be an explicit HTTPS origin");

const failures = new Rate("launch_failures");
const requests = new Counter("launch_requests");
const healthLatency = new Trend("launch_health", true);
const databaseLatency = new Trend("launch_database", true);
const feedLatency = new Trend("launch_feed", true);
const dashboardLatency = new Trend("launch_dashboard", true);
const peopleLatency = new Trend("launch_people", true);
const searchLatency = new Trend("launch_search", true);

export const options = {
  stages: [
    { duration: "20s", target: 5 },
    { duration: "20s", target: 20 },
    { duration: "80s", target: 20 },
    { duration: "20s", target: 0 },
  ],
  thresholds: {
    http_req_failed: ["rate<0.001"],
    launch_failures: ["rate<0.001"],
    http_req_duration: ["p(95)<500", "p(99)<1000"],
    launch_health: ["p(95)<200"],
    launch_database: ["p(95)<50", "p(99)<100"],
    launch_feed: ["p(95)<400", "p(99)<1000"],
    launch_dashboard: ["p(95)<400"],
    launch_people: ["p(95)<500"],
    launch_search: ["p(95)<500"],
  },
};

const endpoints = [
  { name: "health", path: "/health", trend: healthLatency },
  { name: "feed", path: "/discussions?offset=0&limit=20", trend: feedLatency },
  { name: "dashboard", path: "/dashboard/stats", trend: dashboardLatency },
  { name: "people", path: "/people?limit=20", trend: peopleLatency },
  { name: "search", path: "/search?q=jobs", trend: searchLatency },
];

export default function () {
  const endpoint = endpoints[Math.floor(Math.random() * endpoints.length)];
  const response = http.get(`${BASE_URL}${endpoint.path}`, {
    headers: { Accept: "application/json" },
    tags: { endpoint: endpoint.name },
  });

  endpoint.trend.add(response.timings.duration);
  requests.add(1);

  let parsed = null;
  try {
    parsed = response.json();
  } catch (_) {
    parsed = null;
  }

  let databaseLatencyValid = true;
  if (endpoint.name === "health") {
    const value = parsed && parsed.database && Number(parsed.database.latency_ms);
    databaseLatencyValid = Number.isFinite(value) && value >= 0;
    if (databaseLatencyValid) databaseLatency.add(value);
  }

  const passed = check(response, {
    "HTTP 200": (result) => result.status === 200,
    "JSON response": (result) => String(result.headers["Content-Type"] || "").includes("application/json"),
    "health exposes DB latency": () => endpoint.name !== "health" || databaseLatencyValid,
  });
  failures.add(!passed);
  sleep(0.25 + Math.random() * 0.75);
}

export function handleSummary(data) {
  const metrics = [
    "http_req_duration",
    "launch_health",
    "launch_database",
    "launch_feed",
    "launch_dashboard",
    "launch_people",
    "launch_search",
  ];
  console.log("\nPoliticsGram launch latency evidence");
  for (const name of metrics) {
    const values = data.metrics[name] && data.metrics[name].values;
    if (!values) continue;
    console.log(`${name}: p50=${(values.med || 0).toFixed(1)}ms p95=${(values["p(95)"] || 0).toFixed(1)}ms p99=${(values["p(99)"] || 0).toFixed(1)}ms`);
  }
  return {};
}
