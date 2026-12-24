import { useEffect, useState } from "react";
import "./App.css";
import Metrics from "./Metrics";

const user = (localStorage.buyer ||= crypto.randomUUID());
const seller = (localStorage.seller ||= crypto.randomUUID());
const names = {
  created: "Ожидает оплаты",
  paid: "Оплачен",
  shipped: "В пути",
  delivered: "Доставлен",
  cancelled: "Отменён",
  draft: "Черновик",
  pending_moderation: "На проверке",
  rejected: "Фото отклонено",
  active: "В продаже",
  archived: "В архиве",
};
const next = {
  created: ["paid", "Оплатить"],
  paid: ["shipped", "Отправить"],
  shipped: ["delivered", "Подтвердить доставку"],
};
const money = (n) => Number(n).toLocaleString("ru-RU") + " ₸";
async function api(path, body, method = body ? "POST" : "GET", id = user) {
  const r = await fetch("/api/" + path, {
    method,
    headers: { "X-User-Id": id, "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await r.json().catch(() => null);
  if (!r.ok)
    throw Error(
      typeof data?.detail === "string"
        ? data.detail
        : "Ошибка запроса " + r.status,
    );
  return data;
}
import {
  Menu,
  Search,
  Heart,
  ShoppingBag,
  UserRound,
  MapPin,
  ArrowUpRight,
  X,
  Plus,
  Minus,
  Trash2,
  ChevronDown,
  ArrowLeft,
  Store,
  Package,
} from "lucide-react";
import kk from "./kk.json";
const kz = localStorage.lang === "KZ";
const t = (ru, k) => (kz ? k : ru);
document.documentElement.lang = kz ? "kk" : "ru";
const index = (p) =>
  p.id.startsWith("fa510000-0000-4000-8000-")
    ? Number(p.id.slice(-12)) - 1
    : -1;
const title = (p) => (kz && kk[index(p)]) || p.title;
const sections = [
  "electronics",
  "clothes",
  "shoes",
  "home",
  "sport",
  "accessories",
];
const category = (c) =>
  (kz &&
    ["Электроника", "Киім", "Аяқ киім", "Үй", "Спорт", "Аксессуарлар"][
      sections.indexOf(c.slug)
    ]) ||
  c.name;
const status = (s) =>
  kz
    ? {
        created: "Төлем күтілуде",
        paid: "Төленді",
        shipped: "Жолда",
        delivered: "Жеткізілді",
        cancelled: "Бас тартылды",
        active: "Сатылымда",
        draft: "Жоба",
        rejected: "Қабылданбады",
        pending_moderation: "Тексерілуде",
        archived: "Мұрағатта",
      }[s] || s
    : names[s] || s;
function useSaved(key, initial) {
  const [value, set] = useState(
    () => JSON.parse(localStorage.getItem(key) ?? "null") ?? initial,
  );
  useEffect(() => {
    localStorage.setItem(key, JSON.stringify(value));
  }, [key, value]);
  return [value, set];
}
async function list(path, id = user) {
  const rows = [];
  while (true) {
    const page = await api(
      path +
        (path.includes("?") ? "&" : "?") +
        "limit=100&offset=" +
        rows.length,
      undefined,
      "GET",
      id,
    );
    rows.push(...page.items);
    if (!page.items.length || rows.length >= page.total) return rows;
  }
}
function Stock({ product }) {
  return (
    <div className="stock">
      {t("Осталось у продавца", "Сатушыда қалды")}{" "}
      <b>
        {product.stock} {t("шт.", "дана")}
      </b>
    </div>
  );
}
function Picture({ p }) {
  const i = p.id === "00000000-0000-0000-0000-000000000201" ? 0 : index(p);
  const src = p.images?.find((x) => x.photo_url)?.photo_url;
  return (
    <div className="picture">
      {i >= 0 ? (
        <div
          role="img"
          aria-label={title(p)}
          className="tile"
          style={{
            backgroundImage:
              "url(/" + (i < 16 ? "collection" : "essentials") + ".png)",
            backgroundPosition:
              ((i % 4) * 100) / 3 +
              "% " +
              (Math.floor((i % 16) / 4) * 100) / 3 +
              "%",
          }}
        />
      ) : src ? (
        <img src={src} alt={p.title} />
      ) : (
        <Package size={44} />
      )}
    </div>
  );
}
function App() {
  const [page, setPage] = useState(() => location.hash.slice(1) || "home");
  const [products, setProducts] = useState(null),
    [cats, setCats] = useState([]),
    [orders, setOrders] = useState([]),
    [mine, setMine] = useState([]);
  const [version, refresh] = useState(0),
    [busy, setBusy] = useState(false),
    [notice, tell] = useState("");
  const [query, search] = useState(""),
    [sort, order] = useState("default"),
    [max, price] = useState(""),
    [menu, toggle] = useState("");
  const [bag, save] = useSaved("salemBag", {}),
    [likes, like] = useSaved("salemLikes", []),
    [city, move] = useSaved("salemCity", "Алматы");
  const [role, switchTo] = useSaved("salemRole", "buyer");
  const go = (path) => {
    location.hash = path;
    setPage(path);
    toggle("");
    search("");
    price("");
    order("default");
    window.scrollTo(0, 0);
  };
  useEffect(() => {
    function change() {
      const path = location.hash.slice(1) || "home";
      if (path !== "catalog") {
        search("");
        price("");
        order("default");
      }
      setPage(path);
      toggle("");
      window.scrollTo(0, 0);
    }
    function close(e) {
      if (
        e.key === "Escape" ||
        (e.type === "click" && !e.target.closest("header"))
      )
        toggle("");
    }
    window.addEventListener("hashchange", change);
    window.addEventListener("keydown", close);
    window.addEventListener("click", close);
    return () => {
      window.removeEventListener("hashchange", change);
      window.removeEventListener("keydown", close);
      window.removeEventListener("click", close);
    };
  }, []);
  useEffect(() => {
    let live = true;
    const load = (promise, set) =>
      promise
        .then((x) => {
          if (live) set(x);
        })
        .catch((e) => {
          if (live) tell(e.message);
        });
    load(list("catalog/products"), setProducts);
    load(
      api("catalog/categories").then((a) =>
        a.sort((a, b) => sections.indexOf(a.slug) - sections.indexOf(b.slug)),
      ),
      setCats,
    );
    if (page === "orders" || page.startsWith("item/"))
      load(list("orders/orders"), setOrders);
    const own = () =>
      load(list("catalog/products?seller_id=" + seller, seller), setMine);
    if (page === "seller" || page.startsWith("edit/")) own();
    const timer = page === "seller" && setInterval(own, 4000);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, [page, version]);
  useEffect(() => {
    if (notice) {
      const id = setTimeout(() => tell(""), 4800);
      return () => clearTimeout(id);
    }
  }, [notice]);
  async function run(fn) {
    if (busy) return;
    setBusy(true);
    tell("");
    try {
      await fn();
    } catch (e) {
      tell(e.message);
    } finally {
      setBusy(false);
      refresh((n) => n + 1);
    }
  }
  const items = products || [],
    count = Object.values(bag).reduce((a, b) => a + b, 0);
  const lines = Object.keys(bag).map(
    (id) =>
      items.find((p) => p.id === id) || {
        id,
        title: t("Снят с продажи", "Сатылымнан алынды"),
        price: 0,
        stock: 0,
      },
  );
  function qty(id, n) {
    const copy = { ...bag };
    if (n > 0) copy[id] = n;
    else delete copy[id];
    save(copy);
  }
  function quantity(p, compact = false) {
    const n = bag[p.id] || 0;
    const addLabel = n
      ? t("Увеличить количество", "Санын көбейту")
      : t("В корзину", "Себетке");
    return (
      <div className={n ? "quantity selected" : "quantity"}>
        {n > 0 && (
          <>
            <button
              aria-label={
                t("Уменьшить количество", "Санын азайту") + " · " + title(p)
              }
              onClick={() => qty(p.id, n - 1)}
            >
              <Minus size={18} />
            </button>
            <output aria-label={t("В корзине", "Себетте")}>{n}</output>
          </>
        )}
        <button
          className={n || compact ? "increase" : "solid"}
          disabled={n >= p.stock}
          aria-label={addLabel + " · " + title(p)}
          onClick={() => qty(p.id, n + 1)}
        >
          {n || compact ? (
            <Plus size={18} />
          ) : (
            <>
              {p.stock ? addLabel : t("Нет в наличии", "Жоқ")}{" "}
              <ShoppingBag size={19} />
            </>
          )}
        </button>
      </div>
    );
  }
  const fav = (p) => (
    <button
      className="fav"
      aria-label={t("Избранное", "Таңдаулы")}
      aria-pressed={likes.includes(p.id)}
      onClick={() =>
        like(
          likes.includes(p.id)
            ? likes.filter((id) => id !== p.id)
            : [...likes, p.id],
        )
      }
    >
      <Heart fill={likes.includes(p.id) ? "currentColor" : "none"} />
    </button>
  );
  const buy = (p) => quantity(p);
  const cat = cats.find((c) => "category/" + c.slug === page),
    home = page === "home",
    saved = page === "likes",
    collection = page === "collection";
  const grid = home || saved || collection || page === "catalog" || cat;
  const filtered = items.filter(
    (p) =>
      (!cat || cat.id === p.category_id) &&
      (!saved || likes.includes(p.id)) &&
      (!collection || index(p) >= 0) &&
      (!max || Number(p.price) <= Number(max)) &&
      (title(p) + " " + p.title)
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );
  const rank = (p) => {
    const n = index(p);
    if (n < 0) return p.seller_id === seller ? 4 : 100;
    return n < 4 ? n : n + 1;
  };
  filtered.sort((a, b) =>
    sort === "new"
      ? Date.parse(b.created_at) - Date.parse(a.created_at)
      : sort === "default"
        ? rank(a) - rank(b)
        : (a.price - b.price) * (sort === "asc" ? 1 : -1),
  );
  const product = items.find((p) => page === "item/" + p.id),
    edit = mine.find((p) => page === "edit/" + p.id);
  const catalog = t("Каталог", "Каталог"),
    all = t("Все товары", "Барлық тауарлар"),
    wish = t("Избранное", "Таңдаулы"),
    cart = t("Корзина", "Себет"),
    buyer = t("Стать покупателем", "Сатып алушы болу"),
    sell = t("Стать продавцом", "Сатушы болу"),
    myOrders = t("Мои заказы", "Тапсырыстарым");
  function enter(r) {
    switchTo(r);
    go(r);
  }
  const roles = (
    <>
      <button onClick={() => enter("seller")}>{sell}</button>
      <i />
      <button onClick={() => enter("buyer")}>{buyer}</button>
    </>
  );
  const nav = cats.map((c) => (
    <button
      key={c.id}
      aria-current={page === "category/" + c.slug ? "page" : undefined}
      onClick={() => go("category/" + c.slug)}
    >
      {category(c)}
    </button>
  ));
  const empty = (msg) => (
    <div className="empty">
      <p>{msg}</p>
      <button className="solid" onClick={() => go("catalog")}>
        {all} <ArrowUpRight />
      </button>
    </div>
  );
  return (
    <>
      <header>
        <div className="top">
          <div>{roles}</div>
          <div>
            <MapPin size={16} />
            <label>
              {city}
              <ChevronDown size={14} />
              <select
                aria-label="Город"
                value={city}
                onChange={(e) => move(e.target.value)}
              >
                {[
                  "Алматы",
                  "Астана",
                  "Шымкент",
                  "Караганда",
                  "Актобе",
                  "Атырау",
                  "Павлодар",
                  "Семей",
                  "Тараз",
                  "Актау",
                  "Костанай",
                  "Орал",
                ].map((x) => (
                  <option key={x}>{x}</option>
                ))}
              </select>
            </label>
            <i />
            <label>
              {kz ? "KZ" : "RU"}
              <ChevronDown size={14} />
              <select
                aria-label="Язык"
                value={kz ? "KZ" : "RU"}
                onChange={(e) => {
                  localStorage.lang = e.target.value;
                  location.reload();
                }}
              >
                <option>RU</option>
                <option>KZ</option>
              </select>
            </label>
          </div>
        </div>
        <button className="logo" onClick={() => go("home")}>
          SÁLEM
        </button>
        <div className="bar">
          <button
            className="menu"
            aria-expanded={menu === "catalog"}
            onClick={() => toggle(menu === "catalog" ? "" : "catalog")}
          >
            {menu === "catalog" ? <X /> : <Menu />}
            {catalog}
          </button>
          <form
            className="search"
            onSubmit={(e) => {
              e.preventDefault();
              toggle("");
              if (page !== "catalog") location.hash = "catalog";
            }}
          >
            <button aria-label="Поиск">
              <Search />
            </button>
            <input
              type="search"
              placeholder={t("Поиск товаров", "Тауар іздеу")}
              value={query}
              onChange={(e) => {
                search(e.target.value);
                toggle("");
                if (page !== "catalog") {
                  price("");
                  location.hash = "catalog";
                }
              }}
            />
          </form>
          <div className="icons">
            <button aria-label={wish} onClick={() => go("likes")}>
              <Heart />
              {!!likes.length && <b>{likes.length}</b>}
            </button>
            <button aria-label={cart} onClick={() => go("cart")}>
              <ShoppingBag />
              {!!count && <b>{count}</b>}
            </button>
            <button
              aria-label="Профиль"
              aria-expanded={menu === "profile"}
              onClick={() => toggle(menu === "profile" ? "" : "profile")}
            >
              <UserRound />
            </button>
          </div>
          {menu && (
            <div className={"drop " + menu}>
              {menu === "catalog" ? (
                <>
                  <button onClick={() => go("catalog")}>{all}</button>
                  {nav}
                </>
              ) : (
                <>
                  <button onClick={() => go(role)}>
                    {role === "seller"
                      ? t("Магазин", "Дүкен")
                      : t("Личный кабинет", "Жеке кабинет")}
                  </button>
                  <button onClick={() => go("orders")}>{myOrders}</button>
                  {roles}
                </>
              )}
            </div>
          )}
        </div>
        <nav>{nav}</nav>
      </header>
      {notice && (
        <aside role="status" onClick={() => tell("")}>
          {notice} <X size={18} />
        </aside>
      )}
      {home && (
        <section className="hero">
          <h1>
            {t("Новая", "Жаңа")}
            <br />
            {t("коллекция", "топтама")}
          </h1>
          <button className="solid" onClick={() => go("collection")}>
            {t("Смотреть", "Көру")} <ArrowUpRight />
          </button>
        </section>
      )}
      <main>
        {grid ? (
          <>
            <div className="row">
              <h2>
                {home
                  ? t("Популярные товары", "Танымал тауарлар")
                  : saved
                    ? wish
                    : collection
                      ? t("Новая коллекция", "Жаңа топтама")
                      : cat
                        ? category(cat)
                        : all}
              </h2>
              {!home && (
                <div className="filters">
                  <input
                    aria-label="Максимальная цена"
                    type="number"
                    min="0"
                    placeholder={t("Цена до ₸", "Бағасы ₸ дейін")}
                    value={max}
                    onChange={(e) => price(e.target.value)}
                  />
                  <select
                    aria-label="Сортировка"
                    value={sort}
                    onChange={(e) => order(e.target.value)}
                  >
                    <option value="default">
                      {t("Рекомендуем", "Ұсыныстар")}
                    </option>
                    <option value="new">
                      {t("Сначала новые", "Алдымен жаңа")}
                    </option>
                    <option value="asc">
                      {t("Сначала дешевле", "Алдымен арзан")}
                    </option>
                    <option value="desc">
                      {t("Сначала дороже", "Алдымен қымбат")}
                    </option>
                  </select>
                </div>
              )}
            </div>
            <div className="cards">
              {filtered.map((p) => (
                <article key={p.id}>
                  <button className="open" onClick={() => go("item/" + p.id)}>
                    <Picture p={p} />
                    {index(p) >= 0 && index(p) < 8 && <small>NEW</small>}
                    <strong>{title(p)}</strong>
                  </button>
                  {fav(p)}
                  <div className="price-row">
                    <b>{money(p.price)}</b>
                    {quantity(p, true)}
                  </div>
                  <Stock product={p} />
                </article>
              ))}
            </div>
            {!products
              ? "…"
              : !filtered.length &&
                empty(
                  saved && !likes.length
                    ? t("В избранном пока пусто", "Таңдаулы бос")
                    : t("Товары не найдены", "Тауар табылмады"),
                )}
          </>
        ) : page === "buyer" ? (
          <>
            <h2>{t("Кабинет покупателя", "Сатып алушы кабинеті")}</h2>
            <div className="grid">
              {[
                ["catalog", all, <Store />],
                ["likes", wish, <Heart />],
                ["cart", cart, <ShoppingBag />],
                ["orders", myOrders, <Package />],
              ].map(([path, label, icon]) => (
                <button key={path} onClick={() => go(path)}>
                  {icon}
                  {label}
                  <ArrowUpRight />
                </button>
              ))}
            </div>
          </>
        ) : page === "metrics" ? (
          <Metrics />
        ) : page === "seller" ? (
          <>
            <div className="row">
              <h2>{t("Мой магазин", "Менің дүкенім")}</h2>
              <button className="solid" onClick={() => go("new")}>
                <Plus />
                {t("Добавить товар", "Тауар қосу")}
              </button>
            </div>
            <p>
              {["active", "pending_moderation", "rejected"]
                .map(
                  (s) =>
                    status(s) +
                    " · " +
                    mine.filter((p) => p.status === s).length,
                )
                .join("   /   ")}
            </p>
            {mine
              .filter((p) => p.status !== "archived")
              .map((p) => (
                <div className="line" key={p.id}>
                  <Picture p={p} />
                  <div>
                    <strong>{p.title}</strong>
                    {status(p.status)} · {p.stock} шт. · {money(p.price)}
                  </div>
                  <button onClick={() => go("edit/" + p.id)}>
                    {t("Изменить", "Өзгерту")}
                  </button>
                  <button
                    disabled={busy}
                    onClick={() => {
                      if (
                        confirm(
                          t(
                            "Убрать товар из продажи?",
                            "Сатылымнан алу керек пе?",
                          ),
                        )
                      )
                        run(() =>
                          api(
                            "catalog/products/" + p.id,
                            undefined,
                            "DELETE",
                            seller,
                          ),
                        );
                    }}
                  >
                    <Trash2 />
                    {t("В архив", "Мұрағатқа")}
                  </button>
                </div>
              ))}
          </>
        ) : page === "new" || edit ? (
          <Editor key={page} {...{ edit, run, go, busy, cats }} />
        ) : page === "cart" ? (
          <>
            <h2>{cart}</h2>
            {!count
              ? empty(t("Корзина пуста", "Себет бос"))
              : products && (
                  <>
                    {lines.map((p) => (
                      <div className="line" key={p.id}>
                        <Picture p={p} />
                        <div>
                          <strong>{title(p)}</strong>
                          {money(p.price)}
                          <Stock product={p} />
                        </div>
                        {quantity(p)}
                        <button
                          aria-label="Удалить"
                          onClick={() => qty(p.id, 0)}
                        >
                          <Trash2 />
                        </button>
                      </div>
                    ))}
                    <form
                      className="panel"
                      onSubmit={(e) => {
                        e.preventDefault();
                        const address = e.target.address.value.trim();
                        if (!address) return;
                        run(async () => {
                          const o = await api("orders/orders", {
                            items: lines.map((p) => ({
                              product_id: p.id,
                              quantity: bag[p.id],
                            })),
                          });
                          save({});
                          sessionStorage[o.id] = city + ", " + address;
                          go("orders");
                        });
                      }}
                    >
                      <h3>
                        {t("Итого", "Барлығы")} ·{" "}
                        {money(
                          lines.reduce((s, p) => s + p.price * bag[p.id], 0),
                        )}
                      </h3>
                      <label>
                        {t("Адрес доставки", "Жеткізу мекенжайы")} · {city}
                        <input
                          required
                          name="address"
                          pattern=".*\S.*"
                          placeholder={t(
                            "Улица, дом, квартира",
                            "Көше, үй, пәтер",
                          )}
                        />
                      </label>
                      <small>
                        {t(
                          "Демо. Адрес хранится в этой вкладке. Оплата без списания денег.",
                          "Демо. Мекенжай осы бетте сақталады. Ақша алынбайды.",
                        )}
                      </small>
                      <button
                        className="solid"
                        disabled={
                          busy || lines.some((p) => bag[p.id] > p.stock)
                        }
                      >
                        {t("Оформить заказ", "Тапсырыс беру")}
                      </button>
                    </form>
                  </>
                )}
          </>
        ) : page === "orders" ? (
          <>
            <h2>{myOrders}</h2>
            {!orders.length ? (
              empty(t("Заказов пока нет", "Тапсырыс жоқ"))
            ) : (
              <p>
                {t(
                  "Демо · Оплата и доставка имитируются",
                  "Демо · Төлем және жеткізу үлгісі",
                )}
              </p>
            )}
            {orders.map((o) => (
              <section key={o.id} className="order">
                <div className="row">
                  <h3>
                    № {o.id.slice(0, 8)} · {status(o.status)}
                  </h3>
                  <b>{money(o.total_amount)}</b>
                </div>
                {sessionStorage[o.id]}
                {o.items.map((i) => (
                  <p key={i.product_id}>
                    <button
                      disabled={!items.some((p) => p.id === i.product_id)}
                      onClick={() => go("item/" + i.product_id)}
                    >
                      {i.title} × {i.quantity}{" "}
                      {o.status === "delivered" &&
                        t(" · Оставить отзыв", " · Пікір жазу")}
                    </button>
                  </p>
                ))}
                <div className="filters">
                  {[
                    next[o.status],
                    ["created", "paid"].includes(o.status) && [
                      "cancelled",
                      "Отменить",
                    ],
                  ]
                    .filter(Boolean)
                    .map(([s, label]) => (
                      <button
                        className={s === "cancelled" ? "" : "solid"}
                        key={s}
                        disabled={busy}
                        onClick={() =>
                          run(() =>
                            api(
                              "orders/orders/" + o.id + "/status",
                              { status: s },
                              "PATCH",
                            ),
                          )
                        }
                      >
                        {t(
                          label,
                          {
                            paid: "Төлеу",
                            shipped: "Жіберу",
                            delivered: "Алдым",
                            cancelled: "Бас тарту",
                          }[s],
                        )}
                      </button>
                    ))}
                </div>
              </section>
            ))}
          </>
        ) : product ? (
          <Detail
            key={product.id}
            p={product}
            {...{ run, busy, orders, go, buy, fav, version }}
          />
        ) : !products || (!cats.length && page.startsWith("category/")) ? (
          "…"
        ) : (
          empty(t("Товар недоступен", "Тауар табылмады"))
        )}
      </main>
      <footer>
        <button onClick={() => go("home")}>SÁLEM</button>
        <button onClick={() => go("metrics")}>
          {t("Метрики", "Метрикалар")}
        </button>
      </footer>
    </>
  );
}
export default App;
function Detail({ p, run, busy, orders, go, buy, fav, version }) {
  const [reviews, set] = useState(null),
    [error, fail] = useState("");
  const path = "reviews/products/" + p.id;
  useEffect(() => {
    let live = true;
    Promise.all([list(path + "/reviews"), api(path + "/rating")])
      .then(([rows, rating]) => {
        if (live) set({ rows, rating });
      })
      .catch((e) => {
        if (live) fail(e.message);
      });
    return () => {
      live = false;
    };
  }, [path, version]);
  const delivered = orders.find(
    (o) =>
      o.status === "delivered" && o.items.some((i) => i.product_id === p.id),
  );
  return (
    <>
      <button onClick={() => go("catalog")}>
        <ArrowLeft />
        Каталог
      </button>
      <section className="detail">
        <Picture p={p} />
        <div>
          <h2>{title(p)}</h2>
          <h3>{money(p.price)}</h3>
          <p>{p.description}</p>
          <Stock product={p} />
          <div className="filters">
            {buy(p)}
            {fav(p)}
            <button onClick={() => go("cart")}>
              {t("Корзина", "Себет")} ↗
            </button>
          </div>
          <hr />
          <h3>
            {t("Отзывы", "Пікірлер")}{" "}
            {reviews?.rating.count
              ? " · ★ " +
                reviews.rating.average +
                " (" +
                reviews.rating.count +
                ")"
              : ""}
          </h3>
          {reviews
            ? reviews.rows.map((r) => (
                <p key={r.id}>
                  {"★".repeat(r.rating)}{" "}
                  {r.verified_purchase &&
                    t(" · Покупка подтверждена", " · Сатып алу расталды")}
                  <br />
                  {r.text}
                </p>
              ))
            : error || "…"}
          {reviews && !reviews.rows.some((r) => r.author_id === user) && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                const f = e.target;
                run(async () => {
                  await api(path + "/reviews", {
                    rating: Number(f.rating.value),
                    text: f.text.value,
                    order_id: delivered?.id,
                  });
                  f.reset();
                });
              }}
            >
              <select name="rating" aria-label="Оценка">
                {[5, 4, 3, 2, 1].map((n) => (
                  <option value={n} key={n}>
                    {"★".repeat(n)}
                  </option>
                ))}
              </select>
              <textarea
                required
                name="text"
                maxLength="5000"
                placeholder={t("Ваш отзыв", "Пікіріңіз")}
              />
              <button disabled={busy} className="solid">
                {t("Оставить отзыв", "Пікір жазу")}
              </button>
            </form>
          )}
        </div>
      </section>
    </>
  );
}
function Editor({ edit, run, go, busy, cats }) {
  const photo = edit?.status !== "active";
  async function submit(form) {
    const { file, stock, ...fields } = Object.fromEntries(new FormData(form));
    if (
      file &&
      (file.size > 10485760 ||
        !["image/png", "image/jpeg", "image/webp"].includes(file.type))
    )
      throw Error("PNG, JPEG, WebP · до 10 МБ");
    const root = "catalog/products";
    const product = await api(
      root + (edit ? "/" + edit.id : ""),
      { ...fields, stock: Number(stock) },
      edit ? "PUT" : "POST",
      seller,
    );
    if (file) {
      const path = root + "/" + product.id;
      try {
        for (const image of product.images)
          if (image.moderation_status !== "approved")
            await api(
              path + "/images/" + image.id,
              undefined,
              "DELETE",
              seller,
            );
        const url = await api(
          path + "/upload-url",
          { content_type: file.type },
          "POST",
          seller,
        );
        await api(path + "/publish", {}, "POST", seller);
        const response = await fetch(url.upload_url, {
          method: "PUT",
          headers: url.headers,
          body: file,
        });
        if (!response.ok) throw Error("Фото · " + response.status);
      } catch (e) {
        go("seller");
        throw e;
      }
    }
    go("seller");
  }
  return (
    <>
      <button onClick={() => go("seller")}>
        <ArrowLeft />
        {t("Мой магазин", "Менің дүкенім")}
      </button>
      <form
        className="editor"
        onSubmit={(e) => {
          e.preventDefault();
          run(() => submit(e.target));
        }}
      >
        <h2>
          {edit
            ? t("Изменить товар", "Өзгерту")
            : t("Новый товар", "Жаңа тауар")}
        </h2>
        <label>
          {t("Название", "Атауы")}
          <input
            required
            name="title"
            maxLength={200}
            defaultValue={edit?.title}
          />
        </label>
        <label>
          {t("Категория", "Санат")}
          <select
            name="category_id"
            required
            defaultValue={edit?.category_id || ""}
          >
            <option value="" disabled>
              —
            </option>
            {cats.map((c) => (
              <option key={c.id} value={c.id}>
                {category(c)}
              </option>
            ))}
          </select>
        </label>
        <div className="filters">
          <label>
            {t("Цена", "Баға")} · ₸
            <input
              required
              name="price"
              type="number"
              min="0"
              step=".01"
              defaultValue={edit?.price}
            />
          </label>
          <label>
            {t("В наличии", "Саны")}
            <input
              required
              name="stock"
              type="number"
              min="0"
              max="1000000"
              defaultValue={edit?.stock ?? 1}
            />
          </label>
        </div>
        <label>
          {t("Описание", "Сипаттама")}
          <textarea
            maxLength={10000}
            name="description"
            defaultValue={edit?.description}
          />
        </label>
        {photo && (
          <label>
            Фото · PNG, JPEG, WebP · ≤ 10 МБ
            <input
              required
              name="file"
              type="file"
              accept="image/png,image/jpeg,image/webp"
            />
          </label>
        )}
        <button disabled={busy} className="solid">
          {photo
            ? t("Отправить на проверку", "Тексеруге жіберу")
            : t("Сохранить", "Сақтау")}
        </button>
      </form>
    </>
  );
}
