-- One row per scenario: what it does to the whole business vs. today.
with m as (select * from {{ ref('fct_product_margin') }}),
today as (select sku, yearly_gross_profit as profit_today from m where scenario = 'today')
select
    m.scenario, any_value(m.scenario_label)                              as scenario_label,
    round(sum(m.yearly_gross_profit), 0)                                 as yearly_gross_profit,
    round(sum(m.yearly_gross_profit) - sum(t.profit_today), 0)           as change_vs_today,
    count(*) filter (where m.status <> 'healthy')                        as products_below_target,
    count(*) filter (where m.status = 'losing')                          as products_losing_money
from m join today t using (sku)
group by m.scenario
order by change_vs_today
