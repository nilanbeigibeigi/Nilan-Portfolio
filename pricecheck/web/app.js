/* PriceCheck UI. Data: data/prices.json (Statistics Canada), refreshed monthly by pipeline/fetch_statcan.py */
(function () {
  "use strict";
  const E = window.PCEngine;
  const $ = (s) => document.querySelector(s);

  const GEO_FA = { "Canada": "کانادا (میانگین)", "Newfoundland and Labrador": "نیوفاندلند و لابرادور", "Prince Edward Island": "جزیره پرنس ادوارد", "Nova Scotia": "نوا اسکوشیا", "New Brunswick": "نیوبرانزویک", "Quebec": "کبک", "Ontario": "انتاریو", "Manitoba": "منیتوبا", "Saskatchewan": "ساسکاچوان", "Alberta": "آلبرتا", "British Columbia": "بریتیش کلمبیا" };
  const GEO_SHORT = { "Canada": "CA", "Newfoundland and Labrador": "NL", "Prince Edward Island": "PE", "Nova Scotia": "NS", "New Brunswick": "NB", "Quebec": "QC", "Ontario": "ON", "Manitoba": "MB", "Saskatchewan": "SK", "Alberta": "AB", "British Columbia": "BC" };

  const T = {
    en: {
      h1: "What's <em>your</em> grocery inflation?",
      lede: "The official number is an average of everyone. Tap what you actually buy and real Statistics Canada prices show what your basket costs now vs a year ago, what's pushing it up, and where to save.",
      basket: "Your monthly basket", basketSub: "How many of each do you buy in a month? Start from a preset, then adjust.",
      search: "Search items…", perMonth: "/mo",
      presets: { student: "Student", family: "Family of 4", persian: "Persian kitchen", veggie: "Vegetarian", clear: "Clear" },
      cats: { all: "All", mine: "In my basket", protein: "Protein", dairy: "Dairy & eggs", fruit: "Fruit", veg: "Vegetables", grain: "Bread & grains", pantry: "Pantry", baby: "Baby", home: "Home care" },
      rcHead: (g, m) => `Your basket · ${g} · ${m}`,
      yourRate: "your grocery inflation (12 months)",
      official: (g, r) => `Official food-from-stores inflation, ${g}: <b>${r}</b>`,
      monthNow: "Monthly cost now", monthThen: (m) => `Same basket, ${m}`, extraMonth: "Extra per month", extraYear: "Extra per year",
      faster: (x) => `Your prices are rising <b>${x}× faster</b> than the official rate. Averages hide this.`,
      slower: "Your basket is rising slower than the official rate. Nice choices.",
      similar: "Your basket is close to the official rate.",
      falling: "Falling", rising: "Rising",
      cheaper: "Your basket got cheaper than a year ago.",
      items: (n) => `${n} items priced`,
      fallback: "Some items use the Canada average (no provincial price).",
      empty: "Add a few items to see your number.",
      histT: "Your basket over two years", histS: "Same items, same amounts, priced every month.",
      driveT: "What's pushing it up", driveS: "Change in your monthly cost vs a year ago, by item.",
      swapT: "Swaps that save", swapS: "Same food, cheaper form. Savings use today's average prices, same weight.",
      swapLine: (s, f, t) => `Swap ${s} of your ${f} for ${t}`,
      perKg: (a, b) => `${a}/kg → ${b}/kg`,
      noSwaps: "No obvious swaps for this basket. It's already lean.",
      saveTotal: "Possible savings", perYear: "/yr",
      mvT: (g) => `Prices right now in ${g}`, mvS: "Biggest 12-month moves across all tracked items.",
      fcT: "Next 12 months", fcS: (o) => `Using the published outlook (${o.label}: +${o.low}% to +${o.high}%) and your own pace.`,
      fcNow: "Your year at today's prices", fcRange: "Outlook range", fcPace: "If your items keep this pace",
      shareT: "Share or save", shareS: "The link holds your basket, so anyone can open the same result. Nothing is stored on a server.",
      copyLink: "Copy link", copyText: "Copy summary", install: "Install app", copied: "Copied", seeResult: "See result",
      summary: (r, o, g, now, yr, url) => `My grocery inflation is ${r} vs the official ${o} in ${g}. My basket costs ${now}/month, about ${yr} more per year. Check yours: ${url}`,
      howT: "How it works & honest limits",
      how: [
        "Prices: Statistics Canada Table 18-10-0245-01, monthly average retail prices for selected products, by province. Official rate: Table 18-10-0004-01, CPI “Food purchased from stores”, same month and province.",
        "Your rate = (your basket at this month's prices ÷ the same basket a year earlier) − 1. Only items with a price in both months count.",
        "These are province-wide averages, not prices at a specific store. Sales, brands and loyalty points will make your receipt different.",
        "Provinces without a price for an item fall back to the Canada average.",
        "Data refreshes monthly with an automated pipeline. Your basket stays in your browser and in the link; nothing is sent anywhere.",
      ],
      foot: (m, gen) => `Data through ${m} · refreshed ${gen} · Source: Statistics Canada, Open Licence · Built by Nilan Beigi`,
      bar: (n) => `vs ${n} official`,
    },
    fa: {
      h1: "تورم خرید <em>شما</em> چقدر است؟",
      lede: "عدد رسمی تورم میانگین همه است. چیزهایی که واقعاً می‌خرید را انتخاب کنید؛ قیمت‌های واقعی آمار کانادا نشان می‌دهد سبد شما الان چقدر از پارسال گران‌تر شده، چه چیزی آن را بالا برده و کجا می‌توانید صرفه‌جویی کنید.",
      basket: "سبد ماهانه شما", basketSub: "از هر کدام در ماه چند تا می‌خرید؟ با یک نمونه شروع کنید و بعد تغییر دهید.",
      search: "جستجوی کالا…", perMonth: "/ماه",
      presets: { student: "دانشجو", family: "خانواده ۴ نفره", persian: "آشپزخانه ایرانی", veggie: "گیاه‌خوار", clear: "پاک کردن" },
      cats: { all: "همه", mine: "در سبد من", protein: "پروتئین", dairy: "لبنیات و تخم‌مرغ", fruit: "میوه", veg: "سبزیجات", grain: "نان و غلات", pantry: "خواربار", baby: "نوزاد", home: "بهداشتی" },
      rcHead: (g, m) => `سبد شما · ${g} · ${m}`,
      yourRate: "تورم خرید شما (۱۲ ماه)",
      official: (g, r) => `تورم رسمی مواد غذایی فروشگاهی، ${g}: <b>${r}</b>`,
      monthNow: "هزینه ماهانه الان", monthThen: (m) => `همین سبد در ${m}`, extraMonth: "اضافه در ماه", extraYear: "اضافه در سال",
      faster: (x) => `قیمت‌های شما <b>${x} برابر سریع‌تر</b> از نرخ رسمی بالا رفته. میانگین‌ها این را پنهان می‌کنند.`,
      slower: "سبد شما کندتر از نرخ رسمی گران شده. انتخاب‌های خوبی دارید.",
      similar: "سبد شما نزدیک به نرخ رسمی است.",
      falling: "ارزان‌شده", rising: "گران‌شده",
      cheaper: "سبد شما از پارسال ارزان‌تر شده.",
      items: (n) => `${n} کالا قیمت‌گذاری شد`,
      fallback: "برای بعضی کالاها قیمت استانی نیست و میانگین کانادا استفاده شده.",
      empty: "چند کالا اضافه کنید تا عدد شما را ببینید.",
      histT: "سبد شما در دو سال گذشته", histS: "همان کالاها با همان مقدار، قیمت‌گذاری در هر ماه.",
      driveT: "چه چیزی سبد را گران کرده", driveS: "تغییر هزینه ماهانه هر کالا نسبت به پارسال.",
      swapT: "جایگزین‌های ارزان‌تر", swapS: "همان غذا، شکل ارزان‌تر. صرفه‌جویی با میانگین قیمت امروز و همان وزن حساب شده.",
      swapLine: (s, f, t) => `${s} از ${f} را با ${t} عوض کنید`,
      perKg: (a, b) => `${a} در کیلو ← ${b} در کیلو`,
      noSwaps: "برای این سبد جایگزین واضحی نیست؛ همین الان هم اقتصادی است.",
      saveTotal: "صرفه‌جویی ممکن", perYear: "/سال",
      mvT: (g) => `قیمت‌ها همین الان در ${g}`, mvS: "بیشترین تغییر ۱۲ ماهه بین همه کالاها.",
      fcT: "۱۲ ماه آینده", fcS: (o) => `بر اساس پیش‌بینی منتشرشده (گزارش قیمت غذای کانادا ۲۰۲۷: ‎+${o.low}٪ تا ‎+${o.high}٪) و روند خود شما.`,
      fcNow: "یک سال با قیمت امروز", fcRange: "بازه پیش‌بینی", fcPace: "اگر همین روند ادامه پیدا کند",
      shareT: "اشتراک یا ذخیره", shareS: "لینک سبد شما را در خودش دارد؛ هر کس بازش کند همین نتیجه را می‌بیند. چیزی روی سرور ذخیره نمی‌شود.",
      copyLink: "کپی لینک", copyText: "کپی خلاصه", install: "نصب برنامه", copied: "کپی شد", seeResult: "دیدن نتیجه",
      summary: (r, o, g, now, yr, url) => `تورم خرید من ${r} است، در حالی که نرخ رسمی در ${g} ${o} است. سبد من ماهی ${now} هزینه دارد، یعنی حدود ${yr} بیشتر در سال. مال خودت را ببین: ${url}`,
      howT: "روش کار و محدودیت‌ها",
      how: [
        "قیمت‌ها: آمار کانادا، جدول 18-10-0245-01 (میانگین ماهانه قیمت خرده‌فروشی به تفکیک استان). نرخ رسمی: جدول 18-10-0004-01، شاخص «مواد غذایی خریداری‌شده از فروشگاه» در همان ماه و استان.",
        "نرخ شما = (سبد شما با قیمت این ماه ÷ همان سبد یک سال قبل) − ۱. فقط کالاهایی که در هر دو ماه قیمت دارند حساب می‌شوند.",
        "این‌ها میانگین استانی هستند، نه قیمت یک فروشگاه خاص. حراج، برند و امتیاز وفاداری رسید شما را متفاوت می‌کند.",
        "اگر استانی برای کالایی قیمت نداشته باشد، میانگین کانادا استفاده می‌شود.",
        "داده‌ها هر ماه با یک پایپ‌لاین خودکار به‌روز می‌شوند. سبد شما فقط در مرورگر و لینک خودتان می‌ماند.",
      ],
      foot: (m, gen) => `داده تا ${m} · به‌روزرسانی ${gen} · منبع: آمار کانادا، مجوز باز · ساخته نیلان بیگی`,
      bar: (n) => `در برابر ${n} رسمی`,
    },
  };

  const CAT_ORDER = ["all", "mine", "protein", "dairy", "fruit", "veg", "grain", "pantry", "baby", "home"];
  const store = {
    get(k, d) { try { const v = localStorage.getItem("pc:" + k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem("pc:" + k, JSON.stringify(v)); } catch (e) { /* private mode */ } },
  };

  const params = new URLSearchParams(location.search);
  const S = {
    data: null,
    lang: params.get("lang") || store.get("lang", (navigator.language || "").startsWith("fa") ? "fa" : "en"),
    geo: params.get("geo") || store.get("geo", "British Columbia"),
    basket: params.has("b") ? E.decode(params.get("b")) : store.get("basket", null),
    preset: params.has("b") ? null : store.get("preset", "family"),
    cat: "mine", q: "",
  };
  if (!S.basket) S.basket = Object.assign({}, E.PRESETS[S.preset || "family"]);

  // ---------- formatting ----------
  const loc = () => (S.lang === "fa" ? "fa-IR" : "en-CA");
  const tt = () => T[S.lang];
  function num(x, d) { return new Intl.NumberFormat(loc(), { minimumFractionDigits: d, maximumFractionDigits: d }).format(x); }
  function money(x, d) { d = d == null ? 2 : d; const s = num(Math.abs(x), d); return (x < 0 ? "−" : "") + (S.lang === "fa" ? s + " $" : "$" + s); }
  function signed(x, d) { return (x > 0 ? "+" : x < 0 ? "−" : "") + money(Math.abs(x), d).replace("−", ""); }
  function pctS(x) { if (x == null) return "—"; const s = num(Math.abs(x), 1) + (S.lang === "fa" ? "٪" : "%"); return (x > 0 ? "+" : x < 0 ? "−" : "") + s; }
  function monthL(m, short) {
    const [y, mo] = m.split("-").map(Number);
    return new Intl.DateTimeFormat(S.lang === "fa" ? "fa-IR-u-ca-gregory" : "en-CA", { month: short ? "short" : "long", year: "numeric", timeZone: "UTC" }).format(new Date(Date.UTC(y, mo - 1, 15)));
  }
  const geoL = (g) => (S.lang === "fa" ? GEO_FA[g] || g : g);
  const name = (o) => (S.lang === "fa" ? o.fa || o.fa : o.en);
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  function itemLabel(it) { return esc(S.lang === "fa" ? it.fa : it.en) + " <span class=\"note\">(" + esc(it.size) + ")</span>"; }

  // ---------- static text ----------
  function applyLang() {
    const d = document.documentElement;
    d.lang = S.lang; d.dir = S.lang === "fa" ? "rtl" : "ltr";
    $("#lang").textContent = S.lang === "fa" ? "English" : "فارسی";
    document.querySelectorAll("[data-i]").forEach((el) => {
      const v = tt()[el.dataset.i];
      if (typeof v === "string") el.innerHTML = v;
    });
    $("#q").placeholder = tt().search;
    const sel = $("#geo"); sel.innerHTML = "";
    S.data.geos.forEach((g) => { const o = document.createElement("option"); o.value = g; o.textContent = geoL(g); if (g === S.geo) o.selected = true; sel.appendChild(o); });
    $("#how").innerHTML = tt().how.map((h) => `<li>${esc(h)}</li>`).join("");
    renderPresets(); renderTabs();
  }

  function renderPresets() {
    const p = tt().presets;
    $("#presets").innerHTML = Object.keys(p).map((k) => `<button class="chip" type="button" data-p="${k}" aria-pressed="${S.preset === k}">${esc(p[k])}</button>`).join("");
  }
  function renderTabs() {
    const c = tt().cats;
    $("#tabs").innerHTML = CAT_ORDER.map((k) => `<button class="tab" role="tab" type="button" data-c="${k}" aria-selected="${S.cat === k}">${esc(c[k])}${k === "mine" ? " (" + num(Object.keys(E.cleanBasket(S.data, S.basket)).length, 0) + ")" : ""}</button>`).join("");
  }

  // ---------- item list ----------
  function renderItems() {
    const m = S.data.latest, prev = E.shiftMonth(m, -12);
    const q = S.q.trim().toLowerCase();
    const rows = S.data.items.filter((it) => {
      if (S.cat === "mine" && !S.basket[it.id]) return false;
      if (S.cat !== "all" && S.cat !== "mine" && it.cat !== S.cat) return false;
      if (q && !(it.en.toLowerCase().includes(q) || it.fa.includes(q))) return false;
      return true;
    });
    if (!rows.length) { $("#items").innerHTML = `<li class="empty">${esc(tt().empty)}</li>`; return; }
    $("#items").innerHTML = rows.map((it) => {
      const p = E.price(S.data, it.id, S.geo, m), pp = E.price(S.data, it.id, S.geo, prev);
      const ch = p != null && pp != null ? Math.round((p / pp - 1) * 1000) / 10 : null;
      const cls = ch == null || Math.abs(ch) < 0.5 ? "b-0" : ch > 0 ? "b-up" : "b-dn";
      const qn = S.basket[it.id] || 0;
      return `<li class="row${qn ? " on" : ""}" data-id="${it.id}">
        <div><div class="nm">${esc(name(it))}</div><div class="meta"><span>${esc(it.size)}</span><span class="badge ${cls}" title="12-month change">${pctS(ch)}</span></div></div>
        <div class="pr">${p == null ? "—" : money(p)}</div>
        <div><div class="step"><button type="button" data-d="-1" aria-label="less ${esc(it.en)}">−</button><output>${num(qn, qn % 1 ? 1 : 0)}</output><button type="button" data-d="1" aria-label="more ${esc(it.en)}">+</button></div><div class="per">${esc(tt().perMonth)}</div></div>
      </li>`;
    }).join("");
  }

  // ---------- results ----------
  function renderAll() {
    renderItems(); renderTabs();
    const d = S.data, m = d.latest, t = tt();
    const p = E.personal(d, S.basket, S.geo, m);
    const off = E.official(d, S.geo, m, "food_store");
    const hasItems = p.rows.length > 0;
    const fallback = Object.keys(E.cleanBasket(d, S.basket)).some((id) => E.usesFallback(d, id, S.geo));

    // receipt
    let verdict = "";
    if (hasItems && p.rate != null && off != null) {
      if (p.rate < 0) verdict = t.cheaper;
      else if (off > 0 && p.rate > off * 1.3 && p.rate - off >= 0.7) verdict = t.faster(num(p.rate / off, 1));
      else if (p.rate < off - 0.7) verdict = t.slower;
      else verdict = t.similar;
    }
    $("#receipt").innerHTML = hasItems ? `
      <div class="rc-h">${esc(t.rcHead(geoL(S.geo), monthL(m, true)))}</div>
      <div class="big ${p.rate > 0 ? "up" : "dn"}">${pctS(p.rate)}</div>
      <div class="cap">${esc(t.yourRate)}</div>
      <div class="vs">${t.official(esc(geoL(S.geo)), pctS(off))}</div>
      <div class="ln"><span>${esc(t.monthNow)}</span><span>${money(p.now)}</span></div>
      <div class="ln"><span>${esc(t.monthThen(monthL(p.prev, true)))}</span><span>${money(p.then)}</span></div>
      <div class="dash"></div>
      <div class="ln tot"><span>${esc(t.extraMonth)}</span><span>${signed(p.delta)}</span></div>
      <div class="ln tot"><span>${esc(t.extraYear)}</span><span>${signed(p.yearly, 0)}</span></div>
      <p class="verdict">${verdict}</p>
      <div class="rc-f">${esc(t.items(num(p.rows.length, 0)))}${fallback ? "<br>" + esc(t.fallback) : ""}</div>`
      : `<div class="empty">${esc(t.empty)}</div>`;
    $("#barV").textContent = hasItems ? pctS(p.rate) : "—";
    $("#barS").textContent = hasItems ? t.bar(pctS(off)) + " · " + money(p.now, 0) + t.perMonth : t.empty;

    $("#results").style.display = hasItems ? "" : "none";
    if (!hasItems) { $("#foot").textContent = t.foot(monthL(m), d.generated.slice(0, 10)); return; }

    renderChart(E.history(d, S.basket, S.geo));

    // drivers
    const top = p.rows.filter((r) => Math.abs(r.delta) >= 0.01).slice(0, 7);
    const neg = p.rows.filter((r) => r.delta < 0).slice(-2).reverse();
    const shown = top.concat(neg.filter((r) => !top.includes(r)));
    const mx = Math.max(...shown.map((r) => Math.abs(r.delta)), 0.01);
    $("#drivers").innerHTML = shown.map((r) => `<li><span class="lab" title="${esc(r.en)}">${esc(name(r))}</span><span class="tr"><span class="fl${r.delta < 0 ? " neg" : ""}" style="width:${Math.max(3, Math.abs(r.delta) / mx * 100)}%"></span></span><span class="v">${signed(r.delta)}</span></li>`).join("");

    // swaps
    const sw = E.swaps(d, S.basket, S.geo, m);
    const shareL = (s) => S.lang === "fa" ? (s === 1 ? "همه" : num(s * 100, 0) + "٪") : (s === 1 ? "all" : num(s * 100, 0) + "%");
    $("#swaps").innerHTML = sw.list.length ? sw.list.slice(0, 5).map((s) => `<div class="swap"><div><div class="s1">${esc(t.swapLine(shareL(s.share), S.lang === "fa" ? s.fromFa : s.fromEn, S.lang === "fa" ? s.toFa : s.toEn))}</div><div class="s2">${esc(t.perKg(money(s.perKgFrom), money(s.perKgTo)))}</div></div><div class="sv">${signed(-s.monthly).replace("−", "−")}${esc(t.perMonth)}</div></div>`).join("") +
      `<div class="tot-save"><span>${esc(t.saveTotal)}</span><b>${money(sw.yearly, 0)}${esc(t.perYear)}</b></div>` : `<p class="note">${esc(t.noSwaps)}</p>`;

    // movers
    $("#mvT").textContent = t.mvT(geoL(S.geo));
    const mv = E.movers(d, S.geo, m);
    const li = (r) => `<li><span>${esc(name(r))}</span><span class="badge ${r.yoy > 0 ? "b-up" : "b-dn"}">${pctS(r.yoy)}</span></li>`;
    $("#down").innerHTML = mv.down.slice(0, 6).map(li).join("");
    $("#up").innerHTML = mv.up.slice(0, 6).map(li).join("");

    // forecast
    const f = E.forecast(d, S.basket, S.geo, m);
    $("#fcS").textContent = t.fcS(f.outlook);
    $("#fc").innerHTML = `<div><small>${esc(t.fcNow)}</small><b>${money(f.yearNow, 0)}</b></div>
      <div><small>${esc(t.fcRange)}</small><b>${money(f.low, 0)}–${money(f.high, 0)}</b></div>
      <div><small>${esc(t.fcPace)} (${pctS(f.paceRate)})</small><b>${f.pace == null ? "—" : money(f.pace, 0)}</b></div>`;

    $("#foot").textContent = t.foot(monthL(m), d.generated.slice(0, 10));
    S.last = { p, off };
  }

  function renderChart(h) {
    const svg = $("#chart"), W = 800, H = 260, L = 56, R = 16, Tp = 14, B = 30;
    const vals = h.map((x) => x.total);
    let lo = Math.min(...vals), hi = Math.max(...vals);
    const padv = (hi - lo) * 0.15 || hi * 0.05 || 1; lo -= padv; hi += padv;
    const X = (i) => L + (i / (h.length - 1)) * (W - L - R);
    const Y = (v) => Tp + (1 - (v - lo) / (hi - lo)) * (H - Tp - B);
    const pts = h.map((x, i) => [X(i), Y(x.total)]);
    const line = pts.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join(" ");
    const area = line + ` L${X(h.length - 1)} ${H - B} L${L} ${H - B} Z`;
    const ticks = [0, 1, 2, 3].map((k) => lo + (hi - lo) * (k / 3));
    const xl = [0, 6, 12, 18, 24].filter((i) => i < h.length);
    svg.setAttribute("aria-label", `${tt().histT}: ${money(vals[0])} → ${money(vals[vals.length - 1])}`);
    svg.innerHTML = `
      <defs><linearGradient id="ga" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="var(--brand)" stop-opacity=".22"/><stop offset="1" stop-color="var(--brand)" stop-opacity="0"/></linearGradient></defs>
      ${ticks.map((v) => `<line x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--line)"/><text x="${L - 8}" y="${Y(v) + 4}" text-anchor="end">${money(v, 0)}</text>`).join("")}
      ${xl.map((i, j) => `<text x="${X(i)}" y="${H - 8}" text-anchor="${j === 0 ? "start" : i === h.length - 1 ? "end" : "middle"}">${esc(monthL(h[i].month, true))}</text>`).join("")}
      <line x1="${X(12)}" x2="${X(12)}" y1="${Tp}" y2="${H - B}" stroke="var(--accent)" stroke-dasharray="4 4"/>
      <path d="${area}" fill="url(#ga)"/>
      <path d="${line}" fill="none" stroke="var(--brand)" stroke-width="3" stroke-linejoin="round" stroke-linecap="round"/>
      <circle cx="${pts[pts.length - 1][0]}" cy="${pts[pts.length - 1][1]}" r="5" fill="var(--brand)"/>
      <circle id="dot" r="5" fill="var(--paper)" stroke="var(--brand)" stroke-width="2.5" opacity="0"/>`;
    const tip = $("#tip"), dot = svg.querySelector("#dot");
    svg.onpointermove = (ev) => {
      const r = svg.getBoundingClientRect();
      const x = ((ev.clientX - r.left) / r.width) * W;
      const i = Math.max(0, Math.min(h.length - 1, Math.round(((x - L) / (W - L - R)) * (h.length - 1))));
      dot.setAttribute("cx", pts[i][0]); dot.setAttribute("cy", pts[i][1]); dot.setAttribute("opacity", 1);
      tip.style.left = (pts[i][0] / W) * r.width + "px"; tip.style.top = (pts[i][1] / H) * r.height + "px";
      tip.textContent = monthL(h[i].month, true) + " · " + money(h[i].total); tip.style.opacity = 1;
    };
    svg.onpointerleave = () => { tip.style.opacity = 0; dot.setAttribute("opacity", 0); };
  }

  // ---------- state changes ----------
  function save() {
    store.set("basket", S.basket); store.set("preset", S.preset); store.set("geo", S.geo); store.set("lang", S.lang);
    const u = new URL(location.href);
    ["b", "geo", "lang"].forEach((k) => u.searchParams.delete(k));
    history.replaceState(null, "", u.pathname + u.hash);
  }
  function shareURL() {
    const u = new URL(location.href.split("?")[0]);
    u.searchParams.set("b", E.encode(E.cleanBasket(S.data, S.basket)));
    u.searchParams.set("geo", S.geo);
    if (S.lang === "fa") u.searchParams.set("lang", "fa");
    return u.toString();
  }
  function toast(msg) { const el = $("#toast"); el.textContent = msg; el.classList.add("show"); setTimeout(() => el.classList.remove("show"), 1600); }
  async function copy(text) {
    try { await navigator.clipboard.writeText(text); }
    catch (e) { const ta = document.createElement("textarea"); ta.value = text; document.body.appendChild(ta); ta.select(); try { document.execCommand("copy"); } catch (e2) { /* ignore */ } ta.remove(); }
    toast(tt().copied);
  }

  function bind() {
    $("#items").addEventListener("click", (e) => {
      const b = e.target.closest("button[data-d]"); if (!b) return;
      const id = b.closest(".row").dataset.id;
      const step = Number(b.dataset.d);
      const cur = S.basket[id] || 0;
      const next = Math.max(0, Math.round((cur + step) * 10) / 10);
      if (next) S.basket[id] = next; else delete S.basket[id];
      S.preset = null; renderPresets(); save(); renderAll();
    });
    $("#presets").addEventListener("click", (e) => {
      const b = e.target.closest("[data-p]"); if (!b) return;
      const k = b.dataset.p;
      S.basket = k === "clear" ? {} : Object.assign({}, E.PRESETS[k]);
      S.preset = k === "clear" ? null : k;
      S.cat = k === "clear" ? "all" : "mine";
      renderPresets(); save(); renderAll();
    });
    $("#tabs").addEventListener("click", (e) => { const b = e.target.closest("[data-c]"); if (!b) return; S.cat = b.dataset.c; renderAll(); });
    $("#q").addEventListener("input", (e) => { S.q = e.target.value; renderItems(); });
    $("#geo").addEventListener("change", (e) => { S.geo = e.target.value; save(); renderAll(); });
    $("#lang").addEventListener("click", () => { S.lang = S.lang === "fa" ? "en" : "fa"; save(); applyLang(); renderAll(); });
    $("#copyLink").addEventListener("click", () => copy(shareURL()));
    $("#copyText").addEventListener("click", () => {
      const l = S.last; if (!l) return;
      copy(tt().summary(pctS(l.p.rate), pctS(l.off), geoL(S.geo), money(l.p.now), money(l.p.yearly, 0), shareURL()));
    });
    $("#barBtn").addEventListener("click", () => $("#receipt").scrollIntoView({ behavior: "smooth", block: "start" }));
    let deferred = null;
    window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); deferred = e; $("#install").hidden = false; });
    $("#install").addEventListener("click", async () => { if (!deferred) return; deferred.prompt(); deferred = null; $("#install").hidden = true; });
  }

  async function init() {
    try {
      const r = await fetch("data/prices.json", { cache: "no-cache" });
      S.data = await r.json();
    } catch (e) {
      document.querySelector(".grid").innerHTML = '<div class="card pad">Could not load price data. Check your connection and reload.</div>';
      return;
    }
    if (!S.data.geos.includes(S.geo)) S.geo = "British Columbia";
    S.basket = E.cleanBasket(S.data, S.basket);
    if (!Object.keys(S.basket).length) S.cat = "all";
    applyLang(); bind(); renderAll(); save();
    if ("serviceWorker" in navigator && (location.protocol === "https:" || location.hostname === "localhost")) {
      navigator.serviceWorker.register("sw.js").catch(() => {});
    }
  }
  init();
})();
