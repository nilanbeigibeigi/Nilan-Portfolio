-- Fails if any landed cost is zero or negative (bad input data).
select * from {{ ref('fct_landed_cost') }} where landed_total <= 0
