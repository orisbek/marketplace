// Нагрузочный тест для демонстрации HPA: покупатели просматривают каталог.
// Нагрузка растёт ступенями, CPU подов catalog/reviews превышает порог HPA (60 % от requests),
// и HPA добавляет поды. Смотреть: дашборд Marketplace (RPS, реплики HPA) и `kubectl get hpa -w`.
//
// Локальный стенд (kind):
//   k6 run devops/load-tests/load.js
// Облако (ALB, все сервисы за одним адресом):
//   k6 run -e BASE_URL=https://89-169-139-143.sslip.io devops/load-tests/load.js
// Параметры: -e PEAK_VUS=60 (пик виртуальных пользователей), -e HOLD=3m (сколько держать пик).
import http from 'k6/http';
import { check, sleep } from 'k6';

const BASE = __ENV.BASE_URL;
const CATALOG = __ENV.CATALOG_URL || BASE || 'http://localhost:8081';
const ORDERS = __ENV.ORDERS_URL || BASE || 'http://localhost:8082';
const REVIEWS = __ENV.REVIEWS_URL || BASE || 'http://localhost:8083';
const PEAK = parseInt(__ENV.PEAK_VUS || '40', 10);
const HOLD = __ENV.HOLD || '3m';

export const options = {
  insecureSkipTLSVerify: true, // у ALB самоподписанный сертификат
  scenarios: {
    browse: {
      executor: 'ramping-vus',
      startVUs: 0,
      stages: [
        { duration: '30s', target: Math.ceil(PEAK / 4) }, // разогрев
        // Рост за 2 минуты: HPA проверяет метрики раз в 15 с, новому поду нужно ~20 с на старт.
        // При росте за 1 минуту один под не успевал получить подмогу и p95 выходил за 1 с.
        { duration: '2m', target: PEAK }, // рост
        { duration: HOLD, target: PEAK }, // пик: HPA добавляет поды
        { duration: '30s', target: 0 }, // спад
      ],
      gracefulRampDown: '10s',
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.01'], // меньше 1 % ошибок, в том числе во время масштабирования
    http_req_duration: ['p(95)<1000'], // 95 % ответов быстрее 1 с
    checks: ['rate>0.99'],
  },
};

function uuid() {
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    return (c === 'x' ? r : (r & 0x3) | 0x8).toString(16);
  });
}

export function setup() {
  const r = http.get(`${CATALOG}/products?limit=50`);
  check(r, { 'setup: каталог доступен': (x) => x.status === 200 });
  const ids = (r.json('items') || []).map((p) => p.id);
  if (ids.length === 0) throw new Error(`В каталоге ${CATALOG} нет активных товаров`);
  return { ids };
}

export default function (data) {
  const id = data.ids[Math.floor(Math.random() * data.ids.length)];
  const user = { headers: { 'X-User-Id': uuid() } };

  const responses = http.batch([
    ['GET', `${CATALOG}/products?limit=20&sort=new`, null, { tags: { name: 'GET /products' } }],
    ['GET', `${CATALOG}/products/${id}`, null, { tags: { name: 'GET /products/{id}' } }],
    ['GET', `${CATALOG}/categories`, null, { tags: { name: 'GET /categories' } }],
    ['GET', `${REVIEWS}/products/${id}/reviews`, null, { tags: { name: 'GET /products/{id}/reviews' } }],
    ['GET', `${REVIEWS}/products/${id}/rating`, null, { tags: { name: 'GET /products/{id}/rating' } }],
    ['GET', `${ORDERS}/orders`, null, Object.assign({ tags: { name: 'GET /orders' } }, user)],
  ]);
  check(responses, {
    'все ответы 200': (rs) => rs.every((x) => x.status === 200),
  });
  sleep(0.2 + Math.random() * 0.3);
}
