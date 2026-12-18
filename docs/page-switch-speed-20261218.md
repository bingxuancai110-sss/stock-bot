# Faster page switching (2026-12-18)

Production logs (Render, 2026-12-18 01:13–01:22 UTC) showed three causes of slow or "loads twice" navigation.

1. **主動ETF reloaded the whole page every time.** PR 302 bumped `active-etf.css` to `etf-visual-37`, but the ETF fragment's layout guard still expected `etf-visual-36`, so every in-app switch to ETF fetched the fragment, then did a full `location.replace` (logs: fragment=1 then fragment=0 for every visit). The version now lives in `asset_versions.py` and both places read it.
2. **選股 always opened as a full document** (4.3–5.0 s server time each visit; the fragment itself takes ~5 ms). The only thing the full document added was the workbench stylesheet. That stylesheet is now also served at `/assets/workbench-route.css?v=<hash>` and linked on every page with `media="not all"`; the router switches it on for `/web/workbench` and waits for it before inserting the fragment. Direct loads still use the inline copy, so the cascade order is unchanged.
3. **Every /web request paid ~1.2 s before the page code ran**: `_enforce_web_maintenance` and the feature gate each ran an uncached query against the remote database (~0.6 s per round trip, including the idle-connection probe). Both results are now reused for 15 s in-process and cleared immediately when an admin changes them. Failed maintenance reads are not cached.

Also: when the server rejects background preloads with 429 (memory guard), the browser stops preloading for 2 minutes instead of trying every tab in turn.

Not changed: the remote database round-trip itself (~0.5 s per query from Render Ohio). That is a hosting/region decision.

Checked locally with Postgres + Chromium (iPhone 13 emulation): positions → 選股 → 排行榜 → 選股 → 比較 → 主動ETF all stay in the same document; 選股 via in-app switch renders pixel-identical to the full-document version. `pytest tests` (excluding browser): same 21 pre-existing failures before and after.
