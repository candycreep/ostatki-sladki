// Saturation: how many nearby lists a second the service gives at most.
// 20 users without pauses for 30 seconds; no thresholds — the rate here is set by the
// speed of the service, so its percentile is not compared with NFR-01. Outside CI.
//
//   docker run --rm -i -e BASE_URL=http://host.docker.internal:8080 grafana/k6 run - <tests/load/saturation.js
import http from "k6/http";
import { check } from "k6";

const BASE_URL = __ENV.BASE_URL || "http://localhost:8080";

export const options = { vus: 20, duration: "30s" };

export default function () {
  const response = http.get(`${BASE_URL}/v1/offers?lat=54.985&lon=73.367&radius_m=2000`);
  check(response, { "200": (r) => r.status === 200 });
}
