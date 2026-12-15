-- Margin of each product's CURRENT supplier, per scenario, plus the cheapest alternative.
with cur as (select * from {{ ref('fct_landed_cost') }} where is_current),
best as (
    select scenario, sku, offer_id as cheapest_offer, supplier as cheapest_supplier, landed_total as cheapest_landed
    from (select *, row_number() over (partition by scenario, sku order by landed_total) as rn from {{ ref('fct_landed_cost') }})
    where rn = 1
)
select
    cur.scenario, cur.scenario_label, cur.sku, cur.product_name, cur.supplier, cur.origin,
    cur.landed_total, cur.shelf_price,
    (cur.shelf_price - cur.landed_total) / cur.shelf_price                    as margin,
    case
        when (cur.shelf_price - cur.landed_total) / cur.shelf_price < 0                        then 'losing'
        when (cur.shelf_price - cur.landed_total) / cur.shelf_price < cur.target_margin - 0.08 then 'thin'
        when (cur.shelf_price - cur.landed_total) / cur.shelf_price < cur.target_margin        then 'watch'
        else 'healthy'
    end                                                                        as status,
    round(cur.landed_total / (1 - cur.target_margin), 2)                       as price_for_target,
    round((cur.shelf_price - cur.landed_total) * cur.units_per_year, 2)        as yearly_gross_profit,
    best.cheapest_offer, best.cheapest_supplier, best.cheapest_landed,
    round((cur.landed_total - best.cheapest_landed) / cur.landed_total, 4)     as saving_if_cheapest
from cur join best using (scenario, sku)
