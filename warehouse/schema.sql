-- Star schema for the Canadian Mortgage Renewal Shock warehouse.
-- dim_date holds only dates that actually occur in the source data
-- (BoC series are weekly/daily, StatCan series are monthly/quarterly),
-- rather than a full calendar spine.

DROP TABLE IF EXISTS fact_regional_risk_score;
DROP TABLE IF EXISTS fact_debt_service_forecast;
DROP TABLE IF EXISTS fact_rate_forecast;
DROP TABLE IF EXISTS fact_payment_shock;
DROP TABLE IF EXISTS fact_housing_price_index;
DROP TABLE IF EXISTS fact_mortgage_debt_outstanding;
DROP TABLE IF EXISTS fact_household_debt;
DROP TABLE IF EXISTS fact_mortgage_originations;
DROP TABLE IF EXISTS fact_rates;
DROP TABLE IF EXISTS dim_region;
DROP TABLE IF EXISTS dim_date;

CREATE TABLE dim_date (
    date_key    INTEGER PRIMARY KEY,   -- YYYYMMDD
    full_date   TEXT NOT NULL,          -- ISO date
    year        INTEGER NOT NULL,
    quarter     INTEGER NOT NULL,
    month       INTEGER NOT NULL
);

CREATE TABLE dim_region (
    region_key   INTEGER PRIMARY KEY,
    region_name  TEXT NOT NULL UNIQUE,
    region_type  TEXT NOT NULL          -- 'national' | 'province'
);

-- Bank of Canada interest rate series (policy rate, prime, mortgage rates)
CREATE TABLE fact_rates (
    date_key     INTEGER NOT NULL REFERENCES dim_date(date_key),
    series_code  TEXT NOT NULL,
    series_label TEXT NOT NULL,
    rate_pct     REAL NOT NULL,
    PRIMARY KEY (date_key, series_code)
);

-- StatCan 10-10-0006-02: mortgage funds advanced, by insurance/rate type
CREATE TABLE fact_mortgage_originations (
    date_key           INTEGER NOT NULL REFERENCES dim_date(date_key),
    insurance_type      TEXT NOT NULL,   -- 'insured' | 'uninsured'
    rate_type            TEXT NOT NULL,   -- 'variable' | 'fixed_lt1y' | 'fixed_1to3y' | 'fixed_3to5y' | 'fixed_5y_plus'
    funds_advanced_millions REAL,
    avg_interest_rate_pct   REAL,
    PRIMARY KEY (date_key, insurance_type, rate_type)
);

-- StatCan 11-10-0065-01: household debt service ratios
CREATE TABLE fact_household_debt (
    date_key            INTEGER NOT NULL REFERENCES dim_date(date_key),
    seasonal_adjustment  TEXT NOT NULL,
    metric                TEXT NOT NULL,   -- 'debt_service_ratio' | 'mortgage_debt_service_ratio'
    value_pct             REAL NOT NULL,
    PRIMARY KEY (date_key, seasonal_adjustment, metric)
);

-- StatCan 10-10-0134-01: total residential mortgage debt outstanding (national)
CREATE TABLE fact_mortgage_debt_outstanding (
    date_key         INTEGER NOT NULL REFERENCES dim_date(date_key),
    value_millions    REAL NOT NULL,
    PRIMARY KEY (date_key)
);

-- StatCan 18-10-0205-01: new housing price index, by province
CREATE TABLE fact_housing_price_index (
    date_key     INTEGER NOT NULL REFERENCES dim_date(date_key),
    region_key   INTEGER NOT NULL REFERENCES dim_region(region_key),
    index_type    TEXT NOT NULL,  -- 'total' | 'house' | 'land'
    index_value    REAL NOT NULL,
    PRIMARY KEY (date_key, region_key, index_type)
);

-- Derived: representative-mortgage payment shock at renewal (analysis/risk_score.py)
CREATE TABLE fact_payment_shock (
    date_key           INTEGER NOT NULL REFERENCES dim_date(date_key),
    origination_rate_pct REAL NOT NULL,
    renewal_rate_pct     REAL NOT NULL,
    origination_payment   REAL NOT NULL,
    renewal_payment        REAL NOT NULL,
    shock_pct                REAL NOT NULL,
    PRIMARY KEY (date_key)
);

-- Derived: forecasted mortgage/policy rates (analysis/forecast.py)
CREATE TABLE fact_rate_forecast (
    date_key     INTEGER NOT NULL REFERENCES dim_date(date_key),
    series_label TEXT NOT NULL,
    forecast_pct REAL NOT NULL,
    lower_pct     REAL,
    upper_pct      REAL,
    PRIMARY KEY (date_key, series_label)
);

-- Derived: forecasted household debt service ratio (analysis/forecast.py)
CREATE TABLE fact_debt_service_forecast (
    date_key      INTEGER NOT NULL REFERENCES dim_date(date_key),
    metric         TEXT NOT NULL,
    forecast_pct   REAL NOT NULL,
    lower_pct       REAL,
    upper_pct        REAL,
    PRIMARY KEY (date_key, metric)
);

-- Derived: composite renewal-risk score by province (analysis/risk_score.py)
CREATE TABLE fact_regional_risk_score (
    region_key                 INTEGER NOT NULL REFERENCES dim_region(region_key),
    price_growth_2020_2022_pct  REAL NOT NULL,
    latest_price_index           REAL NOT NULL,
    variable_share_pct            REAL NOT NULL,
    risk_score                     REAL NOT NULL,
    risk_rank                       INTEGER NOT NULL,
    PRIMARY KEY (region_key)
);
