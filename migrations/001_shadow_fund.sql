BEGIN;
CREATE TABLE IF NOT EXISTS shadow_batch (
  day DATE PRIMARY KEY, version TEXT NOT NULL, status TEXT NOT NULL,
  source_hash TEXT, coverage JSONB NOT NULL, completed_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE IF NOT EXISTS shadow_signal_day (
  day DATE PRIMARY KEY, session_no INTEGER NOT NULL UNIQUE, ready BOOLEAN NOT NULL,
  source_hash TEXT NOT NULL, coverage JSONB NOT NULL, benchmark_relative DOUBLE PRECISION
);
CREATE TABLE IF NOT EXISTS shadow_etf_event (
  day DATE NOT NULL REFERENCES shadow_signal_day(day), symbol TEXT NOT NULL,
  etf TEXT NOT NULL, details JSONB NOT NULL, PRIMARY KEY (day, symbol, etf)
);
CREATE INDEX IF NOT EXISTS shadow_event_symbol_day ON shadow_etf_event(symbol, day DESC);
CREATE TABLE IF NOT EXISTS shadow_episode (
  day DATE NOT NULL REFERENCES shadow_signal_day(day), symbol TEXT NOT NULL,
  data JSONB NOT NULL, PRIMARY KEY (day, symbol)
);
CREATE INDEX IF NOT EXISTS shadow_episode_symbol_day ON shadow_episode(symbol, day DESC);
CREATE TABLE IF NOT EXISTS shadow_leader_day (
  day DATE NOT NULL REFERENCES shadow_signal_day(day), window_sessions INTEGER NOT NULL,
  etf TEXT NOT NULL, data JSONB NOT NULL, PRIMARY KEY (day, window_sessions, etf)
);
CREATE TABLE IF NOT EXISTS shadow_fund_day (
  day DATE NOT NULL REFERENCES shadow_batch(day), fund TEXT NOT NULL,
  state JSONB NOT NULL, summary JSONB NOT NULL, PRIMARY KEY (fund, day)
);
CREATE INDEX IF NOT EXISTS shadow_fund_day_date ON shadow_fund_day(day);
CREATE TABLE IF NOT EXISTS shadow_position_day (
  fund TEXT NOT NULL, day DATE NOT NULL, symbol TEXT NOT NULL, data JSONB NOT NULL,
  PRIMARY KEY (fund, day, symbol), FOREIGN KEY (fund, day) REFERENCES shadow_fund_day(fund, day)
);
CREATE TABLE IF NOT EXISTS shadow_decision (
  fund TEXT NOT NULL, day DATE NOT NULL, symbol TEXT NOT NULL, data JSONB NOT NULL,
  PRIMARY KEY (fund, day, symbol), FOREIGN KEY (fund, day) REFERENCES shadow_fund_day(fund, day)
);
CREATE INDEX IF NOT EXISTS shadow_decision_history ON shadow_decision(fund, symbol, day DESC);
CREATE TABLE IF NOT EXISTS shadow_fill (
  fund TEXT NOT NULL, day DATE NOT NULL, symbol TEXT NOT NULL, data JSONB NOT NULL,
  PRIMARY KEY (fund, day, symbol), FOREIGN KEY (fund, day) REFERENCES shadow_fund_day(fund, day)
);
CREATE TABLE IF NOT EXISTS shadow_cash_event (
  fund TEXT NOT NULL, day DATE NOT NULL, sequence INTEGER NOT NULL, data JSONB NOT NULL,
  PRIMARY KEY (fund, day, sequence), FOREIGN KEY (fund, day) REFERENCES shadow_fund_day(fund, day)
);

-- These tables are accessed by the BOT's PostgreSQL connection only.
DO $$
DECLARE
  ledger_table text;
  api_role text;
BEGIN
  FOREACH ledger_table IN ARRAY ARRAY[
    'shadow_batch', 'shadow_signal_day', 'shadow_etf_event', 'shadow_episode', 'shadow_leader_day',
    'shadow_fund_day', 'shadow_position_day', 'shadow_decision', 'shadow_fill', 'shadow_cash_event'
  ] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', ledger_table);
    EXECUTE format('REVOKE ALL ON TABLE %I FROM PUBLIC', ledger_table);
    FOR api_role IN
      SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated', 'service_role')
    LOOP
      EXECUTE format('REVOKE ALL ON TABLE %I FROM %I', ledger_table, api_role);
    END LOOP;
  END LOOP;
END $$;
COMMIT;
