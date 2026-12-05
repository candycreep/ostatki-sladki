// Smoke load check of NFR-01: the nearby list at the rate of the requirement.
// 10 requests a second (the arrival rate is fixed, not the number of users: a slow
// service gets the same rate, not fewer requests), 30 seconds.
// Thresholds are the measure of NFR-01: 95th percentile ≤ 300 ms, 0 % errors.
//
//   docker run --rm -i -e BASE_URL=http://host.docker.internal:8080 grafana/k6 run - <tests/load/smoke.js
import http from "k6/http";
import { check } from "k6";

const BASE_URL = __ENV.BASE_URL || "http://localhost:8080";

export const options = {
  scenarios: {
    nearby: {
      executor: "constant-arrival-rate",
      rate: 10,
      timeUnit: "1s",
      duration: "30s",
      preAllocatedVUs: 10,
      maxVUs: 50,
    },
  },
  thresholds: {
    http_req_duration: ["p(95)<=300"],
    http_req_failed: ["rate==0"],
    checks: ["rate==1"],
    dropped_iterations: ["count==0"],
  },
};

export default function () {
  // A point in the centre, radius 2 km — the stimulus of the NFR-01 scenario
  const response = http.get(`${BASE_URL}/v1/offers?lat=54.985&lon=73.367&radius_m=2000`);
  check(response, {
    "200": (r) => r.status === 200,
    "offers found": (r) => r.json("items").length > 0,
  });
}
