-- Every state x metric in the seeds must have a current value. Returns the
-- missing pairs, so the test fails if, for example, a FRED series was not
-- extracted or a series ID pattern is wrong for one state.

select
    st.state_code,
    m.metric_code
from {{ ref('states') }} as st
cross join {{ ref('state_fred_metrics') }} as m
left join {{ ref('state_indicators_current') }} as c
    on c.state_code = st.state_code
    and c.metric_code = m.metric_code
where c.metric_code is null
