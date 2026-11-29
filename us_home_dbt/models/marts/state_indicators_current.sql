-- Latest value of each state indicator and its change from the same month,
-- quarter, or year a year earlier. Year-over-year comparison is used because
-- the Realtor.com counts are not seasonally adjusted.

with indicators as (

    select * from {{ ref('fct_state_indicators') }}

),

latest as (

    select *
    from indicators
    qualify row_number() over (
        partition by state_code, metric_code
        order by observation_date desc
    ) = 1

)

select
    l.state_code,
    l.state_name,
    l.metric_code,
    l.series_id,
    l.report_section,
    l.section_name,
    l.metric_name,
    l.units,
    l.frequency,
    l.seasonal_adjustment,
    l.publisher,
    l.is_derived,
    l.display_order,
    l.observation_date as as_of,
    l.value,
    y.observation_date as compared_with_date,
    y.value as value_1y_ago,
    l.change_type,
    -- Counts and levels change in percent; rates and shares in percentage points
    case
        when l.change_type = 'pct' then round(100 * (l.value / y.value - 1), 2)
        when l.change_type = 'pts' then round(l.value - y.value, 2)
    end as change_1y
from latest as l
-- The same period a year earlier (FRED dates periods by their first day).
-- Usually an exact match. If that period was never published (BLS skipped
-- October 2025 during the government shutdown), the latest earlier value
-- within 3 months is used instead; compared_with_date shows which.
left join lateral (
    select y.observation_date, y.value
    from indicators as y
    where y.state_code = l.state_code
        and y.metric_code = l.metric_code
        and y.observation_date <= cast(l.observation_date - interval 1 year as date)
        and y.observation_date >= cast(l.observation_date - interval 15 month as date)
    order by y.observation_date desc
    limit 1
) as y on true
