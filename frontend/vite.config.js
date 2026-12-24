import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

import { execFile } from "node:child_process";
import { fileURLToPath } from "node:url";
import { existsSync } from "node:fs";

// Фиксированный запрос к локальному кластеру. Не принимаем команды и параметры клиента.
const config = fileURLToPath(
  new URL("../infra/environments/lab/lab-config", import.meta.url),
);
const hpa = {
  name: "local-hpa",
  configureServer(server) {
    server.middlewares.use("/lab/hpa", (req, res) => {
      res.setHeader("Content-Type", "application/json");
      res.setHeader("Cache-Control", "no-store");
      if (req.method !== "GET" || !existsSync(config)) return res.end("[]");
      execFile(
        "kubectl",
        [
          "--kubeconfig",
          config,
          "--context=default",
          "--server=https://127.0.0.1:16443",
          "--request-timeout=3s",
          "-n",
          "marketplace",
          "get",
          "hpa",
          "-o",
          "json",
        ],
        { timeout: 4500 },
        (err, stdout) => {
          if (err) return res.end("[]");
          try {
            const rows = JSON.parse(stdout).items.map(
              ({ metadata, spec, status }) => ({
                name: metadata.name,
                replicas: status.currentReplicas,
                desired: status.desiredReplicas,
                min: spec.minReplicas,
                max: spec.maxReplicas,
                cpu: status.currentMetrics?.[0]?.resource?.current
                  ?.averageUtilization,
                target: spec.metrics[0].resource.target.averageUtilization,
              }),
            );
            res.end(JSON.stringify(rows));
          } catch {
            res.end("[]");
          }
        },
      );
    });
  },
};
const proxy = Object.fromEntries(
  ["catalog", "orders", "reviews"].map((name, index) => [
    "/api/" + name + "/",
    {
      target: "http://127.0.0.1:" + (18081 + index),
      rewrite: (path) => path.replace(/^\/api\/\w+/, ""),
      configure(server) {
        server.on("proxyReq", (req) => req.removeHeader("cookie"));
      },
    },
  ]),
);
export default defineConfig({
  plugins: [react(), hpa],
  server: { proxy },
  preview: { proxy },
});
