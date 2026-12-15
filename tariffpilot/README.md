# TariffPilot

**Landed-cost and tariff-shock planner for small importers.**
Live demo: https://nilanbeigibeigi.github.io/Nilan-Portfolio/tariffpilot/

Canada–US trade talks have stalled, counter-tariffs keep changing, the Canadian dollar moves every day, and a new India–Canada trade deal is coming in 2027. Big importers have trade-compliance teams. A small importer has a spreadsheet and a guess.

TariffPilot answers four questions for every product:

1. **What does it really cost me to land this?** Product cost × live FX + freight + duty + extra tariffs + insurance + broker fee.
2. **What if…?** A 25% counter-tariff, CAD falling 7%, freight up 35%, or all three at once. See which products drop below your target margin or start losing money, and what the shelf price would need to be.
3. **Should I switch suppliers?** Every alternative is re-priced under the same scenario. A switch is only recommended if it saves ≥ 5% without adding too much supply risk, unless you're losing money, in which case it flags the riskier rescue option.
4. **What customs code is this?** Paste a supplier invoice. Each line gets a suggested HS code with the reasoning, for a conversation with a broker, not a ruling.

## Demo results (fictional importer, 13 products)

| Scenario | Gross profit / yr | vs. today | Below target | Losing money |
|---|---:|---:|---:|---:|
| Today | $359,330 | | 1 | 0 |
| India–Canada deal | $359,330 | $0 | 1 | 0 |
| Freight +35% | $342,495 | −$16,835 | 1 | 0 |
| CAD −7% | $323,925 | −$35,405 | 2 | 0 |
| 25% US counter-tariff | $298,880 | −$60,450 | 6 | 0 |
| All three | $242,550 | **−$116,780** | 6 | 1 |

One real insight: the India deal barely moves this catalog, because most staple foods (rice, tea, spices, nuts) already enter Canada duty-free. The deal matters more for processed foods like juice.

## Architecture

```
Browser demo (GitHub Pages)          AWS (Terraform)                          Analytics (dbt + DuckDB)
───────────────────────────          ───────────────────────────────          ───────────────────────────
engine.js  ← live Bank of Canada FX  EventBridge Scheduler: Mon 07:00 Pacific  seeds/ (catalog, FX, scenarios)
data.js    (fictional catalog)         → Lambda (Python 3.12, no deps)        → stg_offers
app.js     (UI)                          reads S3 catalog + scenario          → fct_landed_cost
                                         fetches Bank of Canada FX            → fct_product_margin
                                         writes S3 snapshot                   → scenario_impact
                                         → SNS email if margins break         tests: not-null, unique, accepted
                                                                              values, positive cost, matches JS
```

The same landed-cost formula is implemented three times (JavaScript, Python, SQL), and tests prove all three agree to the cent.

## Run it

```bash
# browser demo: open index.html, or
python -m http.server 8000

# JS engine tests (13)
node tests/engine.test.js

# Lambda: tests (match the JS engine on every scenario) + local dry run that prints the weekly email
python -m unittest discover -s aws/tests
python aws/lambda/handler.py

# dbt on DuckDB: 6 seeds, 4 models, 9 tests
pip install dbt-duckdb
cd dbt && dbt build --profiles-dir .

# deploy to AWS (ca-central-1 by default; a few cents a month)
cd aws/terraform
terraform init
terraform apply -var="alert_email=you@example.com"
```

## Files

| Path | What |
|---|---|
| `engine.js` | Landed cost, scenarios, supplier ranking, risk score, alerts, HS suggester |
| `data.js` | Fictional catalog (13 products, 22 supplier offers) + saved FX |
| `app.js`, `index.html` | Interface |
| `aws/lambda/` | `landed_cost.py` (pure math) + `handler.py` (S3 / Bank of Canada / SNS) |
| `aws/terraform/` | S3 (private, encrypted, 1-year snapshot expiry), Lambda, least-privilege IAM, EventBridge Scheduler, SNS |
| `dbt/` | DuckDB warehouse models and data tests |

## Honest limits

- Duty rates and prices are **illustrative**. Real rates depend on the exact 10-digit tariff item and the trade agreement used. Check the CBSA Customs Tariff or a licensed customs broker.
- HS suggestions are keyword rules with explanations, deliberately conservative: unknown items return no guess.
- GST is shown but not added to cost, because registered importers recover it.
- "Northbeam Pantry Imports Ltd." and every supplier are fictional. Exchange rates are real public data from the Bank of Canada Valet API.

Built by **Nilan Beigi** · JavaScript · Python · AWS (Lambda, S3, EventBridge, SNS) · Terraform · dbt · DuckDB
