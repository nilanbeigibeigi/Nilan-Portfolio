-- Landed cost per unit for every offer under every scenario.
-- Same formula as engine.js and aws/lambda/landed_cost.py.
with s as (select * from {{ ref('scenarios') }}),
x as (
    select
        s.scenario, s.label as scenario_label, s.target_margin, o.*,
        case when o.currency = 'CAD' then 1.0 else o.fx_rate * (1 + s.fx_shock_pct / 100.0) end as eff_fx,
        case when s.india_deal and o.origin = 'IN' then 0 else o.duty_rate end as eff_duty_rate,
        coalesce(st.surtax_pct, 0) / 100.0 as surtax_rate,
        s.freight_pct
    from {{ ref('stg_offers') }} o
    cross join s
    left join {{ ref('scenario_surtax') }} st on st.scenario = s.scenario and st.origin = o.origin
),
c as (
    select *,
        unit_cost * eff_fx as customs_value,
        freight_per_kg * kg_per_unit * (1 + freight_pct / 100.0) as freight
    from x
)
select
    scenario, scenario_label, target_margin, offer_id, sku, product_name, supplier, origin, is_current,
    shelf_price, units_per_year, lead_days,
    round(customs_value, 2)                          as customs_value,
    round(freight, 2)                                as freight,
    round(customs_value * eff_duty_rate, 2)          as duty,
    round(customs_value * surtax_rate, 2)            as surtax,
    round(customs_value * 0.005 + brokerage_per_order / units_per_order, 2) as insurance_and_broker,
    round(customs_value * (1 + eff_duty_rate + surtax_rate + 0.005) + freight + brokerage_per_order / units_per_order, 2) as landed_total
from c
