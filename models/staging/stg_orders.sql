-- try_cast keeps dbt running if amount arrives as text instead of a number.
-- That is exactly why a plain dbt build stays green when the source breaks.
select
    order_id,
    customer_id,
    ordered_at,
    cast(ordered_at as date) as order_date,
    try_cast(amount as double) as amount,
    status
from {{ source('raw', 'orders') }}
