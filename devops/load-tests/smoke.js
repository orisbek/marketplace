import http from 'k6/http';
import { check } from 'k6';

export const options = { vus: 10, duration: '30s' };

export default function () {
  const r = http.get(`${__ENV.BASE_URL}/health`);
  check(r, { 'status 200': (x) => x.status === 200 });
}
