-- One row per supplier offer, joined to its product and today's exchange rate.
select
    o.offer_id, o.sku, p.name as product_name, p.category, p.hs,
    o.supplier, o.origin, o.currency, o.unit_cost, o.duty_rate, o.freight_per_kg,
    o.brokerage_per_order, o.units_per_order, o.min_order_units, o.lead_days, o.route_risk, o.new_supplier,
    p.kg_per_unit, p.shelf_price, p.units_per_year,
    (o.offer_id = p.current_offer) as is_current,
    fx.cad_per_unit as fx_rate, fx.rate_date as fx_date
from {{ ref('offers') }} o
join {{ ref('products') }} p using (sku)
left join {{ ref('fx_rates') }} fx on fx.currency = o.currency
