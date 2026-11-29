-- State-level indicators from FRED: one row per state per metric per
-- observation date, labeled from the state_fred_metrics seed. Each metric's
-- FRED ID pattern is expanded across the 51 states (e.g. {st}UR -> CAUR), so
-- series are matched by their exact ID, not parsed back out of it. Includes
-- one derived metric, the share of active listings with a price cut.

with observations as (

    select * from {{ ref('stg_fred__observations') }}

),

metrics as (

    select * from {{ ref('state_fred_metrics') }}

),

states as (

    select * from {{ ref('states') }}

),

-- The FRED series ID for every state x loaded metric
state_series as (

    select
        st.state_code,
        m.metric_code,
        replace(
            m.series_id_pattern,
            '{st}',
            case when st.state_code = 'DC' then coalesce(m.dc_series_code, 'DC') else st.state_code end
        ) as series_id
    from states as st
    cross join metrics as m
    where not m.is_derived

),

fred_values as (

    select
        ss.state_code,
        ss.metric_code,
        ss.series_id,
        o.observation_date,
        o.value
    from state_series as ss
    inner join observations as o
        on o.series_id = ss.series_id

),

-- Share of active listings with a price cut, from two Realtor.com counts
price_reduced_share as (

    select
        reduced.state_code,
        'price_reduced_share' as metric_code,
        cast(null as varchar) as series_id,
        reduced.observation_date,
        round(100 * reduced.value / active.value, 2) as value
    from fred_values as reduced
    inner join fred_values as active
        on active.state_code = reduced.state_code
        and active.observation_date = reduced.observation_date
        and active.metric_code = 'listings_active'
    where reduced.metric_code = 'listings_price_reduced'
        and active.value > 0

),

all_values as (

    select * from fred_values
    union all
    select * from price_reduced_share

)

select
    v.state_code,
    st.state_name,
    v.metric_code,
    v.series_id,
    m.report_section,
    m.section_name,
    m.metric_name,
    m.units,
    m.frequency,
    m.seasonal_adjustment,
    m.publisher,
    m.change_type,
    m.is_derived,
    m.display_order,
    v.observation_date,
    v.value
from all_values as v
inner join metrics as m
    on m.metric_code = v.metric_code
inner join states as st
    on st.state_code = v.state_code
