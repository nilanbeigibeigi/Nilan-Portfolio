# PriceCheck: your real grocery inflation

**Live:** https://nilanbeigibeigi.github.io/Nilan-Portfolio/pricecheck/ · English + فارسی · works offline · installable on your phone

The news says food inflation is about 2%. The cost of a Persian-kitchen basket in British Columbia (rice, chicken, yogurt, cucumbers, lentils, pita…) rose **6.3%** from October 2025 to October 2026, which is **3.3× the official rate**. Official numbers are averages of everyone. PriceCheck shows *yours*.

## What it does
1. **Your basket:** pick a preset (Student, Family of 4, Persian kitchen, Vegetarian) or tap the items you buy each month, from 59 items in 11 regions.
2. **Your inflation:** the same basket priced this month vs 12 months earlier, compared with the official CPI *Food purchased from stores* for the same month and province.
3. **What's pushing it up:** each item's dollar change in your monthly cost.
4. **Swaps that save:** the same food in a cheaper form, priced per kg at today's averages. For example, half your beef stewing cuts → chicken drumsticks.
5. **Price movers:** the biggest 12-month rises and falls in your province.
6. **Next 12 months:** your yearly cost under the published 2027 outlook (*Canada's Food Price Report 2027*: +1.5% to +3.5%) and at your own pace.
7. **Share:** the link carries your basket, so there are no accounts and no server.

## Data (all real, all public)
| What | Source |
|---|---|
| Prices | Statistics Canada, Table 18-10-0245-01, *Monthly average retail prices for selected products* |
| Official rate | Statistics Canada, Table 18-10-0004-01, *Consumer Price Index, monthly, not seasonally adjusted* |
| 2027 outlook | Canada's Food Price Report 2027, Dec 2026 (as reported by CBC News) |

Statistics Canada Open Licence. No company data is used.

## Architecture
```
StatCan WDS API ──► pipeline/fetch_statcan.py ──► pipeline/validate.py ──► data/prices.json ──► static web app (PWA)
                     (stdlib only, retries,        (gaps, zero prices,       (~270 KB, 16k prices)   engine.js = pure math
                      batched 100 series/call)      2× jumps, CPI present)                          app.js   = UI, EN/FA, RTL
        ▲
        └── GitHub Actions, monthly cron (ci/pricecheck-refresh.yml)
```
* `web/engine.js`: pure, tested functions: personal rate, official rate, history, drivers, swaps, movers, forecast, URL encoding.
* `sw.js`: the app shell is cache-first and the price data is network-first, so it still works offline on the last data it saw.
* There is no framework and no build step. It's one HTML page plus two JS files.

## Run it
```bash
python pipeline/fetch_statcan.py   # pull the newest StatCan data (needs internet)
python pipeline/validate.py        # data checks
python -m pytest -q tests          # 6 pipeline tests
node tests/engine.test.js          # 13 engine tests (hand-built + real data)
python -m http.server              # open http://localhost:8000
```
To turn on monthly auto-refresh, copy `ci/pricecheck-refresh.yml` to `.github/workflows/` at the repo root.

## Honest limits
* Prices are **province-wide averages**, not prices at a particular store. Sales, brands and loyalty points change your real receipt.
* Your rate only counts items priced in both months. Provinces with no price for an item fall back to the Canada average, and the app says so.
* Swaps keep the same weight. That's conservative for things like dry lentils, which go much further once cooked, and it doesn't claim the two foods are nutritionally identical.

Built by Nilan Beigi.
