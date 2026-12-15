-- Fails if the warehouse disagrees with the browser engine by more than 1 cent, or on status.
select m.scenario, m.sku, m.landed_total, r.landed_total as js_landed, m.status, r.status as js_status
from {{ ref('fct_product_margin') }} m
join {{ ref('js_engine_reference') }} r using (scenario, sku)
where abs(m.landed_total - r.landed_total) > 0.011 or m.status <> r.status
