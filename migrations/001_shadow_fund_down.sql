-- Export these tables first if experiment history must be kept.
BEGIN;
DROP TABLE IF EXISTS shadow_cash_event, shadow_fill, shadow_decision, shadow_position_day,
  shadow_fund_day, shadow_batch, shadow_leader_day, shadow_episode, shadow_etf_event, shadow_signal_day;
COMMIT;
