// Быстрая проверка, что публичное API отвечает (10 пользователей, 30 с).
// /health через ALB закрыт, поэтому проверяем публичные маршруты.
//   k6 run devops/load-tests/smoke.js                                   # локальный стенд
//   k6 run -e BASE_URL=https://89-169-139-143.sslip.io devops/load-tests/smoke.js
import http from 'k6/http';
import { check } from 'k6';

const CATALOG = __ENV.CATALOG_URL || __ENV.BASE_URL || 'http://localhost:8081';

export const options = {
  vus: 10,
  duration: '30s',
  insecureSkipTLSVerify: true,
  thresholds: { http_req_failed: ['rate<0.01'] },
};

export default function () {
  check(http.get(`${CATALOG}/categories`), { 'categories 200': (r) => r.status === 200 });
  check(http.get(`${CATALOG}/products?limit=10`), { 'products 200': (r) => r.status === 200 });
}
