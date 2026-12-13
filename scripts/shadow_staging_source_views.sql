-- Apply on the BOT source database after authorization for the restricted export.
-- Set this role's password in the database console. Store it in Render secret settings.
BEGIN;
CREATE SCHEMA IF NOT EXISTS shadow_staging;
REVOKE ALL ON SCHEMA shadow_staging FROM PUBLIC;
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='shadow_staging_reader') THEN
    CREATE ROLE shadow_staging_reader LOGIN NOINHERIT;
  END IF;
END
$$;
CREATE OR REPLACE VIEW shadow_staging.snapshot_feed AS
SELECT snapshot_key, data_date, computed_at, payload
FROM public.shared_data_snapshots
WHERE snapshot_key IN ('active_etf_dashboard_v1','active_etf_holdings_sync_status',
                       'etf_distribution_history','industry-map:official-roster:v1',
                       'official_daily_close_quotes:twse','official_daily_close_quotes:tpex')
   OR snapshot_key LIKE 'active_etf_holdings:%'
   OR snapshot_key LIKE 'active_etf_intelligence:v1:input:%'
   OR (snapshot_key LIKE 'industry-map:close:v1:%' AND data_date >= CURRENT_DATE - 95);
CREATE OR REPLACE VIEW shadow_staging.factor_feed AS
SELECT mode, snapshot_date, computed_at, rows_json
FROM public.screener_result_snapshots
WHERE mode='blackhorse';
REVOKE ALL ON shadow_staging.snapshot_feed, shadow_staging.factor_feed FROM PUBLIC;
GRANT USAGE ON SCHEMA shadow_staging TO shadow_staging_reader;
GRANT SELECT ON shadow_staging.snapshot_feed, shadow_staging.factor_feed TO shadow_staging_reader;
ALTER ROLE shadow_staging_reader SET default_transaction_read_only=on;
COMMIT;
