import { useEffect, useState } from "react";

const services = { catalog: "Каталог", orders: "Заказы", reviews: "Отзывы" };
async function sample(name) {
  const r = await fetch("/api/" + name + "/metrics", {
    signal: AbortSignal.timeout(1800),
  });
  if (!r.ok) throw Error(r.status);
  const text = await r.text();
  const value = (k) =>
    Number(
      text
        .split("\n")
        .find((l) => l.startsWith(k + " "))
        ?.split(" ")[1],
    );
  const rows = text
    .split("\n")
    .filter(
      (l) =>
        l.startsWith("http_requests_total{") &&
        !/path="\/(metrics|health|ready)"/.test(l),
    );
  const sum = (arr) => arr.reduce((n, l) => n + Number(l.split(" ").at(-1)), 0);
  return {
    time: performance.now() / 1000,
    start: value("process_start_time_seconds"),
    requests: sum(rows),
    errors: sum(rows.filter((l) => /status="5/.test(l))),
    cpu: value("process_cpu_seconds_total"),
    mb: value("process_resident_memory_bytes") / 1048576,
  };
}

function Cluster() {
  const [history, setHistory] = useState([]);
  useEffect(() => {
    let active = true;
    const refresh = async () => {
      const batch = await fetch("/lab/hpa")
        .then((r) => r.json())
        .catch(() => []);
      if (active) setHistory((prev) => [...prev.slice(-29), batch]);
    };
    refresh();
    const timer = setInterval(refresh, 5000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);
  if (!history.at(-1)?.length) return null;
  return (
    <>
      <h2>Kubernetes · K3s</h2>
      <p>
        Реплики за последние 150 секунд. HPA сравнивает загрузку CPU с
        запрошенным ресурсом.
      </p>
      <section className="grid">
        {history.at(-1).map((row) => (
          <article key={row.name}>
            <div className="row">
              <b>{services[row.name]}</b>
              <small>
                от {row.min} до {row.max}
              </small>
            </div>
            <p>
              CPU {row.cpu ?? "…"}% · цель {row.target}%
            </p>
            <div className="spark">
              {history.map((batch, j) => (
                <i
                  key={j}
                  style={{
                    height:
                      ((batch.find((x) => x.name === row.name)?.replicas || 0) /
                        row.max) *
                        100 +
                      "%",
                  }}
                />
              ))}
            </div>
            <p>
              Реплик сейчас <b>{row.replicas}</b> · цель <b>{row.desired}</b>
            </p>
          </article>
        ))}
      </section>
    </>
  );
}

export default function Metrics() {
  const [series, set] = useState([]);
  useEffect(() => {
    let active = true;
    async function refresh() {
      const batch = await Promise.all(
        Object.keys(services).map((k) => sample(k).catch(() => null)),
      );
      if (active) set((prev) => [...prev.slice(-29), batch]);
    }
    refresh();
    const timer = setInterval(refresh, 2000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);
  return (
    <>
      <Cluster />
      <h2>Docker Compose · API витрины</h2>
      <p>
        За последнюю минуту · обновление каждые 2 секунды. CPU в процентах от
        одного ядра, память процесса в МиБ. Ошибки 5xx с момента запуска.
      </p>
      <section className="grid">
        {Object.values(services).map((name, i) => {
          const last = series.at(-1)?.[i];
          const rate = (key, j) => {
            const a = series[j - 1]?.[i],
              b = series[j]?.[i];
            return a && b && a.start === b.start
              ? (b[key] - a[key]) / (b.time - a.time)
              : null;
          };
          const rates = series.map((_, j) => rate("requests", j));
          const max = Math.max(1, ...rates);
          const cpu = rate("cpu", series.length - 1);
          return (
            <article key={name}>
              <h2>{name}</h2>
              {last ? (
                <>
                  <p>
                    <b>{rates.at(-1)?.toFixed(1) ?? "…"}</b> запросов/с
                  </p>
                  <div className="spark">
                    {rates.map((r, j) => (
                      <i
                        key={j}
                        style={{ height: ((r || 0) / max) * 100 + "%" }}
                      />
                    ))}
                  </div>
                  <p>
                    CPU {cpu == null ? "…" : (cpu * 100).toFixed(1) + "%"} · RAM{" "}
                    {last.mb.toFixed(0)} МиБ
                  </p>
                  <div className="row">
                    <small>Запросов {last.requests}</small>
                    <b>5xx · {last.errors}</b>
                  </div>
                </>
              ) : (
                <p>{series.length ? "Нет связи" : "Подключение…"}</p>
              )}
            </article>
          );
        })}
      </section>
    </>
  );
}
