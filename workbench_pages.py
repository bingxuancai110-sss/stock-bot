"""選股台頁面：黑馬、雷達、轉折、籌碼、ETF 與快照。"""
import caution
import html
import live_quotes
import price_limits
import re
import threading
import time
from datetime import datetime
from db_core import get_db_connection, release_db_connection
from etf_info import _load_etf_product_ranking_snapshot
from etf_rankings import ETF_CATEGORY_SCORE_WEIGHTS
from flask import redirect, request
from institutional_flows import (
    _get_turning_web_snapshot, _institutional_gap_note, _official_turnover_billion,
    _refresh_chips_if_behind, _start_turning_background_refresh, build_chips_payload,
)
from leaderboard_data import get_fast_rank_summary
from page_shell import fmt_pct, render_loading_shell, render_page, respond_page, wants_fragment
from pick_records import (
    RADAR_SCHEDULED_DEEP_SCAN_LIMIT, _load_persisted_screener_snapshot, _radar_rule_picks, evaluate_picks,
)
from positions_store import get_positions, merge_positions
from price_history import _workbench_number
from review_store import _workbench_json_response
from screener_engine import (
    RADAR_LIVE_SNAPSHOT_INTERVAL_SECONDS, RADAR_LIVE_SNAPSHOT_MAX_AGE_SECONDS, SCREENER_CACHE_SECONDS,
    _blackhorse_snapshot_due, _load_recent_live_radar_snapshot, _load_today_screener_score_changes,
    _screener_cache, _screener_recent_snapshot, _screener_refresh_status, _screener_snapshot_is_recent,
    _screener_snapshot_valid_for_today, _screener_source_date, _start_screener_background_refresh,
    compute_screener_rows,
)
from shell_styles import WORKBENCH_COMPACT_CSS, WORKBENCH_TOUCH_CSS
from stock_quotes import _fetch_twse_mis_quotes, get_industry_map, industry_name, stock_display_name
from trade_fees import is_etf
from tw_calendar import TW_TZ, _is_taiwan_intraday_window, taiwan_now
from user_accounts import inject_csrf_inputs, preserve_web_token
from watch_tags import _caution_flags
from web_app import app, web_login_required
from workbench_styles import WORKBENCH_V2_CSS
from world_quotes import fetch_quotes_bulk


# ── 濫用防護 ──
# 開放給不特定人使用後，沒有任何限制的話，一個人寫腳本狂打「黑馬」
# 就能把 Render 的運算額度與 Yahoo 的請求配額吃光，其他人全部受影響。
#
# 用記憶體計數而非資料庫：這只是擋住明顯的濫用，不需要跨重啟精準持久化，
# 而且每次請求都去查一次資料庫本身就是額外負擔。
# Render 重啟後計數歸零是可接受的——重啟不是常態。
_rate_buckets = {}

RATE_LIMITS = {
    # 動作類型: (時間窗秒數, 該窗內最多幾次)
    "heavy": (60, 6),     # 黑馬、雷達、選股台這類要掃上百檔的
    "normal": (60, 20),   # 一般查詢
}


def rate_limit_ok(key, kind="normal"):
    """
    回傳是否放行。超過就擋下，並回傳還要等幾秒。
    回傳 (是否放行, 還需等待秒數)
    """
    window, limit = RATE_LIMITS.get(kind, RATE_LIMITS["normal"])
    now = time.time()
    bucket = _rate_buckets.setdefault((key, kind), [])

    # 清掉時間窗外的紀錄。順便控制記憶體：只留窗內的時間戳
    bucket[:] = [t for t in bucket if now - t < window]
    if len(bucket) >= limit:
        return False, int(window - (now - bucket[0])) + 1
    bucket.append(now)

    # 定期清掉完全沒有活動的 key，避免長期累積
    if len(_rate_buckets) > 5000:
        for k in [k for k, v in _rate_buckets.items() if not v]:
            _rate_buckets.pop(k, None)
    return True, 0

CATEGORY_NOTE = {
    "電子": "成長型評分：營收年增 25＋估值(PEG) 25＋產業動能 20＋法人連續性 20＋籌碼技術 10。　",
    "傳產": "循環型評分：成長門檻放低(≥25% 即滿分)，估值改看股價淨值比與殖利率——"
            "景氣循環股在獲利高點時本益比最低，用 PE 判斷便宜容易買在最危險的位置。　",
    "金融": "不評分：金融股該看的 ROE、利差、逾放比在免費資料中沒有，"
            "硬給分數會讓人誤以為那個數字有意義，因此只列事實供判讀。　",
}


def _screener_building_fragment(mode, source_date=None):
    """無快照時的立即回應；只報告狀態與資料入口，不假造股票數字。"""
    label = "雷達" if mode == "radar" else "黑馬"
    date_text = str(source_date or "尚無")
    return f'''<section class="screener-fast-card" data-screener-pending="1">
  <div class="screener-fast-state"><span class="screener-fast-state-mark"></span><div>
    <b>{label}完整分析正在整理</b>
    <div class="screener-fast-note">目前沒有可使用的完整資料（最近資料日：{html.escape(date_text)}）。本頁已立即回應，系統每 5 秒自動檢查背景結果；完成後會自動載入真實排名。</div>
  </div></div>
  <div class="screener-fast-note">畫面會自動更新，稍等幾秒即可。</div>
  <p><a class="btn" href="?mode={html.escape(str(mode))}">重新整理查看結果</a></p>
</section>'''


def _render_radar_empty_state(diagnostics=None, skipped_liquidity=0,
                              filtered_out_count=0):
    """雷達零結果時顯示真實掃描漏斗，不用一句「沒有符合」帶過。"""
    d = diagnostics if isinstance(diagnostics, dict) else {}
    universe = int(d.get("universe_count") or 0)
    buy_count = int(d.get("institution_buy_count") or 0)
    quote_missing = int(d.get("quote_missing_count") or 0)
    pct_missing = int(d.get("spark_pct_missing_count") or 0)
    pct_below = int(d.get("spark_pct_below_threshold_count") or 0)
    spark_qualified = int(d.get("spark_qualified_count") or 0)
    deep_count = int(d.get("deep_candidate_count") or 0)
    price_missing = int(d.get("price_missing_count") or 0)
    daily_limit = int(d.get("daily_limit_rejected_count") or 0)
    liquidity = int(d.get("liquidity_rejected_count") or skipped_liquidity or 0)
    final_count = int(d.get("final_count") or 0)

    if filtered_out_count > 0:
        reason = (f"即時掃描原本有 {filtered_out_count} 檔，"
                  "但目前的突破／量能／連買或類股篩選把它們全部排除。")
    elif universe <= 0:
        reason = "目前沒有可用的四位數股票代號 universe，無法形成雷達候選。"
    elif buy_count <= 0:
        reason = (f"已掃 {universe} 檔，但法人資料中沒有買超標的；"
                  "雷達基本條件是法人買超且當日漲幅至少 1.5%。")
    elif spark_qualified <= 0:
        reason = (f"法人買超 {buy_count} 檔，但沒有標的同時達到即時漲幅至少 1.5%；"
                  f"{pct_below} 檔低於門檻，{pct_missing + quote_missing} 檔缺少即時漲幅／行情。")
    elif deep_count <= 0:
        reason = (f"有 {spark_qualified} 檔達到即時漲幅門檻，"
                  "但沒有進入技術資料補抓候選。")
    elif final_count <= 0:
        reason = (f"已取得 {deep_count} 檔候選的技術行情；"
                  f"{price_missing} 檔缺價格、{daily_limit} 檔超過單日漲跌幅範圍、"
                  f"{liquidity} 檔未過流動性門檻，因此沒有可列入結果。")
    else:
        reason = "目前篩選後沒有可列入雷達的標的。"

    stats = (f"全市場掃描 {universe} 檔 · 法人買超 {buy_count} 檔 · "
             f"即時漲幅≥1.5% {spark_qualified} 檔 · 技術候選 {deep_count} 檔 · "
             f"最終結果 {final_count} 檔")
    return f'''<div class="empty radar-empty-state">
  <b>本次即時掃描沒有可列入雷達的標的</b>
  <div class="radar-empty-funnel">{html.escape(stats)}</div>
  <p>{html.escape(reason)}</p>
  <span style="font-size:12.5px">雷達條件：法人買超、當日漲幅至少 1.5%，再檢查價格位階、量能與流動性；目前沒有把舊資料當成即時結果。</span>
</div>'''


def build_review_body():
    """
    選股成效頁：把過去推薦過的名單拿現價回頭比對。

    刻意把「不利的數字」擺在跟有利的一樣顯眼的位置：勝率不到五成就顯示不到五成，
    輸給大盤就明講輸多少。一個不敢驗證自己的選股工具，跟隨便給建議沒有差別。
    """
    blocks = []
    for mode, label, note in [
        ("blackhorse", "黑馬",
         "長線評分：營收成長＋估值＋產業動能＋法人連續性"),
        ("radar", "雷達",
         "短線型態：帶量突破、法人買超"),
        ("turning", "轉折",
         "法人方向轉變且已達確認門檻的標的"),
    ]:
        ev = evaluate_picks(mode)
        if not ev:
            blocks.append(f"""
<div class="section-head"><h2>{label}</h2>
  <span class="section-note">{note}</span></div>
<div class="empty">還沒有累積推薦紀錄。<br><br>
<span style="font-size:12.5px">每個交易日收盤後會存下當天的前 5 名，
最快 5 個交易日後就能看到第一組成效數字。</span></div>""")
            continue

        hz = ev["horizons"]
        if not hz:
            blocks.append(f"""
<div class="section-head"><h2>{label}</h2>
  <span class="section-note">{note}</span></div>
<div class="callout">已累積 {ev['total_picks']} 筆推薦，
但都還不滿 5 個交易日，尚無法計算報酬。<br>
<span style="font-size:12.5px;color:var(--ink-faint)">
只統計已經走完該天期的樣本——推薦才兩天就算進「5 日報酬」，
等於把還沒走完的區間混進來，數字會失真。</span></div>""")
            continue

        cards, rows_html = [], []
        for period in ("5–19 日", "20–59 日", "60 日以上"):
            s = hz.get(period)
            if not s:
                continue
            cls = "up" if s["avg"] >= 0 else "down"
            vs = ""
            if s["market"] is not None:
                diff = s["avg"] - s["market"]
                vs = (f'<div class="total-sub" style="color:var(--ink-faint)">'
                      f'大盤 {s["market"]:+.1f}%・'
                      f'{"贏" if diff >= 0 else "輸"} {abs(diff):.1f}%</div>')
            cards.append(f"""
  <div><div class="total-label">推薦後 {period}</div>
       <div class="total-value num {cls}">{s['avg']:+.1f}%</div>
       <div class="total-sub" style="color:var(--ink-faint)">
         中位 {s['median']:+.1f}%・勝率 {s['win_rate']:.0f}%・{s['n']} 筆</div>
       {vs}</div>""")

            b, bp = s["best"]
            w, wp = s["worst"]
            rows_html.append(f"""
<div class="row">
  <div><span class="name">{period}</span>
       <span class="code">最好 / 最差</span></div>
  <div class="price num">{s['n']} 筆</div>
  <div class="meta">
    <span><em>最好</em> {bp['name']}（{bp['code']}）
      <span class="num up">{b:+.1f}%</span></span>
    <span><em>最差</em> {wp['name']}（{wp['code']}）
      <span class="num down">{w:+.1f}%</span></span>
  </div>
</div>""")

            sample_rows = []
            for sample in s.get("samples") or []:
                sample_date = sample.get("date")
                if hasattr(sample_date, "strftime"):
                    sample_date = sample_date.strftime("%m/%d")
                else:
                    sample_date = str(sample_date or "—")
                sample_name = html.escape(str(sample.get("name") or sample.get("code") or "未知"))
                sample_code = html.escape(str(sample.get("code") or "—"))
                sample_rank = sample.get("rank")
                rank_text = f"推薦 #{sample_rank}" if sample_rank else ""
                sample_ret = sample.get("ret")
                sample_market = sample.get("market")
                sample_excess = sample.get("excess")
                ret_text = f"{float(sample_ret):+.1f}%" if sample_ret is not None else "—"
                market_text = f"{float(sample_market):+.1f}%" if sample_market is not None else "無大盤資料"
                excess_text = f"{float(sample_excess):+.1f}%" if sample_excess is not None else "無法比較"
                ret_cls = "up" if sample_ret is not None and sample_ret >= 0 else "down" if sample_ret is not None else "flat"
                market_cls = "up" if sample_market is not None and sample_market >= 0 else "down" if sample_market is not None else "flat"
                excess_cls = "up" if sample_excess is not None and sample_excess >= 0 else "down" if sample_excess is not None else "flat"
                sample_rows.append(f"""
<div class="review-sample">
  <div class="review-sample-title"><b>{html.escape(str(sample_date))}　{sample_name}（{sample_code}）</b>
    <small>{rank_text}</small></div>
  <div class="review-sample-metrics">
    <span>個股 <b class="num {ret_cls}">{ret_text}</b></span>
    <span>大盤 <b class="num {market_cls}">{market_text}</b></span>
    <span>超額 <b class="num {excess_cls}">{excess_text}</b></span>
  </div>
</div>""")
            if sample_rows:
                rows_html.append(f"""
<details class="review-details">
  <summary>查看全部 {len(sample_rows)} 筆樣本（含大盤比較）</summary>
  <div class="review-samples">{"".join(sample_rows)}</div>
</details>""")

        pending = (f"　另有 {ev['pending']} 筆推薦未滿 5 日，尚未計入"
                   if ev["pending"] else "")
        blocks.append(f"""
<div class="section-head"><h2>{label}</h2>
  <span class="section-note">{note}</span></div>
<div class="dist"><span class="dist-item">累計推薦
  <b>{ev['total_picks']}</b> 筆</span>
  <span class="dist-note">{pending}</span></div>
<div class="totals">{''.join(cards)}</div>
<div class="rows">{''.join(rows_html)}</div>""")

    return f"""
<div class="tabs">
  <a href="/web/screener?mode=blackhorse">黑馬</a>
  <a href="/web/screener?mode=radar">雷達</a>
  <a href="/web/chips">籌碼超人</a>
  <a href="/web/screener?mode=review" class="on">成效</a>
  <a href="/web/screener?mode=turning">轉折觀察</a>
</div>
<div class="mode-note">
  把過去推薦過的名單拿現價回頭比對，看這套評分實際上有沒有用。
  只統計已走完該天期的樣本，並附上同期大盤報酬做對照——
  多頭時什麼都在漲，沒有對照組的話「平均 +5%」看不出是選股有效還是市場好。
</div>
{''.join(blocks)}
<div class="callout" style="margin-top:24px">
  <b>怎麼看這些數字</b><br>
  <span style="font-size:12.5px;color:var(--ink-faint)">
  ・樣本數少於 30 筆時，平均值很容易被一兩檔極端值帶著跑，參考價值有限。<br>
  ・中位數比平均值抗極端值，兩者差距大就代表少數幾檔主導了整體結果。<br>
  ・真正該看的是「贏過大盤多少」，而不是絕對報酬。<br>
  ・這是回頭檢視，不是預測；過去有效不保證未來有效。</span>
</div>"""


def _latest_pick_history_rows(mode, limit=5):
    """選股冷啟動時只讀最近成功快照，明確標示資料日，不冒充即時結果。"""
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT pick_date, code, name, rank, score, price
            FROM pick_history
            WHERE mode = %s
            ORDER BY pick_date DESC, rank ASC
            LIMIT %s
            """,
            (str(mode).strip(), int(limit)),
        )
        rows = cur.fetchall()
        cur.close()
        return rows
    except Exception as exc:
        print(f"⚠️ 讀取最近選股快照失敗 {mode}: {exc}")
        return []
    finally:
        release_db_connection(conn)


def render_screener_fast_summary(mode):
    """選股台首屏：清楚標示這是前五名預覽，完整清單仍會自動載入。"""
    label = "雷達" if mode == "radar" else "黑馬"
    cached = _screener_cache.get(mode)
    cached_rows = []
    persisted = None
    radar_snapshot = None
    if mode == "radar":
        radar_snapshot = _load_recent_live_radar_snapshot(
            max_age_seconds=RADAR_LIVE_SNAPSHOT_MAX_AGE_SECONDS)
    if radar_snapshot:
        # 盤中快照即使 rows 為空也代表掃描已完成；不能因零結果回退舊歷史。
        persisted = radar_snapshot
    radar_live_preview = mode == "radar" and not radar_snapshot
    if radar_snapshot:
        cached_rows = list(radar_snapshot.get("rows") or [])[:5]
    elif not radar_live_preview:
        if cached and time.time() - cached.get("at", 0) < SCREENER_CACHE_SECONDS:
            cached_rows = list(cached.get("rows") or [])[:5]
        if not cached_rows:
            candidate = _load_persisted_screener_snapshot(mode)
            if candidate and _screener_snapshot_is_recent(candidate, 3):
                persisted = candidate
                cached_rows = list(candidate.get("rows") or [])[:5]

    rows = []
    if radar_live_preview:
        source_label = "即時全市場掃描啟動中"
        source_date = f"行情請求時間 {taiwan_now().strftime('%Y-%m-%d %H:%M:%S')}"
    elif cached_rows or persisted is not None:
        source_label = ("盤中定時快照" if radar_snapshot else
                        ("目前快取結果" if not persisted else
                         "最近一次完整資料"))
        source_date = (str(radar_snapshot.get("scan_finished_at") or
                           radar_snapshot.get("source_date") or "未標日期")
                       if radar_snapshot else
                       (str(cached.get("source_date") or "未標日期")
                        if not persisted else
                        str(persisted.get("source_date") or "未標日期")))
        for i, row in enumerate(cached_rows):
            rank = int(row.get("rank") or i + 1)
            name = html.escape(str(row.get("name") or row.get("code") or ""))
            code = html.escape(str(row.get("code") or ""))
            if mode != "radar":
                detail = f"分數 {row.get('score')}"
            else:
                detail = str(row.get("breakout") or "雷達訊號")
            rows.append(
                '<div class="position-fast-row"><div><b>#' + str(rank) + ' ' + name
                + ' <span class="code">' + code + '</span></b><small>'
                + html.escape(detail) + '</small></div></div>')
    elif not radar_live_preview:
        history = _latest_pick_history_rows(mode, limit=5)
        source_label = "最近成功資料"
        source_date = str(history[0][0]) if history else "尚無歷史資料"
        for i, (pick_date, code, name, rank, score, price) in enumerate(history):
            display_rank = int(rank or i + 1)
            display_name = html.escape(str(name or code or ""))
            display_code = html.escape(str(code or ""))
            detail = (f"分數 {score}" if score is not None and mode != "radar"
                      else "最近成功結果")
            rows.append(
                '<div class="position-fast-row"><div><b>#' + str(display_rank)
                + ' ' + display_name + ' <span class="code">' + display_code
                + '</span></b><small>' + html.escape(detail)
                + '</small></div></div>')

    if not rows:
        rows = ['<div class="position-fast-empty">目前沒有可先顯示的資料；完整選股分析仍在建立中。</div>']

    if radar_snapshot:
        state_title = "已顯示最近一次盤中雷達資料"
        state_note = (f"每 {RADAR_LIVE_SNAPSHOT_INTERVAL_SECONDS // 60} 分鐘自動更新；"
                      "本次點擊直接讀資料，不重新掃描全市場。")
        preview_title = "盤中資料前 5 名"
        preview_note = "下一輪排程完成後自動更新"
    elif radar_live_preview:
        state_title = "即時雷達全市場掃描中"
        state_note = "正在重新取得全市場最新行情與雷達訊號；完成後才列出本次結果。"
        preview_title = "即時掃描完成後顯示結果"
        preview_note = "不展示舊報酬率"
    else:
        state_title = f"完整{label}分析載入中"
        state_note = "目前先顯示前 5 名預覽；系統正在補上完整清單、評分、型態、篩選、排序與產業分布。"
        preview_title = "前 5 名預覽"
        preview_note = "不是完整選股結果"

    style = """<style>
.screener-fast-card{background:#fff;border:1px solid #E5E5EA;border-radius:12px;padding:16px;margin:12px 0;box-shadow:0 3px 14px rgba(35,39,35,.05)}
.screener-fast-card h2{margin:0 0 5px;font-size:20px}
.screener-fast-card .position-fast-row{display:flex;gap:10px;padding:11px 0;border-top:1px solid #eee}
.screener-fast-card .position-fast-row:first-of-type{border-top:0}
.screener-fast-card .position-fast-row b{display:block;font-size:15px}
.screener-fast-card .position-fast-row small{color:var(--ink-soft);font-size:12px}
.screener-fast-note{color:var(--ink-soft);font-size:12px;line-height:1.6}
.screener-fast-state{display:flex;gap:10px;align-items:flex-start;margin:14px 0;padding:12px;border-radius:9px;background:#F2F2F7;border-left:3px solid var(--brass)}
.screener-fast-state-mark{width:9px;height:9px;margin-top:5px;border-radius:50%;background:var(--brass);box-shadow:0 0 0 4px rgba(139,105,52,.12)}
.screener-fast-state b{display:block;color:var(--ink);font-size:14px}
.screener-fast-state span{display:block;margin-top:3px;color:var(--ink-soft);font-size:12px;line-height:1.6}
.screener-fast-preview{margin-top:16px;padding-top:12px;border-top:1px solid #E5E5EA}
.screener-fast-preview-title{display:flex;justify-content:space-between;gap:10px;align-items:baseline;margin-bottom:3px}
.screener-fast-preview-title b{font-size:14px;color:var(--ink)}
.screener-fast-preview-title span{font-size:11px;color:var(--ink-faint)}
.screener-fast-features{margin-top:14px;padding:11px 12px;background:#FFFFFF;border:1px dashed #d9d6ca;border-radius:8px;color:var(--ink-soft);font-size:12px;line-height:1.7}
.screener-fast-features b{display:block;color:var(--ink);font-size:12.5px;margin-bottom:3px}
.screener-fast-skeleton{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}
.screener-fast-skeleton span{height:20px;width:70px;border-radius:999px;background:#EFEFF4}
.screener-fast-empty{padding:10px 0;color:var(--ink-soft);line-height:1.6}

/* V268: mobile leaderboard/robot detail hardening based on iPhone screenshots. */
#app-page-content .rank-rows,
#app-page-content .rank-rows * {
  box-sizing:border-box !important;
  min-width:0 !important;
}
#app-page-content .rank-rows .rank-card,
#app-page-content .rank-rows .rank-card > *,
#app-page-content .rank-rows .rank-card .rank-detail,
#app-page-content .rank-rows .rank-card .rank-detail-body,
#app-page-content .rank-rows .rank-card .bot-hold-list,
#app-page-content .rank-rows .rank-card .bot-history-list {
  width:100% !important;
  max-width:100% !important;
  min-width:0 !important;
}
#app-page-content .rank-rows .rank-card .bot-hold {
  grid-template-columns:minmax(0,1fr) minmax(0,4.5rem) !important;
  grid-template-rows:auto auto auto auto !important;
  gap:4px 8px !important;
  padding:10px 0 !important;
  overflow:hidden !important;
}
#app-page-content .rank-rows .rank-card .bot-hold-name {
  grid-column:1 !important; grid-row:1 !important;
  white-space:normal !important; overflow-wrap:anywhere !important;
}
#app-page-content .rank-rows .rank-card .bot-hold-wt {
  grid-column:1 !important; grid-row:2 !important;
  text-align:left !important; white-space:normal !important;
}
#app-page-content .rank-rows .rank-card .bot-hold-pct {
  grid-column:2 !important; grid-row:1 / span 2 !important;
  justify-self:stretch !important; align-self:center !important;
  width:100% !important; max-width:100% !important; min-width:0 !important;
  padding:5px 4px !important; text-align:center !important;
  white-space:normal !important; overflow-wrap:anywhere !important;
  font-size:clamp(11px,3.1vw,14px) !important; line-height:1.2 !important;
}
#app-page-content .rank-rows .rank-card .bot-hold-bar { grid-column:1 / -1 !important; grid-row:3 !important; }
#app-page-content .rank-rows .rank-card .bot-hold-meta { grid-column:1 / -1 !important; grid-row:4 !important; white-space:normal !important; overflow-wrap:anywhere !important; }
#app-page-content .rank-rows .rank-card .bot-cash-row {
  grid-template-columns:minmax(0,1fr) minmax(0,4rem) !important;
}
#app-page-content .rank-rows .rank-card .bot-cash-wt { grid-column:2 !important; white-space:normal !important; }
#app-page-content .rank-rows .rank-card .bot-cash-note { grid-column:1 / -1 !important; }
#app-page-content .rank-rows .rank-card .bot-history-row {
  display:grid !important; grid-template-columns:minmax(0,1fr) !important;
  gap:5px !important; width:100% !important; max-width:100% !important;
  white-space:normal !important; overflow-wrap:anywhere !important;
}
#app-page-content .rank-rows .rank-card .bot-history-timeline-item {
  grid-template-columns:38px minmax(0,1fr) !important; column-gap:6px !important;
}
#app-page-content .rank-rows .rank-card .bot-history-timeline:before { left:39px !important; }
#app-page-content .rank-rows .rank-card .bot-history-dot { left:35px !important; }
#app-page-content .rank-rows .rank-card .bot-history-left,
#app-page-content .rank-rows .rank-card .bot-history-content { min-width:0 !important; max-width:100% !important; }
#app-page-content .rank-situation-grid { grid-template-columns:repeat(2,minmax(0,1fr)) !important; }
#app-page-content .rank-situation-item,
#app-page-content .rank-situation-item small,
#app-page-content .rank-situation-item b,
#app-page-content .rank-situation-item .rank-situation-sub {
  min-width:0 !important; max-width:100% !important;
  white-space:normal !important; overflow-wrap:anywhere !important;
}
@media(max-width:480px) {
  #app-page-content .rank-rows .rank-card { padding-left:10px !important; padding-right:10px !important; }
  #app-page-content .rank-rows .rank-card .bot-virtual-card { padding:10px !important; }
  #app-page-content .rank-situation-item b { font-size:clamp(17px,5vw,24px) !important; }
}
</style>"""
    return style + f"""<section class="screener-fast-card" aria-live="polite">
  <h2>{label}選股分析</h2>
  <div class="screener-fast-note">{source_label}・資料日：{html.escape(source_date)}</div>
  <div class="screener-fast-state">
    <span class="screener-fast-state-mark" aria-hidden="true"></span>
    <div><b>{state_title}</b>
      <span>{state_note}</span>
    </div>
  </div>
  <div class="screener-fast-preview">
    <div class="screener-fast-preview-title"><b>{preview_title}</b><span>{preview_note}</span></div>
    {''.join(rows)}
  </div>
  <div class="screener-fast-features">
    <b>完整選股頁稍後會顯示</b>
    完整清單 ・ 分數與資料完整度 ・ 黑馬／雷達條件 ・ 篩選與排序 ・ 產業分布
    <div class="screener-fast-skeleton" aria-hidden="true"><span></span><span></span><span></span><span></span></div>
  </div>
</section>"""


def render_turning_observation_web_body(result, status_note=None):
    """轉折觀察完整網頁：三狀態清單與每檔觸發依據。"""
    items = result.get("items") or []
    data_date = result.get("data_date") or "未標日期"
    prior_days = int(result.get("prior_days") or 5)
    esc = html.escape
    # 突破組：法人已轉向、而且價格同步站上新高。
    # 兩個獨立訊號同時出現，比單一訊號有意義，所以獨立列在最前面。
    # 挑出來的標的會從原本的狀態區移走，不重複顯示——
    # 同一檔出現兩次會讓人第二次看到時愣一下，而突破區的標題已經帶了狀態資訊。
    # 已失效的不納入：那是條件已被破壞的標的，就算價格突破也不該擺在最上面。
    breakout_items = [x for x in items
                      if str(x.get("breakout") or "").startswith("突破")
                      and x.get("state") in ("confirmed", "observing")]
    breakout_codes = {str(x.get("code")) for x in breakout_items}

    state_defs = (("confirmed", "✅ 已確認", "價格、量能與法人方向已有多項同步"),
                  ("observing", "👀 觀察中", "已出現部分改變，尚未達確認門檻"),
                  ("invalid", "⚠️ 已失效", "原本轉折條件被目前價格結構破壞"))
    sections = []
    for state, label, note in state_defs:
        state_items = [x for x in items
                       if x.get("state") == state
                       and str(x.get("code")) not in breakout_codes]

        def render_turning_row(item, rank):
            close = item.get("close")
            pct = item.get("pct")
            close_text = f"{float(close):,.2f}" if close is not None else "—"
            pct_text = f"{float(pct):+.2f}%" if pct is not None else "漲跌資料不足"
            state = str(item.get("state") or "observing")
            direction = str(item.get("direction") or "neutral")
            flow_key = str(item.get("direction_flow") or "")
            flow_label = str(item.get("direction_flow_label") or "")
            if flow_key not in {"sell_to_buy", "buy_to_sell", "buying_strength", "selling_strength"}:
                legacy_label = str(item.get("direction_label") or "")
                event_type_fallback = str(item.get("event_type") or "")
                if legacy_label == "賣轉買" or event_type_fallback == "賣轉買" or "轉買" in event_type_fallback:
                    flow_key, flow_label = "sell_to_buy", "賣轉買"
                elif legacy_label == "買轉賣" or event_type_fallback == "買轉賣" or "轉賣" in event_type_fallback:
                    flow_key, flow_label = "buy_to_sell", "買轉賣"
                elif direction == "up":
                    flow_key, flow_label = "buying_strength", "買方增強"
                elif direction == "down":
                    flow_key, flow_label = "selling_strength", "賣方增強"
                else:
                    flow_key, flow_label = "unknown", "方向不明"
            if state == "invalid":
                state_text = "已失效"
                conclusion_label = "為何失效"
                conclusion = f"{flow_label}；{item.get('state_reason') or '失效原因資料不足'}"
            else:
                state_text = "已確認" if state == "confirmed" else "觀察中"
                conclusion_label = "目前判讀"
                event = str(item.get("event_type") or "法人方向變化")
                score = int(item.get("score") or 0)
                conclusion = (f"{flow_label}；{event}；目前符合 {score}/5 個轉折條件，"
                              f"{'已達確認門檻' if state == 'confirmed' else '尚未達確認門檻'}")
            details = [str(value) for value in
                       (item.get("reason_details") or item.get("reasons") or [])
                       if str(value).strip()]

            def first_fact(prefixes, fallback=None):
                for value in details:
                    if any(value.startswith(prefix) for prefix in prefixes):
                        return value
                return fallback or "資料不足"

            institutional = first_fact(("三大法人今日",),
                                       f"法人今日{('買超' if direction == 'up' else '賣超')} "
                                       f"{int(item.get('current_total_lots') or 0):+,} 張")
            price_fact = first_fact(("收盤",),
                                    f"收盤 {close_text}，20日均線資料不足")
            volume_fact = first_fact(("成交量",), "成交量資料不足")
            streak_fact = first_fact(("連續上漲", "連續下跌", "今日為近期", "今日翻黑"), None)
            support = str(item.get("support") or "資料不足")
            raw_resistance = item.get("resistance")
            # 「無壓力位」會讓人以為頭上淨空，但那只代表近 60 日內沒有更高價，
            # 更早的套牢區這個窗口看不到（實例：良維 270，6 月高點 375）。
            resistance = ("近60日創高" if raw_resistance in (None, "", "資料不足", "—", "-")
                          else str(raw_resistance))
            # 價格突破狀態。轉折判斷只看法人方向，價格有沒有同步突破是另一回事；
            # 標出來才分得出「法人轉買且價格站上新高」與「法人轉買但價格沒動」。
            breakout = str(item.get("breakout") or "")
            breakout_html = (f'　<span>價位</span> {esc(breakout)}'
                             if breakout else "")
            return f'''<div class="turning-row turning-state-{esc(state)}">
  <div class="turning-row-head"><b>#{rank} {esc(str(item.get("name") or item.get("code")))}</b>
    <span>{esc(str(item.get("code") or ""))}・<b class="turning-flow turning-flow-{esc(flow_key)}">{esc(flow_label)}</b>・<strong>{esc(state_text)}</strong></span></div>
  <div class="turning-price">{close_text} <span>{pct_text}</span></div>
  <div class="turning-conclusion"><b>{esc(conclusion_label)}</b><span>{esc(conclusion)}</span></div>
  <div class="turning-facts">
    <div class="turning-fact"><b>法人</b><span>{esc(institutional)}</span></div>
    <div class="turning-fact"><b>價格</b><span>{esc(price_fact)}</span></div>
    <div class="turning-fact"><b>量能</b><span>{esc(volume_fact)}</span></div>
    {f'<div class="turning-fact"><b>連續</b><span>{esc(streak_fact)}</span></div>' if streak_fact else ''}
  </div>
  <div class="turning-levels"><span>支撐</span> {esc(support)}　<span>壓力</span> {esc(resistance)}{breakout_html}</div>
</div>'''

        visible_rows = [render_turning_row(item, rank)
                        for rank, item in enumerate(state_items[:3], 1)]
        hidden_items = state_items[3:]
        if hidden_items:
            hidden_rows = [render_turning_row(item, rank)
                           for rank, item in enumerate(hidden_items, 4)]
            visible_rows.append(
                f'<details class="turning-more"><summary>查看其餘 {len(hidden_items)} 檔</summary>'
                f'{"".join(hidden_rows)}</details>')
        content = "".join(visible_rows) or '<div class="turning-empty">目前沒有符合此狀態的標的。</div>'
        sections.append(f'<section class="turning-section"><h2>{label}</h2><p>{note}</p>{content}</section>')

    # 突破區組完後插到最前面。與狀態區一樣前三檔直接顯示、其餘收合。
    def render_breakout_section():
        if not breakout_items:
            return ('<section class="turning-section turning-breakout">'
                    '<h2>🚀 突破</h2>'
                    '<p>法人已轉向，且價格同步站上近 60 日新高</p>'
                    '<div class="turning-empty">今日沒有同時符合的標的。'
                    '兩個條件要同時發生本來就不常見，空白是正常的。</div>'
                    '</section>')
        rows = [render_turning_row(item, rank)
                for rank, item in enumerate(breakout_items[:3], 1)]
        rest = breakout_items[3:]
        if rest:
            hidden = [render_turning_row(item, rank)
                      for rank, item in enumerate(rest, 4)]
            rows.append(
                f'<details class="turning-more"><summary>查看其餘 {len(rest)} 檔</summary>'
                f'{"".join(hidden)}</details>')
        return ('<section class="turning-section turning-breakout">'
                '<h2>🚀 突破</h2>'
                '<p>法人已轉向，且價格同步站上近 60 日新高'
                f'（{len(breakout_items)} 檔，已從下方狀態區移入）</p>'
                f'{"".join(rows)}</section>')

    sections.insert(0, render_breakout_section())
    return f'''<div class="tabs">
  <a href="/web/screener?mode=blackhorse">黑馬</a>
  <a href="/web/screener?mode=radar">雷達</a>
  <a href="/web/chips">籌碼超人</a>
  <a href="/web/screener?mode=review">成效</a>
  <a href="/web/screener?mode=turning" class="on">轉折觀察</a>
</div>
<div class="turning-meta">法人資料日：<b>{esc(str(data_date))}</b>　前 <b>{prior_days}</b> 個交易日平均作為方向比較</div>
{f'<div class="turning-refresh-note">{esc(str(status_note))}</div>' if status_note else ''}
<div class="mode-note">轉折觀察不預測未來，只整理現有真實價格、均線、量能與 T86 法人方向是否出現改變。第一次出現時可能只是觀察中；條件被破壞時標示為已失效。</div>
<style>
.turning-section{{background:#fff;border:1px solid #E5E5EA;border-radius:14px;padding:14px;margin:12px 0;box-shadow:0 3px 14px rgba(35,39,35,.05)}}
.turning-section h2{{margin:0 0 4px;font-size:20px;line-height:1.3}}
/* 突破區排在最前面，用黃銅左框與淡底跟其他狀態區區隔，
   但不放大字體或加重色塊——它只是把交集挑出來，不是更強的訊號。 */
.turning-breakout{{border-left:3px solid var(--brass);background:#FFFFFF}}
.turning-section>p{{margin:0 0 4px;color:var(--ink-soft);font-size:12px;line-height:1.5}}
.turning-row{{padding:13px 0;border-top:1px solid #eee;line-height:1.5}}
.turning-row-head{{display:flex;justify-content:space-between;gap:8px;align-items:baseline}}
.turning-flow{{font-size:13px;font-weight:800;white-space:nowrap}}
.turning-flow-sell_to_buy{{color:#A82A20}}
.turning-flow-buy_to_sell{{color:#155C42}}
.turning-flow-buying_strength{{color:#A82A20}}
.turning-flow-selling_strength{{color:#155C42}}
.turning-row-head b{{font-size:17px;overflow-wrap:anywhere}}
.turning-row-head span{{color:var(--ink-soft);font-size:12px;white-space:nowrap}}
.turning-row-head strong{{color:var(--brass)}}
.turning-price{{font-size:20px;font-weight:700;margin-top:3px}}
.turning-price span{{font-size:14px;color:var(--red);margin-left:5px}}
.turning-conclusion{{display:flex;gap:8px;align-items:flex-start;padding:9px 10px;margin-top:8px;background:#F9F9FB;border-left:3px solid var(--brass);border-radius:8px;font-size:12.5px;line-height:1.55}}
.turning-conclusion b{{flex:none;color:var(--brass)}}
.turning-conclusion span{{color:var(--ink);overflow-wrap:anywhere}}
.turning-facts{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:7px;margin-top:9px}}
.turning-fact{{display:flex;gap:6px;align-items:flex-start;padding:8px 9px;background:#F9F9FB;border:1px solid #EFEFF4;border-radius:8px;font-size:12px;line-height:1.45;min-width:0}}
.turning-fact b{{color:var(--brass);flex:none;font-size:11px}}
.turning-fact span{{color:var(--ink-soft);overflow-wrap:anywhere}}
.turning-levels{{margin-top:8px;color:var(--ink-soft);font-size:12px;overflow-wrap:anywhere}}
.turning-levels span{{color:var(--brass);font-weight:700}}
.turning-more{{margin-top:8px;border-top:1px solid #eee;padding-top:8px}}
.turning-more summary{{cursor:pointer;color:var(--brass);font-weight:700;font-size:13px;padding:4px 0}}
.turning-more .turning-row:first-child{{border-top:1px solid #eee}}
.turning-empty{{color:var(--ink-soft);padding:8px 0}}
.turning-meta{{font-size:12px;color:var(--ink-soft);padding:8px 0;line-height:1.5}}
.turning-refresh-note{{padding:9px 11px;background:#F9F9FB;border-left:3px solid var(--brass);border-radius:8px;color:var(--ink-soft);font-size:12.5px;line-height:1.6}}
@media (max-width:480px){{.turning-facts{{grid-template-columns:1fr}}.turning-row-head b{{font-size:16px}}}}

/* V35 FINAL: Hero uses an embedded real Taipei 101 photo; +/- contribution follows the reference card/table layout. */
.daily-home{{max-width:760px!important;margin:0 auto!important;padding:0 0 96px!important;background:#F4F7FA!important;color:#172B43!important;overflow:visible!important}}
.daily-hero{{position:relative!important;min-height:0!important;height:auto!important;margin:0!important;padding:0!important;border-radius:0 0 26px 26px!important;overflow:hidden!important;color:#fff!important;background:#102B45!important;box-shadow:0 12px 30px rgba(20,39,58,.20)!important}}
.hero-101-photo{{position:relative!important;inset:auto!important;width:100%!important;height:auto!important;aspect-ratio:1000 / 578!important;object-fit:cover!important;object-position:center center!important;display:block!important;z-index:1!important;opacity:1!important;transform:none!important;background:#102B45!important}}
.daily-hero>.hero-101-photo{{z-index:1!important}}
.daily-hero:before{{content:""!important;position:absolute!important;inset:0!important;z-index:2!important;pointer-events:none!important;background:linear-gradient(90deg,rgba(7,25,43,.72) 0%,rgba(7,25,43,.42) 34%,rgba(7,25,43,.04) 68%),linear-gradient(180deg,rgba(7,25,43,0) 45%,rgba(7,25,43,.66) 100%)!important}}
.daily-hero:after{{content:none!important}}
.daily-hero>*{{position:relative!important;z-index:2!important}}
.daily-hero h1{{font-size:31px!important;font-weight:800!important;letter-spacing:-.03em!important;text-shadow:0 2px 14px rgba(0,0,0,.30)!important}}
.daily-hero>p{{font-size:14px!important;color:#F2F7FB!important;text-shadow:0 1px 8px rgba(0,0,0,.28)!important}}
.market-strip>span{{background:rgba(255,255,255,.95)!important;border:1px solid rgba(255,255,255,.8)!important;box-shadow:0 6px 18px rgba(0,0,0,.14)!important}}
.hero-summary-panel,.hero-quote-panel{{background:rgba(8,29,48,.56)!important;border-color:rgba(255,255,255,.22)!important;backdrop-filter:blur(9px)!important}}
.portfolio-highlights{{display:none!important}}

/* +/- 貢獻：只改這一區；兩張主卡固定並排，下方才是明細。 */
.contribution-card{{margin:0!important;padding:0 0 4px!important;background:#fff!important;border:0!important;border-radius:0!important;box-shadow:none!important;overflow:hidden!important}}
.contribution-card .contribution-basis-notice,.contribution-card .impact-stale{{display:none!important}}
.impact-leads{{display:grid!important;grid-template-columns:minmax(0,1fr) minmax(0,1fr)!important;gap:9px!important;margin:0 0 6px!important}}
.impact-leads>div{{min-width:0!important}}
.impact-lead{{box-sizing:border-box!important;min-width:0!important;height:160px!important;padding:15px 14px 13px!important;border-radius:14px!important;border:1px solid transparent!important;display:flex!important;flex-direction:column!important;justify-content:flex-start!important;background:#fff!important}}
.impact-lead.impact-up{{background:#FFF3F1!important;border-color:#F2D4CF!important}}
.impact-lead.impact-down{{background:#F1F9F5!important;border-color:#D4E9DE!important}}
.impact-lead small{{display:block!important;margin:0 0 8px!important;color:#788797!important;font-size:11px!important;line-height:1.25!important;font-weight:700!important}}
.impact-lead h3{{margin:0 0 8px!important;color:#1B2F45!important;font-size:21px!important;line-height:1.2!important;font-weight:800!important;letter-spacing:-.035em!important;white-space:nowrap!important;overflow:hidden!important;text-overflow:ellipsis!important}}
.impact-lead p{{margin:0!important;color:#7B8793!important;font-size:10.5px!important;line-height:1.55!important}}
.impact-lead>strong{{display:block!important;margin-top:auto!important;padding-top:10px!important;color:inherit!important;font-size:11px!important;line-height:1.2!important;font-weight:700!important}}
.impact-lead>strong span{{display:block!important;font-size:11px!important;font-weight:700!important}}
.impact-lead>strong b{{display:block!important;margin-top:3px!important;font-size:27px!important;line-height:1!important;font-weight:850!important;letter-spacing:-.04em!important}}
.impact-lead.impact-up>strong,.impact-up>strong b{{color:#D74B43!important}}
.impact-lead.impact-down>strong,.impact-down>strong b{{color:#159B68!important}}
.impact-details{{margin:0!important;border-top:1px solid #E8EDF2!important}}
.impact-details summary{{list-style:none!important;cursor:pointer!important;padding:14px 4px!important;color:#526B82!important;font-size:13px!important;font-weight:800!important;line-height:1.25!important}}
.impact-details summary::-webkit-details-marker{{display:none!important}}
.impact-details summary:before{{content:'⌄';display:inline-block;margin-right:6px;color:#7C8FA2!important;transform:translateY(-1px)!important}}
.impact-details[open] summary:before{{content:'⌃'!important}}
.impact-detail-row{{display:grid!important;grid-template-columns:28px minmax(0,1fr) auto!important;gap:9px!important;align-items:center!important;padding:11px 4px!important;border-top:1px solid #EDF1F4!important;min-height:62px!important;background:#fff!important}}
.impact-rank{{width:26px!important;height:26px!important;display:flex!important;align-items:center!important;justify-content:center!important;border-radius:50%!important;background:#F1F3F5!important;color:#8291A0!important;font-size:11px!important;font-weight:700!important}}
.impact-detail-name{{min-width:0!important}}
.impact-detail-name b{{display:block!important;color:#25384C!important;font-size:16px!important;line-height:1.25!important;font-weight:750!important;white-space:nowrap!important;overflow:hidden!important;text-overflow:ellipsis!important}}
.impact-detail-name small{{display:block!important;margin-top:4px!important;color:#8A98A7!important;font-size:10.5px!important;line-height:1.45!important}}
.impact-detail-row>strong{{white-space:nowrap!important;text-align:right!important;font-size:13px!important;font-weight:800!important}}
.impact-detail-row>strong.up{{color:#D74B43!important}}.impact-detail-row>strong.down{{color:#159B68!important}}
.impact-realized{{display:none!important}}
.contribution-footnote{{display:none!important}}
@media(max-width:640px){{
 .daily-hero{{min-height:0!important;height:auto!important;padding:0!important}}
 .hero-101-photo{{width:100%!important;height:auto!important;aspect-ratio:1000 / 633!important;object-fit:contain!important;object-position:center!important}}
 .daily-hero h1{{font-size:27px!important}}
 .impact-leads{{grid-template-columns:1fr 1fr!important;gap:10px!important}}
 .impact-lead{{height:160px!important;padding:14px 12px 12px!important;border-radius:14px!important}}
 .impact-lead small{{font-size:10px!important;margin-bottom:7px!important}}
 .impact-lead h3{{font-size:18px!important;margin-bottom:7px!important}}
 .impact-lead p{{font-size:9.5px!important;line-height:1.5!important}}
 .impact-lead>strong{{font-size:10px!important;padding-top:8px!important}}
 .impact-lead>strong span{{font-size:10px!important}}
 .impact-lead>strong b{{font-size:21px!important}}
 .impact-details summary{{padding:13px 3px!important;font-size:13px!important}}
 .impact-detail-row{{grid-template-columns:26px minmax(0,1fr) auto!important;gap:7px!important;padding:11px 2px!important}}
 .impact-detail-name b{{font-size:15px!important}}
 .impact-detail-name small{{font-size:10px!important}}
 .impact-detail-row>strong{{font-size:12px!important}}
}}

/* V48 UI upgrade: one authoritative contribution geometry + first-layer MACD. */
.impact-leads{{display:grid!important;grid-template-columns:repeat(2,minmax(0,1fr))!important;align-items:stretch!important;gap:10px!important}}
.impact-leads>div{{display:flex!important;min-width:0!important;height:184px!important}}
.impact-lead{{width:100%!important;height:184px!important;min-height:184px!important;max-height:184px!important;box-sizing:border-box!important;display:flex!important;flex-direction:column!important}}
.impact-lead>strong{{margin-top:auto!important}}
.wb-macd{{display:inline-flex;align-items:center;margin:5px 5px 0 0;padding:3px 7px;border-radius:999px;font-size:10px;font-weight:900;line-height:1.2;letter-spacing:.01em}}
.wb-macd.up{{background:#FDEBE9;color:#C9362E;border:1px solid #F3C8C4}}
.wb-macd.down{{background:#E9F6EF;color:#08784D;border:1px solid #C8E6D7}}
.wb-macd.flat{{background:#EEF2F5;color:#687888;border:1px solid #DDE4EA}}
@media(max-width:640px){{
 .impact-leads{{grid-template-columns:repeat(2,minmax(0,1fr))!important;gap:8px!important}}
 .impact-leads>div{{height:168px!important}}
 .impact-lead{{height:168px!important;min-height:168px!important;max-height:168px!important;padding:13px 11px 11px!important}}
 .impact-lead h3{{font-size:18px!important}}
 .impact-lead p{{font-size:10px!important;line-height:1.45!important}}
 .impact-lead>strong{{padding-top:7px!important}}
 .impact-lead>strong b{{font-size:20px!important}}
 .wb-macd{{font-size:9px;padding:3px 6px}}
}}

/* V45 RESPONSIVE: 同一份首頁同時適配手機與電腦，不再把桌面版縮成手機窄欄。 */
.daily-home{{width:100%!important;max-width:1180px!important;margin:0 auto!important;box-sizing:border-box!important;padding:0 18px 96px!important;background:#F4F7FA!important;overflow-x:hidden!important}}
.daily-home *{{box-sizing:border-box}}
.daily-hero{{width:100%!important}}
.hero-101-photo{{width:100%!important;display:block!important}}
.home-portfolio-card,.daily-card,.position-journal,.home-detail-collapse{{width:100%!important}}
.home-portfolio-grid{{display:grid!important;grid-template-columns:repeat(4,minmax(0,1fr))!important;gap:10px!important}}
.impact-leads{{width:100%!important}}
.impact-details{{width:100%!important}}
.position-journal-table{{width:100%!important;overflow-x:auto!important}}
@media(min-width:900px){{
 .daily-home{{padding-left:24px!important;padding-right:24px!important}}
 .daily-hero{{border-radius:0 0 28px 28px!important}}
 .hero-101-photo{{aspect-ratio:16/7!important;object-fit:cover!important;object-position:center 52%!important}}
 .daily-hero h1{{font-size:clamp(30px,3vw,40px)!important}}
 .market-strip{{grid-template-columns:repeat(3,minmax(0,1fr))!important;gap:10px!important}}
 .market-strip>span{{padding:13px 15px!important}}
 .market-strip b{{font-size:21px!important}}
 .home-portfolio-card{{padding:20px!important;border-radius:16px!important}}
 .home-portfolio-grid{{gap:12px!important}}
 .impact-leads{{gap:12px!important}}
 .impact-lead{{min-height:176px!important;height:auto!important;padding:18px!important}}
 .impact-lead h3{{font-size:24px!important}}
 .impact-lead p{{font-size:12px!important}}
 .impact-lead>strong b{{font-size:27px!important}}
 .impact-detail-row{{min-height:68px!important;padding:12px 8px!important}}
 .impact-detail-name b{{font-size:17px!important}}
 .impact-detail-name small{{font-size:11.5px!important}}
 .daily-card{{padding:18px!important;border-radius:16px!important}}
 .daily-section-title h2{{font-size:20px!important}}
 .position-journal-head{{padding:17px 20px!important}}
}}
@media(min-width:1280px){{
 .daily-home{{max-width:1240px!important;padding-left:30px!important;padding-right:30px!important}}
 .daily-hero{{display:grid!important;grid-template-columns:minmax(0,1.35fr) minmax(360px,.65fr)!important;align-items:end!important}}
 .hero-101-photo{{grid-column:1/-1;grid-row:1;aspect-ratio:16/6!important}}
 .daily-hero:before{{z-index:2!important}}
 .daily-hero>*:not(.hero-101-photo){{position:relative!important;z-index:3!important}}
 .daily-hero .market-strip{{max-width:620px!important}}
}}
@media(max-width:899px){{
 .daily-home{{max-width:760px!important;padding-left:12px!important;padding-right:12px!important}}
}}
@media(max-width:640px){{
 .daily-home{{width:100%!important;max-width:100%!important;padding-left:0!important;padding-right:0!important;padding-bottom:82px!important}}
 .daily-hero{{width:100%!important;border-radius:0 0 18px 18px!important}}
 .hero-101-photo{{width:100%!important;aspect-ratio:1000/633!important;object-fit:cover!important;object-position:center 48%!important}}
 .home-portfolio-card,.daily-card{{border-radius:12px!important;margin-left:0!important;margin-right:0!important}}
 .home-portfolio-grid{{grid-template-columns:repeat(2,minmax(0,1fr))!important}}
 .home-metric-main{{grid-column:span 2!important}}
 .impact-leads{{grid-template-columns:1fr 1fr!important;gap:9px!important}}
 .impact-lead{{height:160px!important;min-height:160px!important;padding:14px 11px 12px!important}}
 .impact-lead h3{{font-size:18px!important}}
 .impact-lead p{{font-size:9.5px!important}}
 .impact-detail-row{{grid-template-columns:26px minmax(0,1fr) auto!important;gap:7px!important}}
}}
/* V46: financial-market visual, no photography. */
.daily-fast-hero{{position:relative!important;overflow:hidden!important;background:linear-gradient(135deg,#07192D 0%,#0B3150 52%,#0E4A6E 100%)!important;color:#fff!important;box-shadow:0 12px 30px rgba(5,25,45,.20)!important}}
.daily-fast-finance-visual{{position:absolute!important;inset:0!important;overflow:hidden!important;pointer-events:none!important;background:radial-gradient(circle at 78% 20%,rgba(51,167,225,.18),transparent 32%),linear-gradient(135deg,rgba(255,255,255,.025),transparent 55%)!important}}
.finance-grid{{position:absolute!important;inset:0!important;opacity:.28!important;background-image:linear-gradient(rgba(151,197,224,.14) 1px,transparent 1px),linear-gradient(90deg,rgba(151,197,224,.14) 1px,transparent 1px)!important;background-size:42px 42px!important;mask-image:linear-gradient(90deg,transparent 0%,#000 30%,#000 100%)!important}}
.finance-chart{{position:absolute!important;right:5%!important;bottom:13%!important;width:46%!important;height:55%!important;display:flex!important;align-items:flex-end!important;justify-content:space-between!important;gap:9px!important;opacity:.9!important}}
.finance-chart i{{position:relative!important;display:block!important;width:9%!important;min-width:8px!important;border-radius:2px!important;background:linear-gradient(180deg,#58D7A6,#16966D)!important}}
.finance-chart i:before{{content:""!important;position:absolute!important;left:50%!important;top:-15px!important;bottom:-11px!important;width:1px!important;transform:translateX(-50%)!important;background:rgba(128,226,192,.75)!important}}
.finance-chart i:nth-child(1){{height:24%!important}}.finance-chart i:nth-child(2){{height:37%!important}}.finance-chart i:nth-child(3){{height:30%!important;background:linear-gradient(180deg,#F16B72,#C43F4B)!important}}.finance-chart i:nth-child(4){{height:47%!important}}.finance-chart i:nth-child(5){{height:42%!important;background:linear-gradient(180deg,#F16B72,#C43F4B)!important}}.finance-chart i:nth-child(6){{height:60%!important}}.finance-chart i:nth-child(7){{height:75%!important}}.finance-chart i:nth-child(8){{height:92%!important}}
.finance-line{{position:absolute!important;right:3%!important;bottom:17%!important;width:50%!important;height:48%!important;border-top:2px solid rgba(106,220,178,.8)!important;transform:skewY(-12deg) rotate(-3deg)!important;filter:drop-shadow(0 0 7px rgba(106,220,178,.18))!important}}
.finance-line:after{{content:""!important;position:absolute!important;right:0!important;top:-6px!important;width:10px!important;height:10px!important;border-radius:50%!important;background:#74E3BC!important;box-shadow:0 0 0 5px rgba(116,227,188,.10)!important}}
.finance-watermark{{position:absolute!important;right:5%!important;top:12%!important;font-size:9px!important;letter-spacing:.24em!important;color:rgba(194,221,238,.30)!important;font-weight:800!important}}
.daily-fast-hero-copy{{position:relative!important;z-index:4!important;background:linear-gradient(90deg,rgba(5,21,37,.92) 0%,rgba(5,21,37,.64) 48%,rgba(5,21,37,.10) 100%)!important}}
.daily-fast-hero-copy .daily-fast-market span{{background:rgba(255,255,255,.94)!important}}
.hero-finance-visual{{display:none!important}}

/* V47: financial hero stays; contribution cards are truly equal-height at every breakpoint. */
.impact-leads{{display:grid!important;grid-template-columns:repeat(2,minmax(0,1fr))!important;grid-auto-rows:1fr!important;align-items:stretch!important;gap:12px!important;width:100%!important}}
.impact-leads>div{{min-width:0!important;width:100%!important;height:100%!important;display:flex!important;align-items:stretch!important;align-self:stretch!important}}
.impact-lead{{width:100%!important;height:100%!important;min-height:176px!important;box-sizing:border-box!important;overflow:hidden!important;display:flex!important;flex-direction:column!important}}
.impact-lead>strong{{margin-top:auto!important}}
@media(max-width:760px){{
 .daily-fast-hero{{border-radius:0 0 18px 18px!important}}
 .daily-fast-hero-copy{{padding:70px 14px 13px!important}}
 .daily-fast-hero-copy h1{{font-size:25px!important}}
 .daily-fast-hero-copy .daily-fast-market{{grid-template-columns:repeat(2,minmax(0,1fr))!important;gap:6px!important}}
 .finance-chart{{right:2%!important;width:58%!important;height:48%!important;bottom:15%!important;gap:6px!important;opacity:.66!important}}
 .finance-watermark{{right:4%!important;top:9%!important;font-size:7px!important}}
 .impact-leads{{grid-template-columns:repeat(2,minmax(0,1fr))!important;grid-auto-rows:1fr!important;gap:9px!important}}
 .impact-leads>div{{height:100%!important}}
 .impact-lead{{height:100%!important;min-height:176px!important;padding:14px 11px 12px!important}}
}}
</style>
{"".join(sections)}
<div class="callout"><b>資料限制</b><br><span style="font-size:12.5px;color:var(--ink-faint)">法人資料需等 T86 更新；資料不足時不建立訊號。轉折狀態是規則式觀察，不構成投資建議。</span></div>'''


def _workbench_text(value, fallback="未標示"):
    text = str(value or "").strip()
    return text if text else fallback


def _workbench_chase_warning(close, ma20, ma60):
    """回傳卡片上的最高均線乖離風險與明確追高警戒線。"""
    candidates = []
    try:
        if close is None:
            return ""
        close = float(close)
        if ma20 not in (None, 0):
            dist = (close - float(ma20)) / float(ma20) * 100
            if dist >= 10:
                candidates.append((dist / 10.0, dist, "月線", 10.0))
        if ma60 not in (None, 0):
            dist = (close - float(ma60)) / float(ma60) * 100
            if dist >= 20:
                candidates.append((dist / 20.0, dist, "季線", 20.0))
    except (TypeError, ValueError, ZeroDivisionError):
        return ""
    if not candidates:
        return ""
    _, actual, line_name, threshold = max(candidates, key=lambda item: item[0])
    return f"⚠️ 注意追高｜{line_name}乖離 +{actual:.1f}%（追高警戒線 +{threshold:.0f}%）"


def _workbench_display_name(raw, code):
    """工作台名稱回填：沿用正式名稱表；測試或名稱表未載入時安全退回代號。"""
    candidate = raw.get("name") or raw.get("stock_name") or raw.get("display_name")
    if candidate:
        return _workbench_text(candidate, code)
    try:
        fallback = stock_display_name(code, fallback=code)
    except Exception:
        fallback = code
    return _workbench_text(fallback, code)


def _workbench_screener_rows(mode, snapshot=None):
    """把黑馬／雷達已保存列轉為前端工作台資料，不呼叫完整選股計算。"""
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    rows = snapshot.get("rows") if isinstance(snapshot.get("rows"), list) else []
    if mode == "radar":
        rows = _radar_rule_picks(rows)
    normalized = []
    for raw in rows:
        if not isinstance(raw, dict):
            continue
        code = str(raw.get("code") or "").strip()
        if not re.fullmatch(r"\d{4}", code) or is_etf(code):
            continue
        quality_detail = raw.get("data_quality") if isinstance(raw.get("data_quality"), dict) else {}
        quality = (quality_detail.get("valid") if quality_detail else raw.get("data_quality"))
        quality_num = _workbench_number(quality, 0)
        source_label = "黑馬" if mode == "blackhorse" else "雷達"
        raw_radar_state = _workbench_text(raw.get("radar_state"), "")
        raw_breakout = _workbench_text(raw.get("breakout"), "")
        # 使用者只需要可行動的突破／帶量型態；「價格強、量能普通」不佔用狀態欄。
        display_radar_state = ("" if raw_radar_state == "價格強、量能普通" and not raw_breakout
                               else raw_radar_state)
        signal = (display_radar_state if mode == "radar" else raw_breakout)
        # 技術面標籤接在訊號後面。只標真正少見的：
        # 20/60 均線的黃金／死亡交叉，以及 MACD 金叉／死叉。
        # 「站上季線」不標——多頭時大半標的都符合，標了等於沒標。
        #
        # 兩個同時出現時會併排顯示（例如「黃金交叉・MACD 金叉」），
        # 那是兩個獨立指標同步，比單一訊號有分量。
        tech_tags = []
        ma_cross = str(raw.get("ma_cross") or "")
        if ma_cross in ("黃金交叉", "死亡交叉"):
            tech_tags.append(ma_cross)
        macd_cross = str(raw.get("macd_cross") or "")
        if macd_cross in ("MACD 金叉", "MACD 死叉"):
            tech_tags.append(macd_cross)
        if tech_tags:
            joined = "・".join(tech_tags)
            signal = f"{signal}・{joined}" if signal else joined
        normalized.append({
            "source": source_label,
            "code": code,
            "name": _workbench_display_name(raw, code),
            "industry": _workbench_text(raw.get("industry"), "未分類"),
            "score": (None if mode == "radar" else _workbench_number(raw.get("score"))),
            "legacy_score": _workbench_number(raw.get("score")),
            "price": _workbench_number(raw.get("close")),
            "quote_date": raw.get("quote_date"),
            "quote_stale": bool(mode == "blackhorse" and (snapshot.get("source_meta") or {}).get("quote_date") and raw.get("quote_date") != (snapshot.get("source_meta") or {}).get("quote_date")),
            "change_pct": _workbench_number(raw.get("pct")),
            "metric_label": "當日漲跌",
            "institutional_lots": _workbench_number(raw.get("cum_lots")),
            "institutional_amount": _workbench_number(raw.get("institutional_amount") or raw.get("cum_amount") or raw.get("institution_amount")),
            "foreign_lots": _workbench_number(raw.get("foreign_lots") or raw.get("foreign_cum_lots")),
            "trust_lots": _workbench_number(raw.get("trust_lots") or raw.get("investment_trust_lots")),
            "signal": _workbench_text(signal, ""),
            "macd_cross": macd_cross if macd_cross in ("MACD 金叉", "MACD 死叉") else "",
            "ma_cross": ma_cross if ma_cross in ("黃金交叉", "死亡交叉") else "",
            "quality": quality_num,
            "rev": _workbench_number(raw.get("rev")),
            "val": _workbench_number(raw.get("val")),
            "mom": _workbench_number(raw.get("mom")),
            "streak_score": _workbench_number(raw.get("streak_score")),
            "chip": _workbench_number(raw.get("chip")),
            "caps": list(raw.get("caps")) if isinstance(raw.get("caps"), (list, tuple)) else None,
            "val_desc": _workbench_text(raw.get("val_desc"), ""),
            "mom_desc": _workbench_text(raw.get("mom_desc"), ""),
            "radar_state": display_radar_state,
            "turnover": (_official_turnover_billion(
                code, raw.get("quote_date") or snapshot.get("source_date"))
                or _workbench_number(raw.get("turnover"))),
            "pe": _workbench_number(raw.get("pe")),
            "peg": _workbench_number(raw.get("peg")),
            "yield": _workbench_number(raw.get("yield")),
            "pb": _workbench_number(raw.get("pb")),
            "pos": _workbench_number(raw.get("pos")),
            "ma20": _workbench_number(raw.get("ma20")),
            "ma60": _workbench_number(raw.get("ma60")),
            # 顯示最需要注意的均線乖離：月線警戒線 10%，季線警戒線 20%。
            # 卡片同時寫出實際乖離與警戒門檻，避免只顯示籠統的「最高風險」。
            "chase_risk": _workbench_chase_warning(
                _workbench_number(raw.get("close")),
                _workbench_number(raw.get("ma20")),
                _workbench_number(raw.get("ma60")),
            ),
            "category": _workbench_text(raw.get("category"), "未分類"),
            "score_policy": ("金融股不評分，僅列事實供判讀"
                             if raw.get("category") == "金融" and raw.get("score") is None else ""),
            "buy_days": _workbench_number(raw.get("buy_days"), 0),
            "up_streak": _workbench_number(raw.get("up_streak"), 0),
            "cum_yoy": _workbench_number(raw.get("cum_yoy")),
            "detail": {
                "radar_score": (raw.get("radar_score_detail") if mode == "radar" and isinstance(raw.get("radar_score_detail"), dict) else None),
                "source_date": str(snapshot.get("source_date") or "未標日期"),
                "breakout": _workbench_text(raw.get("breakout"), ""),
                "high_status": _workbench_text(raw.get("high_status") or raw.get("position_status"), ""),
                "radar_state": display_radar_state,
                "raw_radar_state": raw_radar_state,
                "category": _workbench_text(raw.get("category"), ""),
                "score_policy": ("金融股不評分，僅列事實供判讀"
                                 if raw.get("category") == "金融" and raw.get("score") is None else ""),
                "caps": list(raw.get("caps")) if isinstance(raw.get("caps"), (list, tuple)) else None,
                "val_desc": _workbench_text(raw.get("val_desc"), ""),
                "mom_desc": _workbench_text(raw.get("mom_desc"), ""),
                "streak": _workbench_number(raw.get("streak") or raw.get("up_streak")),
                "buy_days": _workbench_number(raw.get("buy_days"), 0),
                "revenue_yoy": _workbench_number(raw.get("revenue_yoy")),
                "revenue_period": _workbench_text(raw.get("revenue_period"), ""),
                "volume_shares": _workbench_number(raw.get("volume_shares"), 0),
                "vol_ratio": _workbench_number(raw.get("vol_ratio")),
                "support": _workbench_number(raw.get("support")),
                "resistance": _workbench_number(raw.get("resistance")),
                "institutional_amount": _workbench_number(raw.get("institutional_amount") or raw.get("cum_amount") or raw.get("institution_amount")),
                "foreign_lots": _workbench_number(raw.get("foreign_lots") or raw.get("foreign_cum_lots")),
                "trust_lots": _workbench_number(raw.get("trust_lots") or raw.get("investment_trust_lots")),
                "pe": _workbench_number(raw.get("pe")),
                "peg": _workbench_number(raw.get("peg")),
                "turnover": _workbench_number(raw.get("turnover")),
                "score_breakdown": "營收／估值／產業／連續性／籌碼技術" if any(raw.get(k) is not None for k in ("rev", "val", "mom", "streak_score", "chip")) else "",
                "data_quality": quality_detail,
            },
        })
    if mode == "radar":
        for rank, item in enumerate(normalized, 1):
            item["radar_rank"] = rank
    return normalized


def _workbench_turning_rows(snapshot):
    """轉折觀察只讀共享快照；保留方向與確認狀態，不把規則訊號改寫成買賣建議。"""
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    rows = []
    for raw in snapshot.get("items") or []:
        if not isinstance(raw, dict):
            continue
        code = str(raw.get("code") or "").strip()
        if not re.fullmatch(r"\d{4}", code):
            continue
        state = str(raw.get("state") or "").strip()
        direction = str(raw.get("direction") or "").strip()
        flow_key = str(raw.get("direction_flow") or "").strip()
        flow = str(raw.get("direction_flow_label") or "").strip()
        # 舊轉折快照尚未一定有 direction_flow；與既有轉折頁使用同一套
        # event_type／方向相容規則，不能把「轉強／轉弱」泛稱成唯一可見資訊。
        if flow_key not in {"sell_to_buy", "buy_to_sell", "buying_strength", "selling_strength"}:
            legacy_label = str(raw.get("direction_label") or "")
            event_type = str(raw.get("event_type") or "")
            if legacy_label == "賣轉買" or event_type == "賣轉買" or "轉買" in event_type:
                flow_key, flow = "sell_to_buy", "賣轉買"
            elif legacy_label == "買轉賣" or event_type == "買轉賣" or "轉賣" in event_type:
                flow_key, flow = "buy_to_sell", "買轉賣"
            elif direction == "up":
                flow_key, flow = "buying_strength", "買方增強"
            elif direction == "down":
                flow_key, flow = "selling_strength", "賣方增強"
            else:
                flow_key, flow = "unknown", "方向待確認"
        state_label = str(raw.get("state_label") or {
            "confirmed": "已確認", "observing": "觀察中", "invalid": "已失效"}.get(state, "狀態待確認"))
        details = raw.get("reason_details") if isinstance(raw.get("reason_details"), list) else []
        rows.append({
            "source": "轉折",
            "code": code,
            "name": _workbench_display_name(raw, code),
            "industry": _workbench_text(raw.get("industry"), "轉折觀察"),
            "score": None,
            "turning_score": _workbench_number(raw.get("score"), 0),
            "price": _workbench_number(raw.get("close") or raw.get("current_close") or raw.get("price")),
            "change_pct": _workbench_number(raw.get("pct") or raw.get("change_pct")),
            "metric_label": "當日漲跌",
            "institutional_lots": _workbench_number(raw.get("current_total_lots")),
            "signal": (f"{flow}／{state_label}"
                       + (f"・{raw.get('breakout')}" if raw.get("breakout") else "")),
            "quality": _workbench_number(raw.get("score")),
            "detail": {
                "source_date": str(snapshot.get("data_date") or "未標日期"),
                # 價格突破狀態。轉折只判斷法人方向，價格是否同步突破是另一回事，
                # 標出來才分得出「法人轉買且價格站上新高」與「法人轉買但價格沒動」。
                "breakout": str(raw.get("breakout") or "—"),
                "state": state or "未標示",
                "state_label": state_label,
                "flow": flow,
                "flow_key": flow_key,
                "event_type": _workbench_text(raw.get("event_type"), ""),
                "consensus": _workbench_text(raw.get("consensus"), ""),
                "state_reason": _workbench_text(raw.get("state_reason"), ""),
                "reasons": [str(item) for item in details if str(item).strip()],
                "invalid_reasons": [str(item) for item in (raw.get("invalid_reasons") or []) if str(item).strip()],
                "turning_score": _workbench_number(raw.get("score"), 0),
                "current": raw.get("current") if isinstance(raw.get("current"), dict) else {},
                "prior_avg": raw.get("prior_avg") if isinstance(raw.get("prior_avg"), dict) else {},
                "price_date": str(raw.get("price_date") or ""),
                "investor_changes": [str(x) for x in (raw.get("investor_changes") or [])],
                "current_total_lots": _workbench_number(raw.get("current_total_lots")),
                "magnitude_ratio": _workbench_number(raw.get("magnitude_ratio")),
                "support": _workbench_number(raw.get("support")),
                "resistance": _workbench_number(raw.get("resistance")),
                "vol_ratio": _workbench_number(raw.get("vol_ratio")),
            },
        })
    return rows


def _etf_breakdown_text(raw):
    """
    把 ETF 的分數細項壓成一行，例如
    「超額 24.0/30・報酬 14.2/20・配息 9.1/15・回撤 12.0/15・波動 待確認/10」。

    口徑與網頁 ETF 頁一致：某個因子的原始數據缺失時標「待確認」，
    不寫成 0——那會讓資料不全的標的看起來像表現差。
    """
    breakdown = (raw or {}).get("score_breakdown") or {}
    category = str((raw or {}).get("category") or "")
    weights = ETF_CATEGORY_SCORE_WEIGHTS.get(category) or {}
    if not weights:
        return ""
    available = {
        "同期超額報酬": raw.get("excess_pct") is not None,
        "絕對價格報酬": raw.get("return_pct") is not None,
        "配息殖利率": raw.get("distribution_score_yield_pct") is not None,
        "回撤控制": raw.get("max_drawdown_pct") is not None,
        "波動控制": raw.get("volatility_pct") is not None,
        "資料完整度": raw.get("observations") is not None,
    }
    short = {"同期超額報酬": "超額", "絕對價格報酬": "報酬", "配息殖利率": "配息",
             "回撤控制": "回撤", "波動控制": "波動", "資料完整度": "完整度"}
    parts = []
    for label, weight in weights.items():
        name = short.get(label, label)
        if not available.get(label, True):
            parts.append(f"{name} 待確認/{int(weight)}")
            continue
        try:
            parts.append(f"{name} {float(breakdown.get(label)):.1f}/{int(weight)}")
        except (TypeError, ValueError):
            parts.append(f"{name} 待確認/{int(weight)}")
    return "・".join(parts)


def _workbench_etf_rows(payload):
    """ETF 工作台只讀既有商品排名快照；短期／長期指標都保留原始口徑標籤。"""
    payload = payload if isinstance(payload, dict) else {}
    categories = payload.get("categories") if isinstance(payload.get("categories"), dict) else {}
    periods = payload.get("periods") if isinstance(payload.get("periods"), dict) else {}
    rows, seen = [], set()
    for period_key, period_rows in categories.items():
        if not isinstance(period_rows, dict):
            continue
        period_label = ((periods.get(period_key) or {}).get("label") or
                        ("短期價格報酬" if period_key == "short" else "長期價格報酬"))
        for category_key, values in period_rows.items():
            if not isinstance(values, list):
                continue
            for raw in values:
                if not isinstance(raw, dict):
                    continue
                code = str(raw.get("code") or "").strip()
                unique_key = (period_key, category_key, code)
                if not re.fullmatch(r"\d{4,6}|\d{4,5}[A-Za-z]", code) or unique_key in seen:
                    continue
                seen.add(unique_key)
                category = _workbench_text(raw.get("category"), category_key)
                detail = {
                    "source_date": str(payload.get("market_data_date") or payload.get("data_date") or "未標日期"),
                    "period_key": period_key,
                    "period_label": period_label,
                    "category": category,
                    "return_pct": _workbench_number(raw.get("return_pct")),
                    "market_return_pct": _workbench_number(raw.get("market_return_pct")),
                    "excess_pct": _workbench_number(raw.get("excess_pct")),
                    "max_drawdown_pct": _workbench_number(raw.get("max_drawdown_pct")),
                    "volatility_pct": _workbench_number(raw.get("volatility_pct")),
                    "annualized_yield_pct": _workbench_number(raw.get("distribution_annualized_yield_pct")),
                    # 年化殖利率要官方除息紀錄涵蓋約 11 個月以上才給值，不然是 None。
                    # 實際觀察到的配息率其實有算，只是沒帶出來，
                    # 畫面就整欄空白，看起來像所有 ETF 都不配息。
                    "observed_yield_pct": _workbench_number(
                        raw.get("distribution_observed_yield_pct")),
                    "yield_coverage_days": _workbench_number(
                        raw.get("distribution_coverage_days"), 0),
                    "yield_status": _workbench_text(raw.get("distribution_status"), ""),
                    # 分數細項。網頁 ETF 頁本來就有，工作台卻沒有，
                    # 於是看到「超額報酬較低的主動式反而分數高」時，
                    # 無從得知高在哪一項。
                    "score_breakdown": _etf_breakdown_text(raw),
                    "distribution_status": _workbench_text(raw.get("distribution_status"), ""),
                    "distribution_stability_status": _workbench_text(raw.get("distribution_stability_status"), ""),
                    "distribution_recent_records": raw.get("distribution_recent_records") or [],
                    "asset_size_billion": _workbench_number(raw.get("asset_size_billion")),
                    "holders": _workbench_number(raw.get("holders")),
                    "ytd_avg_turnover_million": _workbench_number(raw.get("ytd_avg_turnover_million")),
                    "observations": _workbench_number(raw.get("observations")),
                    "start_date": _workbench_text(raw.get("start_date"), ""),
                    "end_date": _workbench_text(raw.get("end_date"), ""),
                    "comment": _workbench_text(raw.get("comment"), ""),
                }
                rows.append({
                    "source": "ETF",
                    "row_key": f"ETF:{period_key}:{category_key}:{code}",
                    "code": code,
                    "name": _workbench_display_name(raw, code),
                    "industry": category,
                    "score": _workbench_number(raw.get("score")),
                    "price": _workbench_number(raw.get("official_close") or raw.get("close") or raw.get("price")),
                    "change_pct": _workbench_number(raw.get("return_pct")),
                    "metric_label": period_label,
                    "institutional_lots": None,
                    "signal": _workbench_text(raw.get("comment"), "商品排名"),
                    "quality": _workbench_number(raw.get("observations"), 0),
                    "return_pct": _workbench_number(raw.get("return_pct")),
                    "excess_pct": _workbench_number(raw.get("excess_pct")),
                    "annualized_yield_pct": _workbench_number(raw.get("distribution_annualized_yield_pct")),
                    "detail": detail,
                })
    return rows


def _workbench_chips_rows(result):
    """把籌碼超人已保存快照轉為工作台列，不取得即時法人資料也不觸發重算。"""
    result = result if isinstance(result, dict) else {}
    payload = result.get("payload") if isinstance(result.get("payload"), dict) else {}
    if not payload.get("available"):
        return []
    data_date = str(result.get("data_date") or payload.get("data_date") or "未標日期")
    group_labels = {
        "trust_buy": "投信認養", "foreign_buy": "外資認養",
        "both_buy": "外資投信同買", "trust_sell": "投信調節",
        "both_sell": "外資投信同賣",
    }
    group_notes = {
        "投信認養": "國內基金持續站在買方，至少 6／10 天才列入認養。",
        "外資認養": "外資近十日持續買超；外資也可能包含指數或 ETF 被動調整。",
        "外資投信同買": "外資與投信同時站買方，顯示兩類資金方向一致。",
        "投信調節": "投信近十日持續賣超，作為籌碼面的撤退訊號觀察。",
        "外資投信同賣": "外資與投信同時站賣方，顯示兩類資金方向一致轉弱。",
    }
    rows = []
    for group_key, label in group_labels.items():
        for raw in (payload.get("groups") or {}).get(group_key) or []:
            if not isinstance(raw, dict):
                continue
            code = str(raw.get("code") or "").strip()
            if not re.fullmatch(r"\d{4}", code):
                continue
            lots = _workbench_number(raw.get("lots"), 0)
            trust_lots = _workbench_number(raw.get("trust_lots"))
            foreign_lots = _workbench_number(raw.get("foreign_lots"))
            if group_key in {"trust_buy", "trust_sell"} and trust_lots is None:
                trust_lots = lots
            if group_key == "foreign_buy" and foreign_lots is None:
                foreign_lots = lots
            group_lots = lots if group_key in {"both_buy", "both_sell"} else None
            detail = {
                "source_date": data_date,
                "group": label,
                "institutional_lots": lots,
                "amount_billion": _workbench_number(raw.get("amount_billion")),
                "hit_days": _workbench_number(raw.get("hit_days")),
                "total_days": _workbench_number(raw.get("total_days")),
                "foreign_lots": foreign_lots,
                "trust_lots": trust_lots,
                "group_lots": group_lots,
                "plain_note": group_notes.get(label, "依已保存法人資料整理，未補入推測訊號。"),
                "snapshot_price": _workbench_number(raw.get("snapshot_price")),
                "direction_change": label,
            }
            rows.append({
                "source": "籌碼", "code": code,
                "name": _workbench_display_name(raw, code),
                "industry": "法人籌碼", "score": None,
                "price": _workbench_number(raw.get("snapshot_price")), "change_pct": _workbench_number(raw.get("change_pct")),
                "metric_label": "近十日金額",
                "institutional_lots": lots,
                "institutional_amount": _workbench_number(raw.get("amount_billion")),
                "turnover": _workbench_number(raw.get("amount_billion")),
                "signal": label,
                "quality": _workbench_number(raw.get("hit_days")), "detail": detail,
            })
    for raw in payload.get("institutional_shifts") or []:
        if not isinstance(raw, dict):
            continue
        code = str(raw.get("code") or "").strip()
        if not re.fullmatch(r"\d{4}", code):
            continue
        lots = _workbench_number(raw.get("current_total_lots"), 0)
        current = raw.get("current") if isinstance(raw.get("current"), dict) else {}
        foreign_lots = _workbench_number(current.get("foreign"))
        trust_lots = _workbench_number(current.get("trust"))
        dealer_lots = _workbench_number(current.get("dealer"))
        split_available = any(value is not None for value in (foreign_lots, trust_lots, dealer_lots))
        rows.append({
            "source": "籌碼", "code": code,
            "name": _workbench_display_name(raw, code),
            "industry": "法人籌碼", "score": None,
            "price": _workbench_number(raw.get("snapshot_price")), "change_pct": _workbench_number(raw.get("change_pct")),
            "metric_label": "法人方向變化",
            "institutional_lots": lots,
            "institutional_amount": _workbench_number(raw.get("amount_billion")),
            "signal": _workbench_text(raw.get("event_type"), "法人方向變化"),
            "quality": _workbench_number(raw.get("magnitude_ratio")),
            "detail": {
                "source_date": data_date,
                "event_type": _workbench_text(raw.get("event_type"), "法人方向變化"),
                "investor_changes": raw.get("investor_changes") or [],
                "consensus": _workbench_text(raw.get("consensus"), "法人分歧"),
                "institutional_lots": lots,
                "foreign_lots": foreign_lots,
                "trust_lots": trust_lots,
                "dealer_lots": dealer_lots,
                "split_available": split_available,
                "magnitude_ratio": _workbench_number(raw.get("magnitude_ratio")),
                "plain_note": "依投資人方向變化與已保存強度資料整理；不是即時預測。",
                "direction_change": _workbench_text(raw.get("event_type"), "法人方向變化"),
                "snapshot_price": _workbench_number(raw.get("snapshot_price")),
            },
        })
    return rows

_WORKBENCH_SNAPSHOT_CACHE_SECONDS = 30

_workbench_snapshot_cache = {}

_workbench_snapshot_cache_lock = threading.Lock()


def build_workbench_snapshot_payload(uid=None):
    """組合互動選股台所需的已保存資料。只讀快照；任何單一來源失敗都不得拖垮整個選股台。"""
    cache_key = str(uid or "anonymous")
    now = time.time()
    with _workbench_snapshot_cache_lock:
        cached = _workbench_snapshot_cache.get(cache_key)
        if cached and now - cached.get("at", 0) < _WORKBENCH_SNAPSHOT_CACHE_SECONDS:
            return cached.get("value")
    sources, rows = {}, []
    # 分數變化已從工作台首屏移除；不要在首屏查第二次快照，避免拖慢入口。
    # 後端相關 helper 保留，之後若需要可改成點開個股時再 lazy load。
    score_changes = []
    def safe(label, fn, fallback=None):
        try:
            return fn()
        except Exception as exc:
            print(f"⚠️ 工作台來源 {label} 失敗：{exc}")
            sources.setdefault(label, {"available": False, "note": "此來源暫時無法載入，其他分頁仍可使用。"})
            return fallback
    blackhorse = safe("黑馬", lambda: _load_persisted_screener_snapshot("blackhorse"))
    if blackhorse:
        bh_rows = _workbench_screener_rows("blackhorse", blackhorse)
        # 首屏只讀黑馬正式快照；分數變化不再阻塞入口。
        rows.extend(bh_rows)
        sources["黑馬"] = {"date": str(blackhorse.get("source_date") or "未標日期"),
                         "computed_at": str(blackhorse.get("computed_at") or "")}

    radar_live = safe("雷達盤中", lambda: _load_recent_live_radar_snapshot()) if _is_taiwan_intraday_window() else None
    # 盤中 live radar 還沒產生／暫時過期時，仍須保留已保存 radar；不能把入口整個移除。
    radar = radar_live or safe("雷達", lambda: _load_persisted_screener_snapshot("radar"))
    if radar:
        rows.extend(_workbench_screener_rows("radar", radar))
        sources["雷達"] = {"date": str(radar.get("source_date") or "未標日期"),
                         "computed_at": str(radar.get("scan_finished_at") or radar.get("computed_at") or ""),
                         "intraday": bool(radar_live and radar.get("scan_finished_at")),
                         "source": "盤中雷達快照" if radar_live else "最近已保存雷達資料"}
    else:
        # 來源分頁必須固定存在；資料尚未可用時只顯示事實性的空狀態。
        sources["雷達"] = {"date": "未標日期", "available": False,
                         "note": "目前尚無可用雷達資料，入口保留並等待既有掃描完成。"}

    turning, turning_fresh, turning_source = safe("轉折", _get_turning_web_snapshot, (None, False, "尚未建立資料"))
    if not turning_fresh:
        # 工作台只讀已存資料；落後時順手在背景重算（同時只會跑一個），下次進來就是最新。
        _start_turning_background_refresh()
    if turning:
        rows.extend(_workbench_turning_rows(turning))
        sources["轉折"] = {"date": str(turning.get("data_date") or "未標日期"),
                         "fresh": bool(turning_fresh), "source": turning_source,
                         "gap": _institutional_gap_note()}

    etf_payload, etf_fresh, etf_source = safe("ETF", _load_etf_product_ranking_snapshot, (None, False, "尚未建立資料"))
    if etf_payload:
        rows.extend(_workbench_etf_rows(etf_payload))
        sources["ETF"] = {"date": str(etf_payload.get("market_data_date") or etf_payload.get("data_date") or "未標日期"),
                         "fresh": bool(etf_fresh), "source": etf_source}

    chips = safe("籌碼", lambda: build_chips_payload(allow_compute=False), {"payload": {"available": False, "building": True}})
    chips_payload = chips.get("payload") if isinstance(chips, dict) else {}
    _refresh_chips_if_behind(chips)
    if isinstance(chips_payload, dict) and chips_payload.get("available"):
        rows.extend(_workbench_chips_rows(chips))
        sources["籌碼"] = {
            "date": str(chips.get("data_date") or chips_payload.get("data_date") or "未標日期"),
            "computed_at": str(chips.get("computed_at") or ""),
            "source": chips.get("source") or "已保存籌碼資料",
            "gap": _institutional_gap_note(),
            "available": True,
        }
    else:
        sources["籌碼"] = {"date": "未標日期", "available": False,
                         "note": "籌碼資料正在整理，完成後會自動納入此分頁。"}

    personal = {"positions": [], "rank_summary": {}}
    if uid:
        # 只讀取目前登入者的庫存與既有排行榜快照；不讀取其他使用者持股，也不重算排行榜。
        positions = []
        for position in merge_positions(get_positions(uid)):
            code = str(position.get("code") or "").strip()
            if not re.fullmatch(r"\d{4,6}", code):
                continue
            positions.append(position)

        # 持股詳細頁原本把 score 固定成 None，所以點進去永遠顯示「未評分」。
        # 這裡只讀取該使用者自己已保存的自選股評分快照，不在工作台重新計算。
        # 若今天沒有快照，取最近一筆已保存資料並標示評分日期；完全沒有快照則維持未評分。
        holding_scores = {}
        if positions:
            codes = [str(x.get("code") or "").strip() for x in positions]
            conn = None
            try:
                conn = get_db_connection()
                cur = conn.cursor()
                cur.execute("""
                    SELECT DISTINCT ON (code)
                           code, snapshot_date, total, chip, position, revenue, valuation,
                           close, support, resistance, asset_type
                    FROM watchlist_scores
                    WHERE user_id = %s
                      AND code = ANY(%s)
                    ORDER BY code, snapshot_date DESC
                """, (str(uid), codes))
                for rr in cur.fetchall():
                    holding_scores[str(rr[0])] = {
                        "source_date": str(rr[1] or ""), "total": rr[2], "chip": rr[3],
                        "position": rr[4], "revenue": rr[5], "valuation": rr[6],
                        "close": rr[7], "support": rr[8], "resistance": rr[9],
                        "asset_type": rr[10],
                    }
            except Exception as e:
                print(f"⚠️ 工作台讀取持股評分快照失敗：{e}")
            finally:
                if conn is not None:
                    try:
                        release_db_connection(conn)
                    except Exception:
                        pass

        for position in positions:
            code = str(position.get("code") or "").strip()
            shares = _workbench_number(position.get("shares"), 0)
            cost = _workbench_number(position.get("cost"))
            saved = holding_scores.get(code) or {}
            score = _workbench_number(saved.get("total")) if saved.get("total") is not None else None
            saved_close = _workbench_number(saved.get("close")) if saved.get("close") is not None else None
            score_date = str(saved.get("source_date") or "")
            personal["positions"].append({"code": code, "shares": shares, "cost": cost})
            rows.append({
                "source": "持股",
                "code": code,
                "name": _workbench_display_name(position, code),
                "industry": "個人庫存",
                "score": score,
                "price": saved_close,
                "change_pct": None,
                "metric_label": "資料價格",
                "institutional_lots": None,
                "signal": f"持有 {int(shares or 0):,} 股",
                "quality": "已有自選股評分資料" if score is not None else None,
                "analysis_available": score is not None,
                "detail": {
                    "average_cost": cost,
                    "position_shares": shares,
                    "bought_on": str(position.get("bought_on") or ""),
                    "analysis_available": score is not None,
                    "analysis_note": (f"自選股評分資料：{score_date}" if score is not None else "此庫存尚未有已保存的自選股評分資料"),
                    "source_date": score_date,
                    "score": score,
                    "chip": saved.get("chip"),
                    "position": saved.get("position"),
                    "revenue": saved.get("revenue"),
                    "valuation": saved.get("valuation"),
                    "snapshot_price": saved_close,
                    "support": saved.get("support"),
                    "resistance": saved.get("resistance"),
                    "asset_type": saved.get("asset_type"),
                },
            })
        personal["rank_summary"] = get_fast_rank_summary(uid) or {}

    seen, deduped = set(), []
    for row in rows:
        key = row.get("row_key") or (row.get("source"), row.get("code"))
        if key not in seen:
            seen.add(key)
            deduped.append(row)
    workbench_server_time = taiwan_now().isoformat()
    for metadata in sources.values():
        if isinstance(metadata, dict):
            metadata.setdefault("server_time", workbench_server_time)
    value = {
        "ok": True,
        "rows": deduped,
        "sources": sources,
        "personal": personal,
        "score_changes": score_changes,
        "market_open": bool(_is_taiwan_intraday_window()),
        "server_time": workbench_server_time,
        "note": ("開盤期間只更新目前可見標的的行情；黑馬、雷達、轉折與 ETF 排名仍依既有資料更新。"
                 if _is_taiwan_intraday_window() else
                 "目前顯示最近有效紀錄；收盤後固定採用既有正式收盤校正。"),
    }
    with _workbench_snapshot_cache_lock:
        _workbench_snapshot_cache[cache_key] = {"at": time.time(), "value": value}
    return value


def render_workbench_body(initial_tab=""):
    """正式工作台只回傳前端殼；真實資料由同源、權杖保護的快照 API 局部載入。"""
    initial_tab = str(initial_tab or "").strip()
    initial_tab = "波段" if initial_tab == "換股" else initial_tab      # 舊網址
    initial_tab = "籌碼" if initial_tab == "轉折" else initial_tab      # 轉折併進籌碼
    initial_tab = "雷達" if initial_tab == "黑馬" else initial_tab      # 黑馬分頁已拿掉
    initial_tab = "波段" if initial_tab == "策略研究" else initial_tab  # 策略研究換成波段裡的「每月換」
    if initial_tab not in {"雷達", "籌碼", "波段", "成效", "我的排行", "ETF"}:
        initial_tab = ""
    body = price_limits.JS + live_quotes.JS + '<script src="/static/watch-groups.js?v=7" defer></script>' + r'''
<section class="wb-shell" id="stockbot-workbench" data-workbench="snapshot-first-v1" data-initial-tab="__INITIAL_TAB__">
  <div class="wb-intro"><div class="wb-status" id="wb-status" role="status">讀取資料…</div></div>
  <div class="wb-tabs" id="wb-tabs" aria-label="選股資料來源"></div>
  <div class="wb-tools"><label><span aria-hidden="true">⌕</span><input id="wb-search" placeholder="搜尋股票" aria-label="搜尋代號、名稱或產業" autocomplete="off"></label><button type="button" id="wb-filter">篩選</button><button type="button" id="wb-refresh">重新整理</button></div>
  <div class="wb-filter-panel" id="wb-filter-panel" hidden><div><b>當日漲跌</b><button type="button" data-dir="all" class="on">不限</button><button type="button" data-dir="up">上漲</button><button type="button" data-dir="down">下跌</button></div></div><div class="wb-mobile-sort" id="wb-mobile-sort" aria-label="排序方式"><span>排序</span><button type="button" data-sort="score" class="on">分數</button><button type="button" data-sort="change_pct">漲跌</button><button type="button" data-sort="institutional_lots">法人</button><button type="button" data-sort="radar_rank" hidden>成交額</button></div>
  <div class="wb-meta"><span id="wb-count">正在讀取…</span><span id="wb-note"></span></div>
  <button type="button" id="wb-radar-arrivals" hidden></button>
  <div class="wb-table" id="wb-table" aria-live="polite"><div class="wb-head"><span>標的</span><button type="button" data-sort="score">綜合分數</button><button type="button" data-sort="change_pct">報酬／漲跌</button><button type="button" data-sort="institutional_lots">法人方向</button><span>訊號</span><span></span></div><div id="wb-rows"><div class="wb-skeleton"></div><div class="wb-skeleton"></div><div class="wb-skeleton"></div></div></div>
<style>
.wb-d-lazy-chart{margin-top:12px;padding:12px;border:1px solid #e6edf4;border-radius:14px;background:#fbfdff}.wb-d-lazy-chart button{border:1px solid #cbd9e6;background:#fff;color:#315b82;border-radius:10px;padding:9px 12px;font-weight:800;cursor:pointer}.wb-d-chart-status{margin-top:8px;color:#718096;font-size:12px}
.wb-d-progress{padding:14px 15px;border:1px solid #dfe8f1;border-radius:14px;background:linear-gradient(180deg,#f9fbfd,#f3f7fb);margin-top:10px}.wb-d-progress-top{display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:9px}.wb-d-progress-top b{font-size:13px;color:#2b4e73}.wb-d-progress-top strong{font-size:18px;color:#274c77}.wb-d-progress-track{height:9px;border-radius:99px;background:#e4ebf2;overflow:hidden}.wb-d-progress-bar{height:100%;width:0;border-radius:99px;background:linear-gradient(90deg,#6d95bb,#274c77);transition:width .42s cubic-bezier(.22,.8,.26,1)}.wb-d-progress-note{display:block;margin-top:7px;font-size:11px;color:#7a8998}
.wb-d-price-svg .price-grid{stroke:#e7edf3;stroke-width:1}.wb-d-price-svg .price-line{stroke:#2f6fd6;stroke-width:4;fill:none;stroke-linecap:round;stroke-linejoin:round;filter:drop-shadow(0 2px 3px rgba(47,111,214,.18))}.wb-d-price-svg .price-dot{fill:#2f6fd6;stroke:#fff;stroke-width:2}.wb-d-price-chart{min-height:225px}.wb-d-chart-loading{display:flex;align-items:center;gap:9px;padding:10px 4px;color:#5d7184;font-size:12px;font-weight:800}.wb-d-spinner{width:18px;height:18px;border:3px solid #dce7f1;border-top-color:#2f6fd6;border-radius:50%;animation:wbSpin .75s linear infinite;flex:0 0 auto}@keyframes wbSpin{to{transform:rotate(360deg)}}.wb-d-inline-spinner{width:15px;height:15px;border:2.5px solid rgba(255,255,255,.42);border-top-color:#fff;border-radius:50%;display:inline-block;vertical-align:-3px;margin-left:7px;animation:wbSpin .65s linear infinite}.wb-d-chart-loading-live{min-height:48px;justify-content:center;background:linear-gradient(90deg,#f7fbff,#eef6ff,#f7fbff);background-size:220% 100%;animation:wbLoadingSweep 1.2s ease-in-out infinite;border-radius:10px}@keyframes wbLoadingSweep{0%,100%{background-position:0 0}50%{background-position:100% 0}}.wb-d-lazy-chart button.wb-loading{opacity:.94;pointer-events:none}.wb-d-loading-dots{display:inline-block;min-width:18px;margin-left:2px}
.wb-d-lazy-chart button.wb-loading{position:relative;cursor:wait;transform:translateY(0);box-shadow:0 0 0 3px rgba(47,111,214,.08);animation:wbPulse 1.15s ease-in-out infinite}.wb-d-lazy-chart button.wb-loading:after{content:'';width:13px;height:13px;border:2px solid rgba(255,255,255,.45);border-top-color:#fff;border-radius:50%;display:inline-block;vertical-align:-2px;margin-left:8px;animation:wbSpin .7s linear infinite}@keyframes wbPulse{50%{filter:brightness(1.06)}}
.wb-d-chart-title{margin-top:10px;margin-bottom:4px}.wb-d-chart-title b{display:block;color:#294d69;font-size:14px}.wb-d-chart-title small{display:block;margin-top:3px;color:#718394;font-size:10px}.wb-d-chart-wrap{margin-top:10px;overflow:hidden}.wb-d-chart-wrap svg{width:100%;height:220px;display:block}.wb-d-chart-legend{display:flex;gap:12px;flex-wrap:wrap;font-size:11px;color:#64748b;margin-top:5px}.wb-d-chart-legend i{display:inline-block;width:9px;height:9px;border-radius:50%;background:#4f78a6;margin-right:4px}.wb-d-chart-legend i.alt{background:#a8b7c7}.wb-d-chart-legend i.mom{background:#86a7c3}.wb-d-chart-legend i.dealer{background:#a65a5a}.wb-d-chart-note{font-size:11px;color:#7a8796;line-height:1.5;margin-top:6px}
.wb-d-tv-title{display:flex;align-items:flex-start;justify-content:space-between;gap:12px}.wb-d-tv-title>strong{font-size:15px;white-space:nowrap}.wb-d-tv-tabs{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0}.wb-d-tv-tab{border:1px solid #d7e2ec;background:#fff;color:#64788a;border-radius:9px;padding:7px 11px;font-weight:800;font-size:11px;cursor:pointer}.wb-d-tv-tab.active{background:#2f6fd6;border-color:#2f6fd6;color:#fff}.wb-d-tv-chart{background:#fbfdff;border:1px solid #e5ebf2;border-radius:12px;padding:8px}.wb-d-tv-svg{width:100%;height:260px;display:block}.wb-d-tv-svg .grid{stroke:#e6edf3;stroke-width:1}.wb-d-tv-svg .zero{stroke:#9eb0bf;stroke-width:1.2;stroke-dasharray:5 4}.wb-d-tv-svg .tick{fill:#8192a0;font-size:10px}.wb-d-tv-svg .date{fill:#7c8c99;font-size:9px}.wb-d-tv-svg .axis-label{fill:#536b7e;font-size:10px;font-weight:800}.wb-d-tv-svg .axis-label.sell{fill:#4f9b78}.wb-d-tv-svg .axis-label.orange{fill:#df7a22}.wb-d-tv-svg .buy{fill:#e45757}.wb-d-tv-svg .sell{fill:#45a879}.wb-d-tv-svg .flat{fill:#b8c5d0}.wb-d-tv-svg .value{font-size:9px;font-weight:800}.wb-d-tv-svg .value.buy{fill:#d94848}.wb-d-tv-svg .value.sell{fill:#328b63}.wb-d-tv-svg .revenue-bar{fill:#4f78a6}.wb-d-tv-svg .yoy-line{stroke:#e47b27;stroke-width:3.5;stroke-linecap:round;stroke-linejoin:round}.wb-d-tv-svg .yoy-dot{fill:#e47b27;stroke:#fff;stroke-width:2}.wb-d-tv-svg .growth-line.blue{stroke:#2f6fd6;stroke-width:3;stroke-linecap:round;stroke-linejoin:round}.wb-d-tv-svg .growth-line.orange{stroke:#e47b27;stroke-width:3;stroke-linecap:round;stroke-linejoin:round}.wb-d-tv-svg .growth-line.green{stroke:#2f9b73;stroke-width:3;stroke-linecap:round;stroke-linejoin:round}.wb-d-tv-svg .growth-dot.blue{fill:#2f6fd6;stroke:#fff;stroke-width:2}.wb-d-tv-svg .growth-dot.orange{fill:#e47b27;stroke:#fff;stroke-width:2}.wb-d-tv-svg .growth-dot.green{fill:#2f9b73;stroke:#fff;stroke-width:2}.wb-d-tv-svg .bar-value{fill:#365a7a;font-size:10px;font-weight:900}.wb-d-tv-svg .yoy-value{fill:#d56f20;font-size:10px;font-weight:900}.wb-d-tv-svg .growth-value{font-size:9px;font-weight:900}.wb-d-tv-svg .growth-value.blue{fill:#2f6fd6}.wb-d-tv-svg .growth-value.orange{fill:#d97823}.wb-d-tv-svg .growth-value.green{fill:#2f9b73}.wb-d-tv-chart{padding:4px 4px 0;background:#fff}.wb-d-tv-title small{max-width:520px;line-height:1.45}.wb-d-chart-summary>div{min-height:54px}.wb-d-revenue-latest b{font-variant-numeric:tabular-nums}.wb-d-chart-note{padding:9px 11px;border:1px solid #e5ebf0;border-radius:10px;background:#fafcfd}.wb-d-tv-svg .revenue-bar{opacity:.94}.wb-d-chart-legend{padding:0 3px}.wb-d-chart-legend span{font-weight:700}.wb-d-chart-legend i.tv-orange{background:#e47b27}{background:#e47b27}.wb-d-chart-legend i.tv-green{background:#2f9b73}.wb-d-chart-legend{align-items:center}.wb-d-revenue-latest{margin-top:8px}.wb-d-chart-summary{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}.wb-d-chart-summary>div{padding:9px 10px;border:1px solid #e3eaf1;border-radius:10px;background:#fff}.wb-d-chart-summary small{display:block;color:#81909e;font-size:10px}.wb-d-chart-summary b{display:block;margin-top:3px;color:#294e6b;font-size:14px}.wb-d-chart-summary em{display:block;margin-top:4px;color:#98a5af;font-size:9px;font-style:normal;line-height:1.35}.wb-d-chart-note b{color:#294e6b;margin-right:4px}.wb-up{color:#D93025!important}.wb-down{color:#0B8F55!important}.wb-d-tv-svg .growth-bar-pos{fill:#4f78a6}.wb-d-tv-svg .growth-bar-neg{fill:#c85b55}.wb-d-tv-svg .growth-yoy{fill:#4f78a6}.wb-d-tv-svg .growth-cum{fill:#e47b27}.wb-d-tv-svg .growth-mom{fill:#45a879}@media(max-width:620px){.wb-d-tv-svg{height:225px}.wb-d-tv-title{gap:8px}.wb-d-tv-title>b,.wb-d-tv-title strong{font-size:13px}.wb-d-chart-summary{grid-template-columns:1fr 1fr}.wb-d-chart-summary>div:last-child{grid-column:1/-1}.wb-d-tv-tab{padding:6px 9px;font-size:10px}}.wb-d-tags{display:flex;gap:6px;flex-wrap:wrap;margin-top:10px}.wb-d-chip{display:inline-flex;padding:4px 8px;border-radius:999px;background:#eef4fa;color:#4f6f8e;font-size:11px;font-weight:700}
.wb-d-factor-list{display:flex;flex-direction:column;gap:7px;margin-top:12px}.wb-d-factor-row{display:flex;justify-content:space-between;gap:12px;padding:9px 11px;border-radius:10px;background:#f6f9fc;border:1px solid #e8eef4;color:#4f6174}.wb-d-factor-row b{color:#274c77}
#wb-detail .wb-d-factor-section .wb-d-factor-track{height:10px;background:#e8eef2}
#wb-detail .wb-d-factor-section .wb-d-factor-track>i{background:linear-gradient(90deg,#6ea4bc,#2d6887);transform-origin:left center}
@media(prefers-reduced-motion:no-preference){#wb-detail .wb-factors-awaiting .wb-d-factor-track>i{transform:scaleX(0)}}
#wb-detail .wb-d-factor-section .wb-d-factor>div:first-child>b{font-variant-numeric:tabular-nums}
.wb-d-score-note{font-size:12px;color:#718096;margin-top:10px}
</style>
<p class="wb-disclaimer">選股台專注市場選股與訊號；個人持股請到「持股」頁查看完整組合分析。進入選股台先顯示波段名單；其他分頁點到哪裡才讀哪一份已保存資料／推薦紀錄，不因切換分頁重新掃描市場。資料缺漏維持待確認，不以推測數字補足。</p>
</section>
<aside class="wb-drawer" id="wb-drawer" aria-hidden="true"><div class="wb-drawer-actions"><button type="button" id="wb-back" data-haptic>‹ 回到選股清單</button><button type="button" id="wb-close" aria-label="關閉" data-haptic>×</button></div><div id="wb-detail"></div></aside><div class="wb-mask" id="wb-mask" hidden></div>



<script>
(function(){
  var root=document.getElementById('stockbot-workbench'); if(!root) return;
  var initialTab=(root.dataset.initialTab||new URLSearchParams(location.search).get('tab')||'').trim();if(initialTab==='轉折')initialTab='籌碼';if(initialTab==='黑馬')initialTab='雷達';
  var state={rows:[],sources:{},personal:{},scoreChanges:[],scoreChangeSort:'score_desc',source:'波段',query:'',kind:'all',dir:'all',sort:'score',desc:true,filterOpen:false,marketOpen:false,timer:null,screenerRefreshTimer:null,review:null,reviewLoading:false,quoteLoading:false,quoteUpdatedAt:'',returnScroll:0,loadedSources:{},loadingSource:'',closingDrawer:false};
  var tabs=document.getElementById('wb-tabs'), scoreChangePanel=document.getElementById('wb-score-change-panel'), rowsEl=document.getElementById('wb-rows'), note=document.getElementById('wb-note'), count=document.getElementById('wb-count'), status=document.getElementById('wb-status'), drawer=document.getElementById('wb-drawer'), mask=document.getElementById('wb-mask');
  var wbLoadStartedAt=performance.now(), wbLoadClock=null, wbLoadFinished=false;
  var wbElapsed=document.createElement('span'); wbElapsed.className='wb-load-elapsed'; wbElapsed.textContent='載入 0.0 秒';
  if(status){status.insertAdjacentElement('afterend',wbElapsed);}
  function finishWorkbenchLoad(label){
    if(wbLoadFinished)return;wbLoadFinished=true;
    if(wbLoadClock)window.clearInterval(wbLoadClock);
    if(window.finishPageNavLoader)window.finishPageNavLoader();
    var sec=Math.max(0,(performance.now()-wbLoadStartedAt)/1000);
    if(wbElapsed)wbElapsed.textContent='實際耗時 '+sec.toFixed(2)+' 秒';
    if(label)console.info('[台股 BOT] 選股工作台首屏 '+label+'，耗時 '+sec.toFixed(2)+' 秒');
  }
  wbLoadClock=window.setInterval(function(){if(!wbLoadFinished&&wbElapsed)wbElapsed.textContent='載入 '+Math.max(0,(performance.now()-wbLoadStartedAt)/1000).toFixed(1)+' 秒';},100);
  function token(){try{return new URLSearchParams(location.search).get('t')||localStorage.getItem('stockbot_web_token')||''}catch(e){return ''}}
  function api(path){return path+(path.indexOf('?')>-1?'&':'?')+'fragment=1'+(token()?'&t='+encodeURIComponent(token()):'')}
  function esc(v){return String(v==null?'—':v).replace(/[&<>'"]/g,function(c){return({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'})[c]})}
  function pct(v){if(v==null||isNaN(v))return '<span class="wb-flat">—</span>';return '<span class="'+(v>0?'wb-up':v<0?'wb-down':'wb-flat')+'">'+(v>0?'+':'')+Number(v).toFixed(2)+'%</span>'}
  function money(v){return v==null?'—':Number(v).toLocaleString('zh-TW',{minimumFractionDigits:2,maximumFractionDigits:2})}
  function latestSourceDate(data){var sourceDates=Object.keys((data&&data.sources)||{}).map(function(k){var s=data.sources[k]||{};return s.date||s.computed_at||'';}).filter(Boolean);return sourceDates.length?sourceDates.sort().slice(-1)[0]:'未標日期';}
  function workbenchStatusText(data, marketOpen){return '最近資料：'+latestSourceDate(data)+'｜'+(marketOpen?'只更新目前可見標的，每 15 秒一次；排名仍依資料':'價格不再輪詢，固定使用已確認的正式收盤校正');}
  function isEtf(row){return row&&row.source==='ETF';}
  function sources(){var order=['波段','雷達','籌碼','成效','我的排行'];return order.filter(function(s){if(s==='成效')return true;if(s==='我的排行')return !!(state.personal&&Object.keys(state.personal.rank_summary||{}).length);return true;});}
  function renderTabs(){var list=sources();if(list.indexOf(state.source)<0)state.source=list[0]||'';tabs.innerHTML=list.map(function(s){var loaded=!!state.loadedSources[s];var n=s==='波段'?' <small>Beta</small>':s==='成效'||s==='我的排行'?'':(loaded?' <small>'+state.rows.filter(function(r){return r.source===s}).length+'</small>':'');return '<button type="button" class="'+(state.source===s?'on':'')+'" data-source="'+esc(s)+'">'+esc(s)+n+'</button>'}).join('');}
  function filtered(){var q=state.query.trim().toLowerCase();return state.rows.filter(function(r){var etf=r.source==='ETF';return (state.source==='全部'||r.source===state.source)&&(!q||[r.code,r.name,r.industry].join(' ').toLowerCase().indexOf(q)>-1)&&(state.kind==='all'||(state.kind==='etf'?etf:!etf))&&(state.dir==='all'||(state.dir==='up'&&Number(r.change_pct)>0)||(state.dir==='down'&&Number(r.change_pct)<0));}).sort(function(a,b){var av=sortValue(a),bv=sortValue(b);if(av==null||bv==null)return (av==null)-(bv==null);return state.desc?bv-av:av-bv;});}
  /* 排序要和畫面上看到的數字一致：雷達圓圈顯示的是 legacy_score，不是空的 score。沒有數字的一律排最後。 */
  function sortValue(r){
    var v=r.source==='雷達'&&state.sort==='score'?r.legacy_score:r[state.sort];
    if(v==null||v===''||!isFinite(Number(v)))return null;
    return state.sort==='radar_rank'?-Number(v):Number(v);
  }
  function syncSort(){
    var radar=state.source==='雷達',black=state.source==='黑馬';
    /* 黑馬、雷達不再用分數排：換分頁時回到各自的預設順序。 */
    if(state.sortSource!==state.source){state.sortSource=state.source;state.sort=radar?'radar_rank':black?'institutional_lots':'score';state.desc=true;}
    document.querySelectorAll('#wb-mobile-sort [data-sort]').forEach(function(b){
      var on=b.dataset.sort===state.sort;
      b.dataset.label=b.dataset.label||b.textContent;
      b.textContent=b.dataset.label+(on?(state.desc?' ↓':' ↑'):'');
      b.classList.toggle('on',on);
      if(b.dataset.sort==='radar_rank')b.hidden=!radar;
      if(b.dataset.sort==='score')b.hidden=radar||black;
    });
    /* 成效、我的排行沒有可排序的清單，不要留著沒作用的按鈕；外框樣式有 !important，只設 hidden 蓋不過 */
    var bar=document.getElementById('wb-mobile-sort');
    if(state.source==='成效'||state.source==='我的排行')bar.style.setProperty('display','none','important');else bar.style.removeProperty('display');
  }
  // 展開中、看得到的那幾檔才讀 K 線；點位由伺服器算好放在 data-plan。
  function swingCharts(){
    rowsEl.querySelectorAll('.sw-k[open]').forEach(function(box){
      if(box.dataset.mounted||!box.offsetParent)return;
      box.dataset.mounted='1';
      wbkMount(box,{url:api('/web/api/workbench/kline?code='+encodeURIComponent(box.dataset.code)+'&mode=stock'),mode:'swing',plan:JSON.parse(box.dataset.plan)});
      var flow=box.querySelector('[data-flow]');
      fetch(api('/web/api/workbench/swing-flow?code='+encodeURIComponent(box.dataset.code)),{credentials:'same-origin'}).then(function(r){if(!r.ok)throw new Error(r.status);return r.json();}).then(function(data){flow.innerHTML=data.html;}).catch(function(){flow.innerHTML='<small>法人買賣暫時讀不到，重開這頁再試一次。</small>';});
    });
  }
  rowsEl.addEventListener('toggle',function(e){if(e.target.classList.contains('sw-k'))swingCharts();},true);
  rowsEl.addEventListener('change',function(e){
    if(!e.target.classList.contains('sw-pick'))return;
    if(e.target.name==='sw-mode'){try{localStorage.setItem('stockbot_swing_mode',e.target.id);}catch(x){}}
    swingCharts();
  });
  // 「每月換」過去 14 年：點哪一年，下面就換那一年的數字
  function pickYear(e){
    var year=e.target.closest('[data-gm-year]');
    if(!year||e.type==='keydown'&&e.key!=='Enter'&&e.key!==' ')return;
    e.preventDefault();
    var card=year.closest('.sw-card');
    card.querySelectorAll('[data-gm-year]').forEach(function(x){x.classList.toggle('pk',x===year);});
    card.querySelector('[data-gm-at]').textContent=year.dataset.gmYear;
    card.querySelector('[data-gm-mine]').textContent=year.dataset.mine;
    card.querySelector('[data-gm-market]').textContent=year.dataset.market;
  }
  rowsEl.addEventListener('click',pickYear);rowsEl.addEventListener('keydown',pickYear);
  function showSwing(html){
    var picked=[].map.call(rowsEl.querySelectorAll('.sw-pick:checked'),function(x){return x.id;}),mode=new URLSearchParams(location.search).get('mode');
    if(!picked.length){try{picked=[mode?'sw-mode-'+mode:localStorage.getItem('stockbot_swing_mode')];}catch(e){}}
    rowsEl.innerHTML=html;
    picked.forEach(function(id){var x=id&&document.getElementById(id);if(x)x.checked=true;});
    swingCharts();window.sbLive(rowsEl,api);
  }
  // 頁面一直開著：過了更新時間就自己換新名單；正在看某一檔時不打斷
  function swingTick(){
    if(state.source==='波段'&&!document.hidden&&state.swingHtml&&Date.now()>=state.swingUntil&&!rowsEl.querySelector('.sw-k[open]'))renderSwing();
  }
  setInterval(swingTick,30000);document.addEventListener('visibilitychange',swingTick);
  document.addEventListener('stockbot:watch-imported',function(){state.swingHtml='';state.swingUntil=0;});
  function renderSwing(){
    count.textContent='';note.textContent='';status.textContent='波段清單';
    if(state.swingHtml&&!rowsEl.querySelector('#swing-list')){showSwing(state.swingHtml);}
    if(state.swingHtml&&Date.now()<state.swingUntil)return;
    if(!state.swingHtml)rowsEl.innerHTML='<div class="wb-empty" role="status">正在讀取波段清單…</div>';
    if(state.swingLoading)return;
    state.swingLoading=true;
    fetch(api('/web/api/workbench/swing'),{credentials:'same-origin',cache:'no-store'}).then(function(r){if(!r.ok)throw new Error(r.status);return r.json();}).then(function(data){
      state.swingLoading=false;state.swingUntil=Date.now()+data.fresh_seconds*1000;if(data.html===state.swingHtml&&rowsEl.querySelector('#swing-list'))return;state.swingHtml=data.html;if(state.source==='波段')showSwing(data.html);
    }).catch(function(){state.swingLoading=false;state.swingUntil=Date.now()+120000;if(state.source==='波段'&&!state.swingHtml)rowsEl.innerHTML='<div class="wb-empty">波段清單暫時讀不到，稍後再點一次。</div>';});
  }
  function reviewPct(v){return v==null?'待確認':(Number(v)>0?'+':'')+Number(v).toFixed(1)+'%';}
  function reviewRate(v){return v==null?'待確認':Number(v).toFixed(0)+'%';}
  function valueText(v,suffix){return v==null?'待確認':esc(v)+(suffix||'');}
  // 清單列的籌碼收合區塊。
  // 放在 <button> 外面而不是裡面——button 內不能放 details，
  // 放進去點擊會被 button 吃掉，而且是不合法的 HTML。
  function chipBlock(code){
    if(!code)return '';
    return '<details class="wb-chip-inline" data-chip-code="'+esc(code)+'">'
      +'<summary>套牢籌碼分布　<small>點開後載入</small></summary>'
      +'<div class="wb-chip-inline-body"><span class="wb-chip-dist-hint">'
      +'展開才估算大家的成本。</span></div></details>';
  }
  // toggle 事件不會冒泡，所以用捕獲階段委派；
  // 這樣清單重新渲染後也不必重新綁定每一列。
  if(rowsEl&&!rowsEl.dataset.chipBound){
    rowsEl.dataset.chipBound='1';
    rowsEl.addEventListener('toggle',function(e){
      var box=e.target;
      if(!box||!box.classList||!box.classList.contains('wb-chip-inline'))return;
      if(!box.open||box.dataset.loaded)return;
      box.dataset.loaded='1';
      var code=box.getAttribute('data-chip-code');
      var body=box.querySelector('.wb-chip-inline-body');
      body.textContent='計算中…';
      fetch(api('/web/api/chip-bins?code='+encodeURIComponent(code)),{credentials:'same-origin'})
        .then(function(r){if(!r.ok)throw new Error((r.status>=500?'伺服器暫時忙碌，請稍後再試':r.status===401||r.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理'));return r.text();})
        .then(function(html){body.innerHTML=html;})
        .catch(function(err){box.dataset.loaded='';
          body.textContent='籌碼分布載入失敗：'+(err&&err.message?err.message:err);});
    },true);
  }
  window.__wbOpenWorkbenchDetail=function(b){
    try{
      if(!b)return false;
      var row=b.dataset.rowKey?state.rows.find(function(x){return x.row_key===b.dataset.rowKey}):state.rows.find(function(x){return String(x.code)===String(b.dataset.code)&&String(x.source)===String(b.dataset.source)});
      if(!row)return false;
      showDetail(row);
      return false;
    }catch(err){
      console.error('workbench detail open error',err);
      var dr=document.getElementById('wb-drawer'),mk=document.getElementById('wb-mask'),hs=document.getElementById('wb-detail');
      if(dr){dr.classList.add('open');dr.setAttribute('aria-hidden','false');}
      if(mk)mk.hidden=false;
      if(hs)hs.innerHTML='<div class=\"wb-d-error\"><b>詳細資料開啟失敗</b><small>'+esc(err&&err.message?err.message:String(err))+'</small></div>';
      return false;
    }
  };
  function renderRichRow(r){
    var d=r.detail||{},highStatus=d.high_status&&d.high_status!=='待確認'?'<span class="wb-high-status">'+esc(d.high_status)+'</span>':'',breakout=d.breakout&&d.breakout!=='未建立突破標示'?'<span class="wb-breakout">'+esc(d.breakout)+'</span>':'';
    var amount=r.institutional_amount==null?null:Number(r.institutional_amount),inst=r.institutional_lots==null?'—':(r.institutional_lots>0?'+':'')+Number(r.institutional_lots).toLocaleString('zh-TW')+' 張';
    var legacyCaps=Array.isArray(r.caps)?r.caps:(r.category==='電子'?['25','25','20','20','10']:r.category==='傳產'?['20','25','25','20','10']:null),scoreParts=[];
    [['營收',r.rev,legacyCaps&&legacyCaps[0]],['估值',r.val,legacyCaps&&legacyCaps[1]],['產業',r.mom,legacyCaps&&legacyCaps[2]],['連續性',r.streak_score,legacyCaps&&legacyCaps[3]],['籌碼技術',r.chip,legacyCaps&&legacyCaps[4]]].forEach(function(x){if(x[1]!=null)scoreParts.push(x[0]+esc(x[1])+(x[2]?'/'+x[2]:''));});
    var basics=r.source==='雷達'?('法人近十日 '+valueText(r.institutional_lots,' 張')+(r.radar_state?'　'+esc(r.radar_state):'')):('營收年增 '+valueText(r.cum_yoy,'%')+'　PE '+valueText(r.pe)+'　PEG '+valueText(r.peg)+'　殖利率 '+valueText(r.yield,'%')+'　PB '+valueText(r.pb));
    var turnover=r.turnover==null?null:Number(r.turnover),trend=r.source==='雷達'?('連買 '+valueText(d.streak||r.up_streak,' 日')+'　量能 '+valueText(d.vol_ratio,' 倍')+'　成交金額 '+(turnover==null?'—':turnover.toFixed(1)+' 億')):('法人近十日 '+valueText(r.institutional_lots,' 張')+'　連買 '+valueText(r.buy_days||d.streak,' 日')+'　成交金額 '+(turnover==null?'—':turnover.toFixed(1)+' 億'));
    var quoteAge=r.quote_stale?'<span class="wb-quote-age">行情 '+esc(r.quote_date||'未確認')+'</span>':'';
    var flow=r.source==='轉折'?'<small class="wb-turning-flow '+esc(d.flow_key||'unknown')+'">'+esc(r.signal)+'</small>':quoteAge,radarRank=r.source==='雷達'?'<span class="wb-radar-rank">雷達第 '+esc(r.radar_rank||'—')+' 名</span>':'';
    var scoreHtml=r.source==='雷達'?'<b class="wb-radar-rule">排序依據</b><small class="wb-score-parts">突破／量能／法人連買／當日漲幅</small>':(r.category==='金融'&&r.score==null?'<b class="wb-score">金融股不評分</b><small class="wb-score-parts">舊版僅列事實供判讀</small>':(r.score==null?'<b class="wb-score">—</b><small class="wb-score-parts">舊版未提供評分拆解</small>':'<b class="wb-score">'+esc(r.score)+'<small>/100 分</small></b><small class="wb-score-parts">'+esc(r.score_policy||d.score_policy||(scoreParts.length?scoreParts.join(' · '):'舊版未提供評分拆解'))+'</small>'));
    var radarCriteria=r.source==='雷達'?'<small class="wb-radar-criteria">依突破、量能、法人連買與當日漲幅排序</small>':'';
    var macdLabel=(r.macd_cross||'');
    var macdClass=macdLabel==='MACD 金叉'?'up':(macdLabel==='MACD 死叉'?'down':'flat');
    var cleanSignal=String(r.signal||'').replace(/(?:・)?MACD (?:金叉|死叉)/g,'').replace(/^・|・$/g,'').trim();
    var signalBlock=cleanSignal?'<span class="wb-signal"><b>'+esc(cleanSignal)+'</b><small>'+valueText(r.turnover,' 成交額')+'</small></span>':'<span class="wb-signal"></span>';
    var macdTag=macdLabel?'<span class="wb-macd '+macdClass+'">'+esc(macdLabel)+'</span>':'';
    var chaseTag=r.chase_risk?'<span class="wb-chase-warning">'+esc(r.chase_risk)+'</span>':'';
    var arrived=arrivalsBySource.get(r.source)?.has(String(r.code));
    var reasons=Array.from(new Set([d.breakout==='未建立突破標示'?'':d.breakout, d.high_status==='待確認'?'':d.high_status, macdLabel, cleanSignal].filter(Boolean)));
    var arrival=arrived?'<small class="wb-radar-reason">新入榜 · '+esc(reasons.join(' · ')||r.radar_state||'這批資料未附入榜原因')+'</small>':'';
    return '<div class="wb-row-wrap"><button type="button" class="wb-row wb-rich-row" onclick="return false"'+(arrived?' data-wb-new'+(r.source==='雷達'?' data-radar-new':''):'')+' data-code="'+esc(r.code)+'" data-source="'+esc(r.source)+'" data-row-key="'+esc(r.row_key||'')+'"><span class="wb-row-main"><span class="wb-tag '+esc(r.source)+'">'+esc(r.source)+'</span>'+radarRank+'<b class="wb-name">'+esc(r.code)+'　'+esc(r.name)+'</b>'+highStatus+breakout+macdTag+chaseTag+arrival+'<small class="wb-industry">'+esc(r.industry)+'</small>'+flow+radarCriteria+'<small class="wb-fact-line">'+basics+'</small><small class="wb-fact-line">'+trend+'</small></span><span class="wb-score-block">'+scoreHtml+'</span><span class="wb-price-block"><b class="wb-num">'+money(r.price)+'</b><small>'+pct(r.change_pct)+'</small></span><span class="wb-institutional wb-num"><b>'+esc(inst)+'</b><small>法人近十日</small></span>'+signalBlock+'<span>›</span></button>'+chipBlock(r.code)+'</div>'
  }
  function renderTurningRow(r){
    var d=r.detail||{},state=d.state||'observing',stateLabel=state==='invalid'?'失敗':(state==='confirmed'?'已確認':'觀察中'),invalidReasons=Array.isArray(d.invalid_reasons)?d.invalid_reasons.filter(Boolean):[],reasons=(state==='invalid'&&invalidReasons.length?invalidReasons:(Array.isArray(d.reasons)?d.reasons:[])),reason=(state==='invalid'?(invalidReasons[0]||d.state_reason||'原始資料尚未提供具體失敗原因'):(d.state_reason||'轉折細節資料不足'));
    var flow=d.flow||r.signal||'方向不明',flowClass=state==='invalid'?'invalid':(d.flow_key||'unknown'),lots=r.institutional_lots==null?'法人張數未提供':(Number(r.institutional_lots)>0?'買超 ':'賣超 ')+(Number(r.institutional_lots)>0?'+':'')+Number(r.institutional_lots).toLocaleString('zh-TW')+' 張';
    var support=d.support==null?'未建立':money(d.support),resistance=d.resistance==null?'近60日創高':money(d.resistance),volume=d.vol_ratio==null?'資料未提供':Number(d.vol_ratio).toFixed(1)+' 倍',reasonList=reasons.slice(0,3).map(function(x){return '<li>'+esc(x)+'</li>';}).join('');
    function colourBuySell(value){var safe=esc(String(value||''));return safe.replace(/(買超\s*[+\-]?[\d,]+(?:\.\d+)?\s*張)/g,'<em class="wb-inst-buy">$1</em>').replace(/(賣超\s*[+\-]?[\d,]+(?:\.\d+)?\s*張)/g,'<em class="wb-inst-sell">$1</em>');}
    function factFor(label){var found=(Array.isArray(d.reasons)?d.reasons:[]).find(function(item){return String(item||'').indexOf(label+'由前')===0;});return found?String(found):'';}
    function institutionLine(label){var raw=factFor(label);if(!raw)return '';return '<div class="wb-turning-inst-line"><strong>'+esc(label)+'</strong><span>'+colourBuySell(raw.slice(label.length))+'</span></div>';}
    var individualLines=['外資','投信','自營商'].map(institutionLine).filter(Boolean).join('');
    var totalFact=(Array.isArray(d.reasons)?d.reasons:[]).find(function(item){return String(item||'').indexOf('三大法人今日')===0;});
    var judgement='';
    if(state==='invalid'){
      judgement='<section class="wb-turning-reason wb-turning-failure-reason"><b>具體失敗原因</b><span>'+esc(reason)+'</span></section>';
    }else if(individualLines||totalFact){
      judgement='<section class="wb-turning-reason wb-turning-judgement"><b>目前判讀</b><div class="wb-turning-inst-lines">'+individualLines+(totalFact?'<div class="wb-turning-inst-total"><strong>三大法人</strong><span>'+colourBuySell(String(totalFact).slice('三大法人'.length)).replace(/；/g,' <i>｜</i> ')+'</span></div>':'')+'</div></section>';
    }else{
      judgement='<section class="wb-turning-reason"><b>目前判讀</b><span>'+esc(reason)+'</span></section>';
    }
    return '<div class="wb-row-wrap"><button type="button" class="wb-row wb-turning-row" onclick="return false" data-code="'+esc(r.code)+'" data-source="轉折"><span class="wb-turning-card"><span class="wb-turning-top"><span class="wb-turning-title"><span class="wb-tag 轉折">轉折</span><b class="wb-name">'+esc(r.code)+'　'+esc(r.name)+'</b><span class="wb-turning-flow '+esc(flowClass)+'">'+esc(state==='invalid'?'失敗／'+flow:flow+'／'+stateLabel)+'</span></span><span class="wb-turning-price"><b>'+money(r.price)+'</b><small>'+pct(r.change_pct)+'</small></span></span><span class="wb-turning-facts"><span><small>法人淨額</small><b>'+esc(lots)+'</b></span><span><small>法人共識</small><b>'+esc(d.consensus||'未提供')+'</b></span><span><small>量能</small><b>'+esc(volume)+'</b></span><span><small>支撐／壓力</small><b>'+esc(support)+' ／ '+esc(resistance)+'</b></span></span>'+judgement+(reasonList?'<ul class="wb-turning-reasons"><li class="wb-turning-reasons-title">'+(state==='invalid'?'失效條件明細':'條件明細')+'</li>'+reasonList+'</ul>':'')+'</span><span class="wb-row-chevron">›</span></button>'+chipBlock(r.code)+'</div>';
  }
  function renderChipRow(r){
    var d=r.detail||{},split=[];
    if(d.trust_lots!=null) split.push('投信 '+(Number(d.trust_lots)>0?'+':'')+Number(d.trust_lots).toLocaleString('zh-TW')+' 張');
    if(d.foreign_lots!=null) split.push('外資 '+(Number(d.foreign_lots)>0?'+':'')+Number(d.foreign_lots).toLocaleString('zh-TW')+' 張');
    if(d.group_lots!=null) split.push('同向法人 '+(Number(d.group_lots)>0?'+':'')+Number(d.group_lots).toLocaleString('zh-TW')+' 張');
    var days=d.hit_days!=null&&d.total_days!=null?('近 '+esc(d.hit_days)+'／'+esc(d.total_days)+' 日同向'):'',amount=d.amount_billion!=null?Number(d.amount_billion).toFixed(2)+' 億':'',sourceNote=split.length?'':'舊資料正在重建法人拆分';
    var signal=String(r.signal||''),directionClass=signal==='買轉賣'?'chip-buy-to-sell':signal==='賣轉買'?'chip-sell-to-buy':'chip-neutral';
    return '<div class="wb-chip-card"><button type="button" class="wb-row wb-chip-row" data-code="'+esc(r.code)+'" data-source="籌碼"><span class="wb-row-main"><span class="wb-tag 籌碼">籌碼</span><b class="wb-name">'+esc(r.code)+'　'+esc(r.name)+'</b><small class="wb-chip-direction '+directionClass+'">方向變化：'+esc(signal||'籌碼異動')+'</small><small class="wb-chip-note">'+esc(d.plain_note||'依已保存法人資料整理')+'</small><small class="wb-chip-split">'+esc(split.join('　')||sourceNote)+'</small></span><span class="wb-chip-amount"><b>'+(r.price==null?'資料價格 —':money(r.price))+'</b><small>最新資料價格</small></span><span class="wb-chip-meta"><b>'+(r.score==null?'綜合分數：不評分':esc(r.score))+'</b><small>'+esc(days||'已保存資料')+'　'+esc(amount||'金額未提供')+'</small></span><span>›</span></button><div class="wb-chip-chart"><button type="button" class="wb-chip-chart-btn" data-chip-chart="institutional" data-code="'+esc(r.code)+'">📊 查看近20日法人圖表</button><div class="wb-chip-chart-host" hidden></div></div></div>';
  }
  function institutionalHistoryUrl(code){
    return api('/web/api/workbench/strategy-detail?code='+encodeURIComponent(code)+'&kind=institutional');
  }
  function bindChipCharts(){
    rowsEl.querySelectorAll('[data-chip-chart]').forEach(function(btn){
      btn.addEventListener('click',function(ev){
        ev.preventDefault();ev.stopPropagation();
        var wrap=btn.parentElement,host=wrap.querySelector('.wb-chip-chart-host');
        if(!host)return;
        if(!host.hidden){host.hidden=true;btn.textContent='查看近20日法人圖表';return;}
        host.hidden=false;
        btn.textContent='隱藏近20日法人圖表';
        var code=btn.dataset.code;
        window.StockBotInstitutionalChart.load(host,code,institutionalHistoryUrl(code));
      });
    });
  }
  function renderEtfRow(r){
    var d=r.detail||{},score=r.score==null?null:Number(r.score),period=d.period_label||r.metric_label||'既有比較期間',returnPct=d.return_pct!=null?Number(d.return_pct):Number(r.return_pct),excess=d.excess_pct!=null?Number(d.excess_pct):Number(r.excess_pct),yieldPct=d.annualized_yield_pct==null?null:Number(d.annualized_yield_pct);
    function signed(v,suffix){return v==null||isNaN(v)?'尚無資料':(v>0?'+':'')+Number(v).toFixed(1)+(suffix||'%');}
    // 年化殖利率要官方除息紀錄涵蓋約 11 個月以上才給值，
    // 原本 null 就整格不顯示，畫面一片空白，看起來像所有 ETF 都不配息。
    // 改成退一步顯示實際觀察到的配息率，並標明涵蓋期間不足以年化。
    function yieldCell(){
      var obs=d.observed_yield_pct==null?null:Number(d.observed_yield_pct);
      var days=d.yield_coverage_days==null?null:Number(d.yield_coverage_days);
      var st=String(d.yield_status||'');
      if(yieldPct!=null&&!isNaN(yieldPct)){
        return '<span class="wb-etf-metric"><small>年化配息殖利率</small><b>'+esc(signed(yieldPct,'%'))+'</b></span>';
      }
      if(st==='non_distributing'){
        return '<span class="wb-etf-metric"><small>配息</small><b>不配息</b></span>';
      }
      if(obs!=null&&!isNaN(obs)){
        var months=days?Math.max(1,Math.round(days/30)):null;
        return '<span class="wb-etf-metric"><small>近期配息率'+(months?('（僅'+months+'個月）'):'')+'</small><b>'+esc(signed(obs,'%'))+'</b></span>';
      }
      return '<span class="wb-etf-metric"><small>年化配息殖利率</small><b>官方紀錄不足</b></span>';
    }
    var metrics='<span class="wb-etf-metric"><small>價格報酬</small><b class="'+(returnPct>0?'wb-up':returnPct<0?'wb-down':'wb-flat')+'">'+esc(signed(returnPct,'%'))+'</b></span>'+'<span class="wb-etf-metric"><small>相對同期大盤</small><b class="'+(excess>0?'wb-up':excess<0?'wb-down':'wb-flat')+'">'+esc(signed(excess,' 個百分點'))+'</b></span>'+yieldCell();
    var comment=d.comment||r.signal||'尚無原始評論',range=(d.start_date||d.end_date)?('比較區間：'+(d.start_date||'—')+' 至 '+(d.end_date||'—')):period;
    return '<button type="button" class="wb-row wb-etf-row" data-code="'+esc(r.code)+'" data-source="ETF" data-row-key="'+esc(r.row_key||'')+'"><small class="wb-etf-period-title">'+esc(period)+'</small><span class="wb-etf-top"><span class="wb-etf-title"><span class="wb-tag ETF">ETF</span><b class="wb-name">'+esc(r.code)+'　'+esc(r.name)+'</b><small class="wb-industry">'+esc(r.industry)+'</small></span><span class="wb-etf-score"><small>排名分數</small><b>'+(score==null?'尚無資料':esc(score.toFixed(1)))+(score==null?'':'<em> 分</em>')+'</b></span></span>'+(d.score_breakdown?('<small class="wb-etf-breakdown">'+esc(d.score_breakdown)+'</small>'):'')+'<span class="wb-etf-metrics">'+metrics+'</span><p class="wb-etf-comment"><small>原始評論</small>'+esc(comment)+'</p><small class="wb-etf-period-note">'+esc(range)+'</small></button>';
  }
  function renderHoldingRow(r){var d=r.detail||{},shares=Number(d.position_shares||0),score=r.score!=null?Number(r.score):null,scoreText=score==null?'未評分':'綜合 '+score.toFixed(0)+' 分',scoreClass=score==null?'wb-flat':'wb-score',weight=r.weight!=null?Number(r.weight):null,wd=r.weight_delta!=null?Number(r.weight_delta):null,wdText=wd==null?'':(wd>0?'↑ '+wd.toFixed(2)+'%':wd<0?'↓ '+Math.abs(wd).toFixed(2)+'%':'→ 0.00%'),wdClass=wd==null?'wb-flat':wd>0?'wb-up':wd<0?'wb-down':'wb-flat',price=r.price!=null?money(r.price):'—',today=r.change_pct!=null?pct(r.change_pct):'—';return '<button type="button" class="wb-row wb-holding-row" data-code="'+esc(r.code)+'" data-source="'+esc(r.source)+'"><span class="wb-row-main"><span class="wb-tag 持股">持股</span><b class="wb-name">'+esc(r.code)+'　'+esc(r.name)+'</b><small class="wb-industry">個人庫存</small><small class="wb-fact-line">持有 '+shares.toLocaleString('zh-TW')+' 股　今日 '+esc(today)+'</small></span><span class="wb-holding-weight"><b>'+(weight==null?'—':weight.toFixed(1)+'%')+'</b><small>目前權重</small><em class="'+wdClass+'">'+esc(wdText)+'</em></span><span class="wb-holding-price"><b>'+esc(price)+'</b><small>'+esc(scoreText)+'</small></span><span>›</span></button>';}function wbxLots(v){var n=Number(v);if(v==null||!isFinite(n))return '—';var a=Math.abs(Math.round(n)).toLocaleString('zh-TW');return n>0?'+'+a:n<0?'−'+a:'0';}
  function wbxTone(v){var n=Number(v);return n>0?'wbx-up':n<0?'wbx-down':'wbx-flat';}
  function wbxChg(v){var n=Number(v);if(v==null||!isFinite(n))return '';return '<small class="'+wbxTone(n)+'">'+(n>0?'▲':n<0?'▼':'')+Math.abs(n).toFixed(2)+'%</small>';}
  function wbxMd(t){var m=String(t||'').match(/(\d{4})[-\/]?(\d{2})[-\/]?(\d{2})/);return m?Number(m[2])+'/'+Number(m[3]):(t?String(t):'');}
  function wbxMatch(r){var q=String(state.query||'').trim().toLowerCase();return !q||[r.code,r.name,r.industry].join(' ').toLowerCase().indexOf(q)>-1;}
  function wbxBind(){
    if(rowsEl.dataset.wbxBound)return;
    rowsEl.dataset.wbxBound='1';
    rowsEl.addEventListener('click',function(e){
      var act=e.target.closest&&e.target.closest('[data-wbx]');
      if(act){
        e.preventDefault();
        var k=act.getAttribute('data-wbx'),v=act.getAttribute('data-v');
        if(k==='turn-state')state.wbxTurnState=v;
        else if(k==='chip-group')state.wbxChipGroup=v;
        else if(k==='chip-view')state.wbxChipView=v;
        else if(k==='more')state['wbxMore'+v]=true;
        render();
        return;
      }
      var card=e.target.closest&&e.target.closest('.wbx-card');
      if(!card)return;
      var row=card.dataset.rowKey?state.rows.find(function(x){return x.row_key===card.dataset.rowKey;}):state.rows.find(function(x){return String(x.code)===card.dataset.code&&x.source===card.dataset.source;});
      if(row){e.preventDefault();showDetail(row);}
    });
  }
  function wbxTurnRow(r,maxAbs){
    var d=r.detail||{},total=Number(r.institutional_lots)||0,state=d.state||'observing',score=Math.max(0,Math.min(5,Math.round(Number(r.turning_score)||0)));
    var facts=[],reasons=Array.isArray(d.reasons)?d.reasons:[];
    if(String(d.breakout||'').indexOf('突破')===0)facts.push('價格創新高');
    reasons.forEach(function(t){
      t=String(t||'');
      if(t.indexOf('收盤')===0&&t.indexOf('站回')>0)facts.push('站回月線');
      else if(t.indexOf('收盤')===0&&t.indexOf('跌破20日均線')>0)facts.push('跌破月線');
      else if(t.indexOf('連續上漲')===0)facts.push(t.replace('連續上漲 ','連漲 '));
      else if(t.indexOf('連續下跌')===0)facts.push(t.replace('連續下跌 ','連跌 '));
      else if(t.indexOf('成交量約為')===0){var m=t.match(/([0-9.]+) 倍/);if(m&&Number(m[1])>=1.3)facts.push('量 '+m[1]+'×');}
    });
    var tag=state==='invalid'?((d.invalid_reasons&&d.invalid_reasons[0])||d.state_reason||'已失效'):(facts.slice(0,3).join(' · ')||String(d.flow||''));
    var w=Math.max(6,Math.round(Math.sqrt(Math.abs(total)/(maxAbs||1))*100));
    var ring=state==='invalid'?'<span class="wbx-ring wbx-ring-off"><i>失效</i></span>':'<span class="wbx-ring" style="--p:'+(score*20)+'"><i>'+score+'</i></span>';
    return '<button type="button" class="wbx-card wbx-row wbx-'+state+'" data-code="'+esc(r.code)+'" data-source="轉折" data-row-key="'+esc(r.row_key||'')+'">'
      +ring
      +'<span class="wbx-main"><span class="wbx-nm"><b>'+esc(r.name)+'</b><small>'+esc(r.code)+'</small></span><span class="wbx-tg">'+esc(tag)+'</span></span>'
      +'<span class="wbx-flowb"><em class="'+wbxTone(total)+'">'+wbxLots(total)+' 張</em><span class="wbx-bar"><i class="'+(total>0?'wbx-bar-up':'wbx-bar-down')+'" style="width:'+w+'%"></i></span></span>'
      +'<span class="wbx-px"><span class="wbx-lim" data-lim="'+(window.sbLimit?window.sbLimit(r.price,r.change_pct,r.code):'')+'"><b>'+(Number(r.price)>=1000?Number(r.price).toLocaleString('zh-TW',{maximumFractionDigits:0}):money(r.price))+'</b>'+wbxChg(r.change_pct)+'</span></span>'
      +'</button>';
  }
  function renderTurningGrouped(){
    wbxBind();
    var all=state.rows.filter(function(r){return r.source==='轉折';});
    var meta=state.sources['轉折']||{};
    if(!all.length){
      rowsEl.innerHTML='<div class="wbx-empty"><b>目前沒有轉折資料</b><small>收盤後法人資料整理完成就會出現；剛收盤的話，過幾分鐘再重新整理。</small></div>';
      count.textContent='';return;
    }
    var counts={confirmed:0,observing:0,invalid:0};
    all.forEach(function(r){var k=(r.detail||{}).state||'observing';if(counts[k]!=null)counts[k]++;});
    var st=state.wbxTurnState;
    if(!st||!counts[st])st=counts.confirmed?'confirmed':counts.observing?'observing':'invalid';
    var inSt=all.filter(function(r){return ((r.detail||{}).state||'observing')===st&&wbxMatch(r);});
    var order=function(a,b){return Number(b.turning_score||0)-Number(a.turning_score||0)||Math.abs(Number(b.institutional_lots||0))-Math.abs(Number(a.institutional_lots||0));};
    var ups=inSt.filter(function(r){return Number(r.institutional_lots)>0;}).sort(order);
    var downs=inSt.filter(function(r){return Number(r.institutional_lots)<0;}).sort(order);
    var maxAbs=1;inSt.forEach(function(r){maxAbs=Math.max(maxAbs,Math.abs(Number(r.institutional_lots)||0));});
    var instDate=wbxMd(meta.date||(all[0].detail||{}).source_date);
    var pDates={};all.forEach(function(r){var p=(r.detail||{}).price_date;if(p)pDates[p]=1;});
    var pList=Object.keys(pDates).sort(),pTxt=pList.length?wbxMd(pList[pList.length-1]):'';
    var oldPrice=pList.length&&instDate&&wbxMd(pList[0])!==instDate;
    var stLabels={confirmed:'已確認',observing:'觀察中',invalid:'已失效'};
    var stHelp={confirmed:'法人、價格、量能多項同時轉向。圓圈是符合幾項轉折條件（滿分 5）；長條是三大法人今天買賣超的大小。',observing:'已有部分改變，還沒到確認門檻。圓圈是符合幾項條件（滿分 5）。',invalid:'原本的轉折被目前價格走勢否定，僅供參考。'};
    var tabs=['confirmed','observing','invalid'].map(function(k){return '<button type="button" data-wbx="turn-state" data-v="'+k+'" class="wbx-tab'+(k===st?' wbx-cur':'')+'">'+stLabels[k]+'<b>'+counts[k]+'</b></button>';}).join('');
    var cap=state.wbxMoreTurn?9999:10;
    function section(label,cls,xs){
      if(!xs.length)return '';
      var shown=xs.slice(0,cap);
      return '<div class="wbx-sec"><b class="'+cls+'">'+label+'</b><span>'+xs.length+' 檔</span></div><div class="wbx-list">'+shown.map(function(r){return wbxTurnRow(r,maxAbs);}).join('')+'</div>';
    }
    var body=section('法人買超','wbx-up',ups)+section('法人賣超','wbx-down',downs);
    if(!body)body='<div class="wbx-empty"><b>這一類目前沒有標的</b><small>換上面的分頁看看。</small></div>';
    var rest=(ups.length>cap?ups.length-cap:0)+(downs.length>cap?downs.length-cap:0);
    var more=(!state.wbxMoreTurn&&rest>0)?'<button type="button" class="wbx-more" data-wbx="more" data-v="Turn">顯示其餘 '+rest+' 檔</button>':'';
    rowsEl.innerHTML='<section class="wbx-panel">'
      +'<header class="wbx-hd"><h3>轉折觀察</h3><p>法人資料 <b>'+esc(instDate||'—')+'</b> · 收盤價 <b>'+esc(pTxt||'—')+'</b>'+(oldPrice?' <span class="wbx-warn">部分價格較舊</span>':'')+'<br>法人買賣方向和前 5 日平均不同，再對照價格與量能。'+(meta.gap?'<br><span class="wbx-warn">'+esc(meta.gap)+'</span>':'')+'</p></header>'
      +'<div class="wbx-tabs">'+tabs+'</div>'
      +'<p class="wbx-help">'+stHelp[st]+'</p>'
      +body+more
      +'</section>';
    count.textContent='';
  }
  var WBX_CHIP_GROUPS=[['外資投信同買','同買'],['投信認養','投信買'],['外資認養','外資買'],['突變','換方向'],['投信調節','投信賣'],['外資投信同賣','同賣']];
  /* 避雷：中兩個以上警訊才有字，內容由 caution.py 算好。 */
  function wbxCaution(r){return r.caution?'<span class="wbx-cau"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4 2.8 20h18.4z"/><path d="M12 10.5v4M12 17.4v.1"/></svg>'+esc(r.caution.text)+'</span>':'';}
  /* 規則卡片：放在名單下面，一步一句話，條件做成小標籤。 */
  function wbxRules(steps){
    return '<section class="wbx-rules"><h4>規則</h4>'+steps.map(function(s){
      return '<div class="wbx-step"><i>'+s.key+'</i><div><b>'+s.title+'</b>'+(s.text?'<p>'+s.text+'</p>':'')
        +(s.boxes?'<div class="wbx-fac">'+s.boxes.map(function(x){return '<div><b>'+x[0]+'</b><small>'+x[1]+'</small></div>';}).join('')+'</div>':'')
        +(s.chips?'<div class="wbx-chips">'+s.chips.map(function(x){return '<span>'+x+'</span>';}).join('')+'</div>':'')+'</div></div>';}).join('')+'</section>';
  }
  var WBX_CAUTION_STEP={key:'雷',title:'有警訊會標出來',text:'中兩項以上才標。過去這種股票平均每月比一般股票少賺 0.6% 到 0.9%，只是提醒，不會從名單拿掉。',chips:['近三個月營收年增排最後 20%','營收離一年高點最遠的 20%','近八季有三季以上虧損','股價離一年高點最遠的 20%']};
  var WBX_RADAR_RULES=[
    {key:'找',title:'先從全市場找 240 檔',text:'成交金額大、漲幅前面的先挑出來，再一檔一檔檢查。',chips:['電子股成交 1 億以上','其他股票 3 千萬以上']},
    {key:'選',title:'三個都符合才列',boxes:[['創新高','超過前 20 或 60 天最高'],['沒漲太多','當天漲不到 3%'],['沒爆量','不到平均量的 1.5 倍']]},
    {key:'問',title:'漲超過 3% 為什麼不列？',text:'回測裡當天漲越多、量越大的，之後表現越差。3% 是看過過去資料後畫的線，不是超過就一定跌。'},
    {key:'排',title:'成交金額大的排前面',text:'盤中的量還沒走完，名單會變，看收盤後的比較準。',chips:['通常一天 2 檔左右','有時一檔都沒有']},
    {key:'比',title:'比亂買好，但沒贏大盤',text:'過去五年每檔抱 60 天，平均一年約 14%，同期大盤含息約 19%。'},
    WBX_CAUTION_STEP];
  var WBX_CHIP_RULES=[
    {key:'買',title:'誰在持續買',boxes:[['同買','外資和投信都在買'],['投信買','10 天裡至少買 6 天'],['外資買','近 10 天持續買']],text:'回測裡「同買」最好，但多半是因為裡面大型股多。外資也可能是跟著指數或 ETF 調整。'},
    {key:'變',title:'今天突然換方向',text:'最新一天的買賣和前 5 天平均相反，或突然放大。看不出接下來會漲或跌。'},
    {key:'賣',title:'誰在持續賣',text:'回測裡這些股票後來沒有比較差，不用看到就急著賣。'},
    {key:'排',title:'金額大的排前面',text:'長條越長，買賣的金額越大。'},
    WBX_CAUTION_STEP];
  function wbxChipRow(r,group,i,maxAmt){
    var d=r.detail||{},sell=group==='投信調節'||group==='外資投信同賣';
    var nm='<span class="wbx-nm"><b>'+esc(r.name)+'</b><small>'+esc(r.code)+'</small></span>';
    if(group==='突變'){
      var ev=String(d.event_type||r.signal||'方向變化'),tone=wbxTone(r.institutional_lots);
      var ratio=Number(d.magnitude_ratio),note=ratio>=20?'量遠高於前 5 日平均':ratio>=2.5?'量約前 5 日平均的 '+ratio.toFixed(1)+' 倍':'';
      var inv='外資 '+wbxLots(d.foreign_lots)+' · 投信 '+wbxLots(d.trust_lots)+' · 自營 '+wbxLots(d.dealer_lots);
      return '<button type="button" class="wbx-card wbx-crow wbx-shiftrow" data-code="'+esc(r.code)+'" data-source="籌碼">'
        +'<span class="wbx-rk"><i class="'+tone+'"></i></span>'
        +'<span class="wbx-main">'+nm+'<span class="wbx-tg">'+esc(inv)+'</span>'+(note?'<span class="wbx-tg">'+esc(note)+'</span>':'')+wbxCaution(r)+'</span>'
        +'<span class="wbx-amt"><b class="'+tone+'">'+esc(ev)+'</b><small>今日合計 '+wbxLots(r.institutional_lots)+' 張</small></span>'
        +'</button>';
    }
    var total=Number(d.total_days)||10,hit=Math.max(0,Math.min(total,Number(d.hit_days)||0)),sq='';
    if(d.hit_days!=null){for(var k=0;k<total;k++)sq+='<s class="'+(k<hit?(sell?'dn':'up'):'')+'"></s>';}
    var amt=d.amount_billion==null?null:Math.abs(Number(d.amount_billion));
    var w=amt==null?0:Math.max(4,Math.round(amt/(maxAmt||1)*100));
    var lotsTxt='';
    if(group==='外資投信同買'||group==='外資投信同賣')lotsTxt='外資 '+wbxLots(d.foreign_lots)+' · 投信 '+wbxLots(d.trust_lots)+' 張';
    else if(group==='投信認養'||group==='投信調節')lotsTxt='投信 '+wbxLots(d.trust_lots!=null?d.trust_lots:r.institutional_lots)+' 張';
    else lotsTxt='外資 '+wbxLots(d.foreign_lots!=null?d.foreign_lots:r.institutional_lots)+' 張';
    return '<button type="button" class="wbx-card wbx-crow" data-code="'+esc(r.code)+'" data-source="籌碼">'
      +'<span class="wbx-rk'+(i<3?' top':'')+'">'+(i+1)+'</span>'
      +'<span class="wbx-main">'+nm
      +'<span class="wbx-cbar"><i class="'+(sell?'wbx-bar-down':'wbx-bar-up')+'" style="width:'+w+'%"></i></span>'
      +'<span class="wbx-dots">'+sq+(d.hit_days!=null?'<em>'+hit+'/'+total+' 天</em>':'')+'</span>'
      +'<span class="wbx-tg">'+esc(lotsTxt)+'</span>'+wbxCaution(r)+'</span>'
      +'<span class="wbx-amt">'+(amt==null?'':'<b class="'+(sell?'wbx-down':'wbx-up')+'">'+amt.toFixed(amt>=100?0:1)+'<u> 億</u></b>')+'<small>近 10 日淨'+(sell?'賣':'買')+'</small></span>'
      +'</button>';
  }
  function wbxSign(v){var n=Number(v);if(v==null||!isFinite(n))return '—';return (n>0?'+':n<0?'−':'')+Math.abs(Math.round(n))+'%';}
  function wbxSparkSvg(c){
    var w=64,h=24,lo=Math.min.apply(null,c),hi=Math.max.apply(null,c),rg=(hi-lo)||1;
    var pts=c.map(function(v,i){return (i*(w-2)/(c.length-1)+1).toFixed(1)+','+(h-3-(v-lo)/rg*(h-6)).toFixed(1);}).join(' ');
    return '<svg width="'+w+'" height="'+h+'" viewBox="0 0 '+w+' '+h+'"><polyline points="'+pts+'" fill="none" stroke="'+(c[c.length-1]>=c[0]?'var(--wbx-up)':'var(--wbx-down)')+'" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"/></svg>';
  }
  /* 評分用的月線不含當天；列表顯示改用「含當天」的月線，才會和內頁 K 線一致。評分不受影響。 */
  function wbxGapFix(h,c){
    if(!c||c.length!==20)return;
    var card=h.closest('.wbx-rich'),cell=card&&card.querySelector('[data-wbx-gap]');if(!cell)return;
    var avg=c.reduce(function(a,b){return a+Number(b);},0)/20,gap=(Number(c[19])/avg-1)*100;
    if(isFinite(gap))cell.textContent=(gap>0?'+':'')+gap.toFixed(1)+'%';
  }
  function wbxSparkLoad(){
    var cache=state.wbxSpark=state.wbxSpark||{},asked=state.wbxSparkAsked=state.wbxSparkAsked||{};
    function paint(){[].slice.call(rowsEl.querySelectorAll('.wbx-spk')).forEach(function(h){var c=cache[h.getAttribute('data-code')];if(c&&c.length>=5)h.innerHTML=wbxSparkSvg(c);wbxGapFix(h,c);});}
    paint();
    var need=[];[].slice.call(rowsEl.querySelectorAll('.wbx-spk')).forEach(function(h){var c=h.getAttribute('data-code');if(!(c in cache)&&!asked[c]&&need.indexOf(c)<0)need.push(c);});
    need=need.slice(0,40);
    if(!need.length)return;
    need.forEach(function(c){asked[c]=1;});
    fetch(api('/web/api/workbench/sparklines?codes='+encodeURIComponent(need.join(','))),{credentials:'same-origin',headers:{Accept:'application/json'}})
      .then(function(r){return r.json();})
      .then(function(j){var s=(j&&j.series)||{};need.forEach(function(c){cache[c]=s[c]||[];});paint();})
      .catch(function(){need.forEach(function(c){delete asked[c];});});
  }
  function wbxRichRow(r){
    var d=r.detail||{},isBh=r.source==='黑馬',cells,tags=[],rs=null;
    function cell(a,b){return '<span><em>'+a+'</em><b>'+b+'</b></span>';}
    if(isBh){
      var ry=d.revenue_yoy!=null?d.revenue_yoy:r.cum_yoy;
      cells=cell('營收年增',wbxSign(ry))+cell('殖利率',r.yield==null?'—':Number(r.yield).toFixed(1)+'%')+cell('本益比',r.pe==null?'—':Number(r.pe).toFixed(1));
      if(d.breakout)tags.push('<span class="gold">'+esc(d.breakout)+'</span>');
      var st=d.raw_radar_state||r.radar_state;if(st)tags.push('<span>'+esc(st)+'</span>');
    }else{
      rs=d.radar_score||null;
      var dist=rs&&rs.dist20_pct!=null?Number(rs.dist20_pct):null;
      cells=cell('量能',d.vol_ratio==null?'—':Number(d.vol_ratio).toFixed(1)+'×')+'<span><em>離月線</em><b data-wbx-gap>'+(dist==null?'—':(dist>0?'+':'')+dist.toFixed(1)+'%')+'</b></span>'+cell('連漲',r.up_streak==null?'—':esc(r.up_streak)+' 日');
      if(rs&&rs.breakout_type&&rs.breakout_type!=='未確認突破')tags.push('<span class="gold">'+esc(rs.breakout_type)+'</span>');
      if(r.radar_state)tags.push('<span>'+esc(r.radar_state)+'</span>');
      if(r.macd_cross)tags.push('<span>'+esc(r.macd_cross)+'</span>');
    }
    var arrived=arrivalsBySource.get(r.source)&&arrivalsBySource.get(r.source).has(String(r.code));
    if(arrived)tags.unshift('<span class="gold">新入榜</span>');
    var bd=r.buy_days==null?null:Math.max(0,Math.min(10,Math.round(Number(r.buy_days)))),dots='';
    if(bd!=null){for(var k=0;k<10;k++)dots+='<s class="'+(k<bd?'on':'')+'"></s>';dots='<span class="wbx-dots2">'+dots+'<em>法人買 '+bd+'/10 天</em></span>';}
    var tv=r.turnover==null?'':'<small class="wbx-tv">成交 '+Number(r.turnover).toFixed(1)+' 億</small>';
    return '<div class="wbx-item"><button type="button" class="wbx-card wbx-rich" data-code="'+esc(r.code)+'" data-source="'+esc(r.source)+'" data-row-key="'+esc(r.row_key||'')+'"'+(arrived?' data-wb-new'+(r.source==='雷達'?' data-radar-new':''):'')+'>'
      +'<span class="wbx-main"><span class="wbx-nm"><b>'+esc(r.name)+'</b><small>'+esc(r.code)+' · '+esc(r.industry||'')+'</small></span>'
      +'<span class="wbx-cells">'+cells+'</span>'+dots+(tags.length?'<span class="wbx-tags">'+tags.join('')+'</span>':'')+wbxCaution(r)+'</span>'
      +'<span class="wbx-px"><span class="wbx-lim" data-lim="'+(window.sbLimit?window.sbLimit(r.price,r.change_pct,r.code):'')+'"><b>'+(Number(r.price)>=1000?Number(r.price).toLocaleString('zh-TW',{maximumFractionDigits:0}):money(r.price))+'</b>'+wbxChg(r.change_pct)+'</span><span class="wbx-spk" data-code="'+esc(r.code)+'"></span>'+tv+'</span>'
      +'</button></div>';
  }
  function wbxRichList(list){
    wbxBind();
    var vis=list.slice(0,20),more=list.slice(20);
    return '<div class="wbx-panel"><div class="wbx-list">'+vis.map(wbxRichRow).join('')+'</div>'
      +(more.length?'<details class="wbx-moredet"><summary>其餘 '+more.length+' 檔</summary><div class="wbx-list">'+more.map(wbxRichRow).join('')+'</div></details>':'')+wbxRules(WBX_RADAR_RULES)+'</div>';
  }
  /* 籌碼的四個看法：買賣榜是這裡自己的名單，另外三個是全市場排行 (home_chips.py)。 */
  var WBX_CHIP_VIEWS=[['list','買賣榜'],['1','連買鎖碼'],['2','大戶增加'],['3','融資減少']];
  function wbxChipViews(view){
    return '<div class="wbx-tabs wbx-views">'+WBX_CHIP_VIEWS.map(function(x){return '<button type="button" data-wbx="chip-view" data-v="'+x[0]+'" class="wbx-tab'+(x[0]===view?' wbx-cur':'')+'" aria-current="'+(x[0]===view)+'">'+x[1]+'</button>';}).join('')+'</div>';
  }
  function renderChipsBoard(view){
    var saved=state.wbxBoards,box=rowsEl.querySelector('.wbx-boards');
    count.textContent='';
    if(!box||box.dataset.done!==String(!!saved)){
      rowsEl.innerHTML='<section class="wbx-panel wbx-boards" data-done="'+!!saved+'"><div data-wbx-views></div>'+(saved||'<div class="wb-skeleton" role="status" aria-label="正在讀取排行"></div>')+'</section>';
      box=rowsEl.querySelector('.wbx-boards');
    }
    box.dataset.view=view;
    box.querySelector('[data-wbx-views]').innerHTML=wbxChipViews(view);
    if(saved||state.wbxBoardsLoading)return;
    state.wbxBoardsLoading=true;
    fetch('/web/api/home-chips',{credentials:'same-origin',cache:'no-store'}).then(function(r){if(!r.ok)throw 0;return r.text();}).then(function(html){
      if(html.indexOf('hc-z-1')<0)throw 0;state.wbxBoards=html;state.wbxBoardsLoading=false;
      if(root.isConnected&&state.source==='籌碼')render();
    }).catch(function(){
      state.wbxBoardsLoading=false;
      var wait=root.isConnected&&rowsEl.querySelector('.wbx-boards .wb-skeleton');
      if(wait)wait.outerHTML='<div class="wbx-empty"><b>排行暫時讀不到</b><small>點上面的分頁再試一次。</small></div>';
    });
  }
  function renderChipsGrouped(list){
    wbxBind();
    var view=state.wbxChipView||'list';
    if(view!=='list'){renderChipsBoard(view);return;}
    var labels=WBX_CHIP_GROUPS.map(function(g){return g[0];});
    var by={};labels.forEach(function(k){by[k]=[];});
    list.filter(wbxMatch).forEach(function(r){var k=labels.indexOf(r.signal)>=0&&r.signal!=='突變'?r.signal:'突變';by[k].push(r);});
    var meta=state.sources['籌碼']||{};
    var first=labels.filter(function(k){return by[k].length;})[0]||labels[0];
    var g=state.wbxChipGroup;
    if(!g||!by[g]||!by[g].length)g=first;
    var amtOf=function(r){return Math.abs(Number((r.detail||{}).amount_billion||r.institutional_amount||0));};
    var cur=by[g].slice().sort(function(a,b){return amtOf(b)-amtOf(a)||Math.abs(Number(b.institutional_lots||0))-Math.abs(Number(a.institutional_lots||0));});
    var maxAmt=1;cur.forEach(function(r){maxAmt=Math.max(maxAmt,amtOf(r));});
    var tabs=WBX_CHIP_GROUPS.map(function(x){var k=x[0];return '<button type="button" data-wbx="chip-group" data-v="'+esc(k)+'" class="wbx-sel'+(k===g?' on':'')+'">'+x[1]+'<b>'+by[k].length+'</b></button>';}).join('');
    var shown=state.wbxMoreChip?cur:cur.slice(0,10);
    var body=shown.map(function(r,i){return wbxChipRow(r,g,i,maxAmt);}).join('');
    body=body?'<div class="wbx-list">'+body+'</div>':'<div class="wbx-empty"><b>這一類目前沒有標的</b><small>換上面的分類看看。</small></div>';
    var more=(!state.wbxMoreChip&&cur.length>10)?'<button type="button" class="wbx-more" data-wbx="more" data-v="Chip">顯示其餘 '+(cur.length-10)+' 檔</button>':'';
    rowsEl.innerHTML='<section class="wbx-panel">'+wbxChipViews(view)
      +'<header class="wbx-hd"><h3>籌碼</h3><p>法人資料 <b>'+esc(wbxMd(meta.date)||'—')+'</b> · 近 10 個交易日'+(meta.gap?'<br><span class="wbx-warn">'+esc(meta.gap)+'</span>':'')+'</p></header>'
      +'<div class="wbx-selrow">'+tabs+'</div>'
      +body+more+wbxRules(WBX_CHIP_RULES)
      +'</section>';
    count.textContent='';
  }
  function renderEtfGrouped(list){var periods=[['short','短期'],['long','長期']],categories=['主動式','高股息','市值型','主題型'];var html=periods.map(function(p){var periodRows=list.filter(function(r){return (r.detail||{}).period_key===p[0];});if(!periodRows.length)return '';var label=(periodRows[0].detail||{}).period_label||p[1]+'價格報酬';var blocks=categories.map(function(category){var xs=periodRows.filter(function(r){return r.industry===category;});if(!xs.length)return '';var visible=xs.slice(0,3).map(renderEtfRow).join(''),more=xs.slice(3).map(renderEtfRow).join('');return '<section class="wb-etf-category"><h4>'+esc(category)+' <small>'+xs.length+' 檔</small></h4>'+visible+(more?'<details class="wb-result-more"><summary>其餘 '+(xs.length-3)+' 檔</summary>'+more+'</details>':'')+'</section>';}).join('');return '<section class="wb-etf-period"><h3><strong>'+esc(p[1])+'排名</strong><small>'+esc(label)+'</small></h3>'+blocks+'</section>';}).join('');rowsEl.innerHTML=html||'<div class="wb-empty">目前沒有已保存的 ETF 短期／長期排名資料。</div>';count.textContent='ETF 依舊版短期／長期及四種類別分組；每類先顯示 3 檔';}   function reviewCacheKey(){return 'stockbot_workbench_review_v4';}function restoreReviewCache(){if(state.review)return;try{var saved=JSON.parse(sessionStorage.getItem(reviewCacheKey())||'null');if(saved&&saved.at&&Date.now()-saved.at<300000&&saved.data&&Array.isArray(saved.data.modes)&&!saved.data.statistics_building)state.review=saved.data;}catch(e){}}function scheduleReviewRead(){
    if(state.reviewDisposed||!root.isConnected||state.source!=='成效'||document.hidden||state.reviewPollTimer)return;
    if((state.reviewPollCount||0)>=120){note.textContent='統計更新時間較長，可按重新整理再確認；上次結果保留。';return;}
    state.reviewPollCount=(state.reviewPollCount||0)+1;
    state.reviewPollTimer=window.setTimeout(function(){state.reviewPollTimer=null;if(!state.reviewDisposed&&root.isConnected&&state.source==='成效'&&!document.hidden)requestReview(true);},15000);
  }
  function resumeReviewReads(){if(document.hidden||state.reviewDisposed||!root.isConnected||state.source!=='成效')return;requestReview(true);var factors=rowsEl.querySelector('#wbFactors');if(factors&&factors.open)factors.dispatchEvent(new Event('stockbot:factorrefresh'));}
  document.addEventListener('visibilitychange',resumeReviewReads);
  function stopReviewReads(){state.reviewDisposed=true;document.removeEventListener('visibilitychange',resumeReviewReads);if(state.factorTimer)clearTimeout(state.factorTimer);state.factorTimer=null;if(state.factorController)state.factorController.abort();if(state.reviewPollTimer)clearTimeout(state.reviewPollTimer);state.reviewPollTimer=null;if(state.reviewController)state.reviewController.abort();document.removeEventListener('stockbot:pageleaving',stopReviewReads);window.removeEventListener('pagehide',stopReviewReads);}
  document.addEventListener('stockbot:pageleaving',stopReviewReads);window.addEventListener('pagehide',stopReviewReads);
  function requestReview(force){
    if(state.reviewDisposed||!root.isConnected||state.reviewLoading)return;
    restoreReviewCache();
    if(!force&&state.review){if(state.source==='成效')render();if(state.review.statistics_building||state.review.statistics_deferred)scheduleReviewRead();return;}
    state.reviewLoading=true;
    var controller=window.AbortController?new AbortController():null;state.reviewController=controller;
    var timeout=window.setTimeout(function(){if(controller)controller.abort();},15000);
    fetch(api('/web/api/workbench/review'),{credentials:'same-origin',signal:controller?controller.signal:undefined}).then(function(r){
      if(r.status===401)throw new Error('AUTH');if(!r.ok)throw new Error((r.status>=500?'伺服器暫時忙碌，請稍後再試':r.status===401||r.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理'));return r.json();
    }).then(function(data){
      if(state.reviewDisposed||!root.isConnected)return;if(!data.ok)throw new Error('DATA');
      state.review=data;state.reviewLoading=false;
      if(!data.statistics_building&&!data.statistics_deferred){if(state.reviewPollTimer){clearTimeout(state.reviewPollTimer);state.reviewPollTimer=null;}try{sessionStorage.setItem(reviewCacheKey(),JSON.stringify({at:Date.now(),data:data}));}catch(e){}}
      if(state.source==='成效')render();
      if(data.statistics_building||data.statistics_deferred)scheduleReviewRead();
    }).catch(function(e){
      state.reviewLoading=false;if(state.reviewDisposed||!root.isConnected)return;
      if(e.message==='AUTH'){location.reload();return;}
      if(state.source==='成效'){
        if(state.review){render();note.textContent='更新暫時失敗，保留上次統計；稍後自動重試。';}
        else rowsEl.innerHTML='<div class="wb-empty">成效暫時無法讀取，稍後自動重試；也可按上方重新整理。</div>';
      }
      scheduleReviewRead();
    }).finally(function(){window.clearTimeout(timeout);});
  }
  function reviewMetric(label,value,kind,sub){var cls=value==null?'wb-flat':Number(value)>0?'wb-up':Number(value)<0?'wb-down':'wb-flat',text=value==null?'未提供':reviewPct(value);return '<span class="wb-review-metric"><small>'+esc(label)+'</small><b class="'+cls+'">'+esc(text)+'</b>'+(sub?'<em>'+esc(sub)+'</em>':'')+'</span>';}function renderReview(){
  count.textContent='成效依原始推薦價格逐檔對照同期大盤；成熟樣本才顯示報酬';
  restoreReviewCache();
  note.textContent=state.review&&state.review.computed_at?'統計更新 '+String(state.review.computed_at).slice(0,19).replace('T',' ')+(state.review.statistics_quiet?'':state.review.statistics_building?' · 更新中':state.review.statistics_deferred?' · 更新暫緩':''):'正在建立成效統計';
  if(state.review&&(state.review.statistics_building||state.review.statistics_deferred))scheduleReviewRead();
  if(!state.review){
    rowsEl.innerHTML='<div class="wb-review-loading"><b>正在讀取已保存推薦紀錄</b><span>成熟樣本會逐檔列出個股報酬、同期大盤與超額報酬；近期未成熟推薦不推估。</span></div><div class="wb-skeleton"></div>';
    requestReview(); return;
  }
  function tone(v){return v==null?'wb-flat':Number(v)>0?'wb-up':Number(v)<0?'wb-down':'wb-flat';}
  function sampleRow(s){
    var rank=s.rank==null?'—':'第 '+esc(s.rank)+' 名';
    return '<div class="wb-review-sample"><div><b>'+esc(s.name)+' '+esc(s.code)+'</b><small>'+esc(s.date)+'・'+rank+'</small></div><span><small>個股</small><b class="'+tone(s.stock_pct)+'">'+esc(reviewPct(s.stock_pct))+'</b></span><span><small>同期大盤</small><b class="'+tone(s.market_pct)+'">'+esc(s.market_pct==null?'未提供':reviewPct(s.market_pct))+'</b></span><span><small>超額</small><b class="'+tone(s.excess_pct)+'">'+esc(s.excess_pct==null?'未提供':reviewPct(s.excess_pct))+'</b></span></div>';
  }
  function extreme(label,s){
    return '<div class="wb-review-extreme '+(label==='最佳報酬'?'best':'worst')+'"><small>'+label+'</small><b>'+esc(s.name)+' '+esc(s.code)+'</b><strong class="'+tone(s.stock_pct)+'">'+esc(reviewPct(s.stock_pct))+'</strong></div>';
  }
  var modes=(state.review.modes||[]).filter(function(m){return m.label!=='轉折';});
  var factorNode=rowsEl.querySelector('#wbFactors'),scoreNodes=Array.from(rowsEl.querySelectorAll('[data-score-mode]'));
  rowsEl.innerHTML='<div class="wb-review-grid">'+modes.map(function(m){
    var mature=[];
    (m.horizons||[]).forEach(function(h){(h.sample_rows||[]).forEach(function(s){if(s&&s.stock_pct!=null)mature.push(s);});});
    var bestWorst='';
    if(mature.length){
      var best=mature.slice().sort(function(a,b){return Number(b.stock_pct)-Number(a.stock_pct);})[0];
      var worst=mature.slice().sort(function(a,b){return Number(a.stock_pct)-Number(b.stock_pct);})[0];
      bestWorst='<div class="wb-review-extremes"><b>成熟樣本最佳／最差報酬</b><div>'+extreme('最佳報酬',best)+extreme('最差報酬',worst)+'</div></div>';
    }
    var rows=(m.horizons||[]).map(function(h){
      var sampleMeta=esc(h.samples)+' 筆・勝率 '+esc(reviewRate(h.win_rate));
      // 標示有多少筆用了還原權值。除權息當天股價機械性下跌，用未還原價
      // 會把配息記成虧損；Yahoo 沒提供 adjclose 時會退回未還原價，
      // 這個數字讓人看得出這批統計到底有沒有被除權息汙染。
      if(h.adjusted_n!=null&&h.samples){
        sampleMeta+=h.adjusted_n>0
          ?'・'+esc(h.adjusted_n)+'/'+esc(h.samples)+' 筆已還原權值'
          :'・未取得還原權值（除權息可能低估報酬）';
      }
      var allSamples=h.sample_rows||[], visible=allSamples.slice(0,5).map(sampleRow).join(''), more=allSamples.slice(5).map(sampleRow).join('');
      var samples=allSamples.length?'<div class="wb-review-samples"><b>逐檔對照 <small>先顯示 5 檔</small></b>'+visible+(more?'<details class="wb-review-more"><summary>其餘 '+(allSamples.length-5)+' 檔</summary>'+more+'</details>':'')+'</div>':'';
      return '<section class="wb-review-horizon"><header><b>'+esc(h.period)+'</b><small>'+sampleMeta+'</small></header><div class="wb-review-metrics">'+reviewMetric('個股平均報酬',h.average_pct,'stock','中位 '+reviewPct(h.median_pct))+reviewMetric('同期大盤報酬',h.market_pct,'market',h.market_pct==null?'同期大盤資料未提供':'')+reviewMetric('超額報酬',h.excess_pct,'excess',h.excess_pct==null?'無同期大盤基準':'')+'</div>'+samples+'</section>';
    }).join('');
    var recent=(m.recent||[]).filter(function(p){return p.elapsed_days==null||p.elapsed_days<5;}).map(function(p){return '<li><b>'+esc(p.name)+' '+esc(p.code)+'</b><span>'+esc(p.date)+'・第 '+esc(p.rank==null?'—':p.rank)+' 名・'+(p.elapsed_days==null?'天期未確認':esc(p.elapsed_days)+' 日')+'</span></li>';}).join('');
    var result=rows||(state.review.statistics_deferred?'<p>完整統計稍後更新；既有推薦保留在下方，晚點重新開啟即可。</p>':state.review.statistics_building?'<p>成熟樣本統計已排隊或正在更新；完成後會依原始公式逐檔列出個股、同期大盤與超額報酬。</p>':'<p>目前尚無走完期間的樣本；近期推薦仍會保留在下方。</p>');
    return '<section class="wb-review-card"><h3>'+esc(m.label)+'</h3><p>'+esc(m.note||'尚無資料')+'</p>'+bestWorst+result+(recent?'<div class="wb-review-recent"><b>未滿 5 日推薦</b><ul>'+recent+'</ul></div>':'')+'</section>';
  }).join('')+'</div>'
    // 因子分析放在成效卡片之後，收合、展開才載入。
    // 它要抓所有推薦過標的的報價，比成效頁本身更重，
    // 不該讓每個開成效頁的人都先等它算完。
    +[['blackhorse','黑馬'],['radar','雷達']].map(function(x){return '<details class="wb-score-validation" style="margin:10px 14px" data-score-mode="'+x[0]+'"><summary><span><b>'+x[1]+'分數準不準？</b><small>分數高低對照推薦後的漲跌</small></span><em>展開</em></summary><div class="wb-score-validation-body"></div></details>';}).join('')
    +'<details class="wb-factors" id="wbFactors">'
    +'<summary>因子分析　<small>分組成效</small></summary>'
    +'<div id="wbFactorsBox" class="wb-empty">展開查看已保存的因子分析。</div>'
    +'</details>';
  if(factorNode){var slot=rowsEl.querySelector('#wbFactors');if(slot)slot.replaceWith(factorNode);}
  scoreNodes.forEach(function(node){var slot=rowsEl.querySelector('[data-score-mode="'+node.dataset.scoreMode+'"]');if(slot)slot.replaceWith(node);});
  rowsEl.querySelectorAll('[data-score-mode]').forEach(function(box){bindScoreValidation(box.dataset.scoreMode,null,box);});
  bindFactors();
  var currentFactors=rowsEl.querySelector('#wbFactors');
  if(currentFactors&&currentFactors.open&&state.review.computed_at&&currentFactors.dataset.updated!==state.review.computed_at){currentFactors.dataset.loaded='';currentFactors.dispatchEvent(new Event('stockbot:factorrefresh'));}
}
function bindFactors(){
  var d=document.getElementById('wbFactors'),box=document.getElementById('wbFactorsBox');
  if(!d||!box||d.dataset.bound)return;d.dataset.bound='1';
  function active(){return !document.hidden&&root.isConnected&&!state.reviewDisposed&&d.isConnected&&state.source==='成效';}
  function schedule(){
    if(!active()||!d.open||document.hidden||state.factorTimer)return;
    if(Number(d.dataset.reads||0)>=120){return;}
    state.factorTimer=window.setTimeout(function(){state.factorTimer=null;if(active()&&d.open)read();},15000);
  }
  function read(){
    if(!active()||d.dataset.loading==='1'||d.dataset.loaded==='1')return;
    d.dataset.loading='1';d.dataset.reads=String(Number(d.dataset.reads||0)+1);
    if(d.dataset.hasData!=='1'&&Number(d.dataset.reads)===1)box.textContent='正在讀取已保存分析…';
    var controller=window.AbortController?new AbortController():null;state.factorController=controller;
    var timeout=window.setTimeout(function(){if(controller)controller.abort();},15000);
    fetch(api('/web/api/pick-factors'),{credentials:'same-origin',cache:'no-store',signal:controller?controller.signal:undefined}).then(function(r){
      if(!r.ok)throw new Error((r.status>=500?'伺服器暫時忙碌，請稍後再試':r.status===401||r.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理'));
      var status=r.headers.get('X-Factors-Status')||'fresh',available=r.headers.get('X-Factors-Available');var updated=r.headers.get('X-Factors-Updated-At')||'';
      return r.text().then(function(html){return {html:html,status:status,available:available,updated:updated};});
    }).then(function(result){
      if(!active())return;
      if(result.available!=='0'||d.dataset.hasData!=='1'){box.innerHTML=result.html;d.dataset.hasData=result.available==='1'||result.status==='fresh'?'1':'';}d.dataset.updated=result.updated;
      d.dataset.loaded=result.status==='fresh'?'1':'';
      if(!d.dataset.loaded)schedule();
      if(d.dataset.loaded&&result.updated&&state.review&&state.review.computed_at!==result.updated)requestReview(true);
    }).catch(function(e){
      if(!active())return;d.dataset.loaded='';
      var old=box.querySelector('.wb-factor-retry');if(old)old.remove();
      if(d.dataset.hasData!=='1')box.textContent='因子分析暫時無法讀取，稍後自動重試。';
      var retry=document.createElement('button');retry.type='button';retry.className='wb-factor-retry';retry.textContent='重新讀取因子分析';
      retry.onclick=function(){d.dataset.reads='0';read();};box.appendChild(retry);schedule();
    }).finally(function(){
      window.clearTimeout(timeout);d.dataset.loading='';if(state.factorController===controller)state.factorController=null;
    });
  }
  d.addEventListener('stockbot:factorrefresh',read);
  d.addEventListener('toggle',function(){
    if(!d.open){if(state.factorTimer)clearTimeout(state.factorTimer);state.factorTimer=null;return;}
    read();
  });
}
  function render(){syncSort();radarBanner.hidden=true;arrivalObserver?.disconnect();renderTabs();var tools=document.querySelector('.wb-tools'),fp=document.getElementById('wb-filter-panel'),ms=document.getElementById('wb-mobile-sort'),meta=document.querySelector('.wb-meta');if(ms)ms.hidden=false;[tools,meta].forEach(function(el){if(!el)return;if(state.source==='波段')el.style.setProperty('display','none','important');else el.style.removeProperty('display');});var wbxOwn=state.source==='轉折'||state.source==='籌碼'||state.source==='波段';root.classList.toggle('wbx-own',wbxOwn);root.classList.toggle('wbx-review',state.source==='成效');if(ms&&wbxOwn)ms.hidden=true;if(fp)fp.hidden=wbxOwn||!state.filterOpen;var filterButton=document.getElementById('wb-filter');if(filterButton)filterButton.hidden=wbxOwn;if(filterButton)filterButton.setAttribute('aria-expanded',String(!!state.filterOpen));document.querySelector('.wb-head').hidden=['波段','成效','轉折','籌碼','ETF','我的排行'].indexOf(state.source)>=0;if(state.source==='波段'){renderSwing();return;}if(state.source==='成效'){renderReview();return;}if(state.source!=='黑馬'&&state.source!=='雷達'&&state.source!=='成效'&&state.source!=='我的排行'&&!state.loadedSources[state.source]){rowsEl.innerHTML='<div class="wb-empty">正在準備 '+esc(state.source)+'…</div>';return;}var list=filtered();if(state.source==='轉折'){renderTurningGrouped();return;}if(state.source==='籌碼'){renderChipsGrouped(list);return;}if(state.source==='ETF'){renderEtfGrouped(list);return;}document.querySelectorAll('.wb-head button').forEach(function(b){b.classList.toggle('on',b.dataset.sort===state.sort)});if(state.source==='我的排行'){var rank=state.personal&&state.personal.rank_summary||{};var rankHtml=['short','long'].map(function(k){var r=rank[k]||{},delta=r.delta==null?'尚無前次比較':(r.delta>0?'↑ '+r.delta:'↓ '+Math.abs(r.delta))+' 名';return '<div class="wb-rank-card"><small>'+esc(r.label||k)+'</small><b>'+(r.rank==null?'尚無名次':'第 '+esc(r.rank)+' 名')+'</b><span class="'+(r.direction==='up'?'wb-up':r.direction==='down'?'wb-down':'wb-flat')+'">'+esc(delta)+'</span><em>'+esc(r.snapshot_date||'尚無已保存排名')+'</em></div>';}).join('');count.textContent='只顯示你的已保存排行榜名次';rowsEl.innerHTML='<div class="wb-rank-grid">'+(rankHtml||'<div class="wb-rank-card">目前尚無已保存排名。</div>')+'</div>';return;}var sourceTotal=(state.source==='黑馬'||state.source==='雷達')?state.rows.filter(function(r){return r.source===state.source;}).length:list.length;var sourceMeta=state.sources[state.source]||{};if(state.source==='雷達'||state.source==='黑馬'){var stamp=sourceMeta.computed_at?new Date(String(sourceMeta.computed_at).replace(' ','T')).toLocaleString('zh-TW',{timeZone:'Asia/Taipei',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}):'';if(!stamp){var day=String(sourceMeta.date||'');stamp=/^\\d/.test(day)?'資料日 '+day:'';}note.textContent=(stamp?(sourceMeta.computed_at?'更新 ':'')+stamp:'')+(sourceMeta.stale?(sourceMeta.building?' · 更新中':' · 更新暫緩'):'');}if((state.source==='黑馬'||state.source==='雷達')&&sourceMeta.building&&!sourceTotal){count.textContent='資料更新中';rowsEl.innerHTML='<div class="wb-empty"><b>'+esc(state.source)+'資料正在重新整理</b><small>'+esc(sourceMeta.note||'目前沒有可用資料，系統正在背景掃描；完成後會自動載入。')+'</small></div>';return;}count.innerHTML='符合條件 <b>'+list.length+'</b> 檔';if(state.source==='黑馬'||state.source==='雷達'){if(!list.length){var emptyMessage=sourceTotal?'目前的搜尋或篩選條件沒有符合資料。':(sourceMeta.no_candidates?'完整掃描已完成，但目前沒有符合雷達條件的標的。':'目前沒有可用的'+state.source+'結果。');var emptyNote=sourceTotal?'請清除搜尋文字或放寬篩選條件。':(sourceMeta.note||('資料日期：'+(sourceMeta.date||'未標日期')+'；可稍後重新整理。'));rowsEl.innerHTML='<div class="wb-empty"><b>'+esc(emptyMessage)+'</b><small>'+esc(emptyNote)+'</small></div>'+(state.source==='雷達'?'<div class="wbx-panel">'+wbxRules(WBX_RADAR_RULES)+'</div>':'');renderRadarArrivals();return;}rowsEl.innerHTML=wbxRichList(list);wbxSparkLoad();renderRadarArrivals();return;}rowsEl.innerHTML=list.length?list.map(renderRichRow).join(''):'<div class="wb-skeleton" style="animation:none;background:#fff;color:#746d61;padding:18px">目前沒有符合條件的已保存資料。</div>';}   var detailMotionCleanups=[];
  function clearDetailMotion(){
    detailMotionCleanups.splice(0).forEach(function(stop){stop();});
  }
  function animateDetailScoreChange(host,drawer){
    var summary=host.querySelector('.wb-d-change-summary');
    if(!summary?.animate||matchMedia('(prefers-reduced-motion: reduce)').matches||document.hidden)return;
    var targets=Array.from(host.querySelectorAll('.wb-d-change-summary > span:is(.wb-up,.wb-down), .wb-d-change-row > em:is(.up,.down)'));
    if(!targets.length)return;
    var watcher, animations=[];
    function play(target){
      if(!target.isConnected||!drawer.classList.contains('open')||document.hidden)return;
      var tint=target.matches('.up,.wb-up')?'rgba(193,46,48,.22)':'rgba(20,123,94,.22)';
      animations.push(target.animate([
        {backgroundColor:'transparent',boxShadow:'0 0 0 0 transparent'},
        {backgroundColor:tint,boxShadow:'0 0 0 4px '+tint,offset:.35},
        {backgroundColor:'transparent',boxShadow:'0 0 0 0 transparent'}
      ],{duration:420,easing:'cubic-bezier(.22,.8,.26,1)'}));
    }
    detailMotionCleanups.push(function(){
      watcher?.disconnect();
      animations.forEach(function(animation){animation.cancel();});
    });
    if('IntersectionObserver' in window){
      watcher=new IntersectionObserver(function(entries){
        entries.forEach(function(entry){
          if(!entry.isIntersecting||entry.intersectionRatio<.6)return;
          watcher.unobserve(entry.target);
          play(entry.target);
        });
      },{root:drawer,rootMargin:'-52px 0px -8px',threshold:.6});
      targets.forEach(function(target){watcher.observe(target);});
    }else{
      targets.forEach(play);
    }
  }
  function animateDetailFactors(host,drawer){
    var chart=host.querySelector('.wb-d-factor-section');
    if(!chart||matchMedia('(prefers-reduced-motion: reduce)').matches||document.hidden)return;
    var fills=Array.from(chart.querySelectorAll('.wb-d-factor-track > i'))
      .filter(function(fill){return fill.animate&&parseFloat(fill.style.width)>0;});
    if(!fills.length)return;
    var watcher, animations=[];
    function play(){
      watcher?.disconnect();
      chart.classList.remove('wb-factors-awaiting');
      if(!chart.isConnected||!drawer.classList.contains('open')||document.hidden)return;
      fills.forEach(function(fill,index){
        animations.push(fill.animate([
          {transform:'scaleX(0)',transformOrigin:'left center'},
          {transform:'scaleX(1)',transformOrigin:'left center'}
        ],{duration:420,delay:index*35,easing:'cubic-bezier(.22,.8,.26,1)',fill:'backwards'}));
      });
    }
    detailMotionCleanups.push(function(){
      watcher?.disconnect();
      chart.classList.remove('wb-factors-awaiting');
      animations.forEach(function(animation){animation.cancel();});
    });
    if('IntersectionObserver' in window){
      watcher=new IntersectionObserver(function(entries){
        if(entries.some(function(entry){return entry.isIntersecting&&entry.intersectionRatio>=.5;}))play();
      },{root:drawer,rootMargin:'-52px 0px -8px',threshold:.5});
      // The first track is the reading anchor and works even if the full section is taller than the drawer.
      chart.classList.add('wb-factors-awaiting');
      watcher.observe(chart.querySelector('.wb-d-factor-track'));
    }else{
      play();
    }
  }
  document.addEventListener('stockbot:pageleaving',clearDetailMotion,{once:true});
  /* asRows：四種選股內頁用收合列，只要各段內容；其他（ETF、持股）仍是分頁。 */
  function detailAnalysis(row,d,validationHtml,asRows){
    var source=row.source, isEtf=source==='ETF', isChips=source==='籌碼';
    function filled(v){return v!=null&&v!==''&&v!=='—'&&v!=='未標日期';}
    function value(key){return filled(d[key])?d[key]:row[key];}
    function numeric(v){
      return filled(v)&&['number','string'].includes(typeof v)&&String(v).trim()&&Number.isFinite(Number(v))?Number(v):null;
    }
    function format(v,unit,digits,signed){
      var n=numeric(v);
      if(n===null)return filled(v)?String(v):null;
      var text=n.toLocaleString('zh-TW',{maximumFractionDigits:digits??2});
      return (signed&&n>0?'+':'')+text+(unit||'');
    }
    function tone(v){var n=numeric(v);return n>0?'up':n<0?'down':'flat';}
    function heading(title,aside){
      return '<div class="wb-analysis-heading"><h5>'+esc(title)+'</h5>'+(aside?'<small>'+esc(aside)+'</small>':'')+'</div>';
    }
    function empty(text){return '<p class="wb-analysis-empty">'+esc(text)+'</p>';}
    function metrics(rows){
      var items=rows.filter(function(row){return filled(row[1]);});
      return items.length?'<dl class="wb-analysis-metrics">'+items.map(function(row){
        return '<div><dt>'+esc(row[0])+'</dt><dd class="'+(row[2]||'')+'" data-tone="'+(row[2]||'flat')+'">'+esc(String(row[1]))+'</dd></div>';
      }).join('')+'</dl>':'';
    }
    function section(title,body,aside){
      return body?'<section class="wb-analysis-block">'+heading(title,aside)+body+'</section>':'';
    }
    function diverging(rows,unit,digits){
      var items=rows.filter(function(row){return numeric(row[1])!==null;});
      if(!items.length)return '';
      var max=Math.max(1,...items.map(function(row){return Math.abs(numeric(row[1]));}));
      return '<dl class="wb-analysis-diverging">'+items.map(function(row){
        var n=numeric(row[1]), width=50*Math.abs(n)/max;
        return '<div data-tone="'+tone(n)+'"><dt>'+esc(row[0])+'</dt><dd class="'+tone(n)+'">'+esc(format(n,unit,digits,true))+'</dd>'+
          '<span class="wb-analysis-axis" aria-hidden="true"><i data-sign="'+(n<0?'negative':'positive')+'" style="--bar-width:'+width.toFixed(2)+'%"></i></span></div>';
      }).join('')+'</dl>';
    }
    function metric(label,key,unit,digits,signed){
      var raw=value(key);
      return [label,format(raw,unit,digits,signed),signed?tone(raw):'flat'];
    }

    var fundamentals;
    if(isEtf){
      fundamentals=section('區間表現',metrics([
        metric('區間報酬','return_pct','%',2,true),metric('大盤報酬','market_return_pct','%',2,true),
        metric('相對大盤','excess_pct',' 百分點',2,true),metric('最大回撤','max_drawdown_pct','%',2,true),
        metric('波動率','volatility_pct','%'),metric('樣本數','observations','',0)
      ]),d.period_label)+section('配息與規模',metrics([
        metric('年化配息率','annualized_yield_pct','%'),metric('實際觀察配息率','observed_yield_pct','%'),
        metric('配息觀察天數','yield_coverage_days',' 天',0),metric('資產規模','asset_size_billion',' 億'),
        metric('配息狀態','distribution_status'),metric('配息穩定度','distribution_stability_status')
      ]));
    }else if(source==='持股'){
      fundamentals=section('持股與評分',metrics([
        metric('持有股數','position_shares',' 股',0),metric('平均成本','average_cost'),metric('自選股綜合分數','score',' 分'),
        metric('營收評分','revenue',' 分'),metric('估值評分','valuation',' 分'),
        metric('位階評分','position',' 分'),metric('籌碼評分','chip',' 分')
      ]),filled(d.source_date)?String(d.source_date):'');
    }else{
      fundamentals=section('營收年增',diverging([
        ['最新單月',value('revenue_yoy')],['今年累計',value('cum_yoy')]
      ],'%',2),filled(d.revenue_period)?String(d.revenue_period):'')+section('估值',metrics([
        metric('本益比','pe',' 倍'),metric('股價淨值比','pb',' 倍'),
        metric('本益成長比','peg'),metric('殖利率','yield','%')
      ]));
    }
    fundamentals=fundamentals||empty(isEtf?'這份資料未保存 ETF 表現資料。':'這份資料未保存營收或估值。');

    var chart=/^\d{4,6}$/.test(String(row.code||''))&&!isEtf
      ? '<div class="wb-analysis-institutional-chart" data-analysis-institutional></div>' : '';
    var chips=chart+
      section('籌碼明細',metrics([
        metric('法人金額','institutional_amount',isChips?' 億':'',2,true),
        ['方向變化',d.direction_change||d.event_type||d.flow],['法人共識',d.consensus],
        metric('法人買超天數','buy_days',' 天',0),metric('籌碼資料價','snapshot_price')
      ]));
    chips=chips||empty('目前沒有法人買賣資料。');

    var range='', price=numeric(row.price??d.price), floor=numeric(d.support), ceiling=numeric(d.resistance);
    if(price!==null&&floor!==null&&ceiling!==null&&floor<ceiling){
      var position=100*(price-floor)/(ceiling-floor);
      var status=position<0?'低於支撐':position>100?'高於壓力':'位於支撐和壓力之間';
      range='<figure class="wb-analysis-range"><figcaption><span>股價位階</span><strong>'+status+'</strong></figcaption>'+
        '<div class="wb-analysis-range-track" aria-hidden="true"><i style="--range-position:'+Math.max(0,Math.min(100,position)).toFixed(2)+'%"></i></div>'+
        '<div class="wb-analysis-range-labels"><span>支撐 '+esc(format(floor))+'</span><span>壓力 '+esc(format(ceiling))+'</span></div></figure>';
    }
    var change=row.change_pct??d.change_pct;
    var trading=section('股價與成交',range+metrics([
      ['目前價格',format(price)], [isEtf?(d.period_label||'區間漲跌'):'當日漲跌',format(change,'%',2,true),tone(change)],
      ...(range?[]:[metric('支撐','support'),metric('壓力','resistance')]),
      metric('距近期高點','high_distance_pct','%',2,true),
      ...(!filled(value('high_distance_pct'))?[metric('距 60 日高點','pos','%',2,true)]:[]),
      ...(source==='黑馬'||source==='雷達'?[]:[metric('月線','ma20'),metric('季線','ma60')]),
      metric('量能倍率','vol_ratio',' 倍'),
      filled(value('volume_shares'))?metric('成交量','volume_shares',' 股',0):metric('成交量','volume'),
      ...(!isChips?[metric('成交金額','turnover',' 億')]:[])
    ]),filled(row.quote_date)?String(row.quote_date):'')||empty('這份資料未保存量價資料。');

    var reasons=[d.signal,row.signal,d.state_reason,d.score_policy,d.plain_note,d.val_desc,d.mom_desc];
    if(Array.isArray(d.reasons))reasons.push(...d.reasons);
    if(Array.isArray(row.reasons))reasons.push(...row.reasons);
    if(Array.isArray(d.invalid_reasons))reasons.push(...d.invalid_reasons);
    reasons=Array.from(new Set(reasons.filter(function(item){return filled(item)&&typeof item==='string';}))).slice(0,12);
    var reasonList=reasons.length?'<ul class="wb-analysis-reasons">'+reasons.map(function(reason){
      return '<li>'+esc(reason)+'</li>';
    }).join('')+'</ul>':empty('這份資料未保存入選原因。');
    var quality=d.data_quality||{};
    var coverage=numeric(quality.valid)!==null&&numeric(quality.total)>0
      ? quality.valid+' / '+quality.total+' 項' : null;
    var sourceInfo=metrics([
      ['資料日期',d.source_date],['分數組成',d.score_breakdown],['資料完整度',coverage],
      ['缺少資料',Array.isArray(quality.missing)?quality.missing.join('、'):null]
    ]);
    if(asRows)return {fundamentals:fundamentals,chips:chips,trading:trading,reasons:reasons,
      evidence:section('入選依據',reasonList)+(sourceInfo?section('資料與評分口徑',sourceInfo):'')};
    var evidence=section('入選依據',reasonList)+validationHtml+
      (sourceInfo?'<details class="wb-analysis-disclosure"><summary>資料與評分口徑</summary>'+sourceInfo+'</details>':'');

    var tabs=[
      ['fundamental',isEtf?'ETF 表現':source==='持股'?'持股評分':'基本面',fundamentals],
      ['institutional','法人籌碼',chips],
      ['trading','量價',trading],
      ['evidence','入選依據',evidence]
    ];
    if(source==='雷達')tabs=[tabs[2],tabs[1],tabs[0],tabs[3]];
    var initial=isChips?'institutional':source==='轉折'?'evidence':source==='雷達'?'trading':'fundamental';
    return '<div class="wb-analysis"><h4>個股分析</h4><div class="wb-analysis-tabs" role="tablist" aria-label="個股分析">'+
      tabs.map(function(tab){
        var selected=tab[0]===initial;
        return '<button type="button" role="tab" id="wb-analysis-tab-'+tab[0]+'" aria-controls="wb-analysis-'+tab[0]+
          '" aria-selected="'+selected+'" tabindex="'+(selected?'0':'-1')+'">'+tab[1]+'</button>';
      }).join('')+'</div>'+tabs.map(function(tab){
        return '<div role="tabpanel" id="wb-analysis-'+tab[0]+'" aria-labelledby="wb-analysis-tab-'+tab[0]+
          '" tabindex="0"'+(tab[0]===initial?'':' hidden')+'>'+tab[2]+'</div>';
      }).join('')+'</div>';
  }
  function bindDetailAnalysis(host,drawer,row){
    var sheet=host.querySelector('.wb-analysis');
    if(!sheet)return;
    var tabs=Array.from(sheet.querySelectorAll('[role=tab]'));
    var chart=sheet.querySelector('[data-analysis-institutional]');
    function loadInstitutional(selected){
      if(chart&&selected?.id==='wb-analysis-tab-institutional')
        window.StockBotInstitutionalChart.load(chart,row.code,institutionalHistoryUrl(row.code));
    }
    function select(selected){
      tabs.forEach(function(tab){
        var active=tab===selected;
        tab.setAttribute('aria-selected',String(active));
        tab.tabIndex=active?0:-1;
        sheet.querySelector('#'+tab.getAttribute('aria-controls')).hidden=!active;
      });
      loadInstitutional(selected);
    }
    tabs.forEach(function(tab,index){
      tab.addEventListener('click',function(){select(tab);});
      tab.addEventListener('keydown',function(event){
        var next={'ArrowLeft':(index+tabs.length-1)%tabs.length,'ArrowRight':(index+1)%tabs.length,Home:0,End:tabs.length-1}[event.key];
        if(next==null)return;
        event.preventDefault();
        select(tabs[next]);
        tabs[next].focus({preventScroll:true});
      });
    });
    loadInstitutional(tabs.find(function(tab){return tab.getAttribute('aria-selected')==='true';}));
    if(!('IntersectionObserver' in window)||matchMedia('(prefers-reduced-motion: reduce)').matches)return;
    var animations=[];
    var watcher=new IntersectionObserver(function(entries){
      entries.forEach(function(entry){
        var bar=entry.target.querySelector('i');
        if(!entry.isIntersecting||entry.intersectionRatio<.65||!bar?.animate||document.hidden)return;
        watcher.unobserve(entry.target);
        animations.push(bar.animate([{transform:'scaleX(.12)'},{transform:'scaleX(1)'}],
          {duration:420,easing:'cubic-bezier(.22,.8,.26,1)'}));
      });
    },{root:drawer,rootMargin:'-35px 0px -8px',threshold:.65});
    sheet.querySelectorAll('.wb-analysis-axis').forEach(function(bar){watcher.observe(bar);});
    detailMotionCleanups.push(function(){
      watcher.disconnect();
      animations.forEach(function(animation){animation.cancel();});
    });
  }
  /* 內頁共用：版頭放股價、結論和分數，下面每個問題一列，收著只看結論，點開才看細節。
     列的長相和個股概況同一種（stock_page.py 的 _row）。 */
  function wbkHead(row,d){
    var ch=row.change_pct==null?null:Number(row.change_pct),day=String(row.quote_date||d.source_date||'').match(/(\d{1,2})-(\d{1,2})$/);
    var flow=row.source==='轉折'||row.source==='籌碼';  /* 這兩頁列表沒有真的產業別，等伺服器給 */
    var sub=[flow?'':row.industry,row.source==='雷達'&&row.radar_rank?'雷達第 '+row.radar_rank+' 名':'',day?'資料\u00a0'+Number(day[1])+'/'+Number(day[2]):''].filter(Boolean).map(function(x){return '<span style="white-space:nowrap">'+esc(x)+'</span>';}).join(' · ');
    return '<section class="wbk-card wbk-main"><div class="wbk-head"><div><h3>'+esc(row.name||row.code)+'<small>'+esc(row.code)+'</small></h3><p data-wbf="sub">'+sub+'</p></div>'
      +'<div class="wbk-price" data-wbf="price" data-lim="'+(window.sbLimit?window.sbLimit(row.price,ch,row.code):'')+'"><b>'+(row.price==null?'—':money(row.price))+'</b><span class="'+(ch>0?'up':ch<0?'down':'')+'">'+(ch==null||!isFinite(ch)?'—':(ch>0?'▲':ch<0?'▼':'')+Math.abs(ch).toFixed(2)+'%')+'</span></div></div>'
      +(flow||row.source==='黑馬'?'<div data-wbv="top"></div>':'<div class="wbk-verdict" data-wbk="verdict"></div>')+'</section>';
  }
  function spRow(key,title,line,word,tone,body,attr){
    return '<details class="sp-q" data-q="'+key+'"'+(attr||'')+'><summary><span class="sp-t"><b>'+title+'</b><small>'+esc(line||'')+'</small></span><i></i><em class="wbv-'+(tone||'soft')+'">'+esc(word||'')+'</em></summary><div class="sp-body wbv-card">'+body+'</div></details>';
  }
  /* 四種內頁各有幾列、怎麼排。伺服器給的列先放標題佔位，資料到了再換上去；
     data-wbk-row 的列由 workbench-kline.js 補上一句話、小圖和結論。 */
  function wbkRows(row,d){
    var radar=row.source==='雷達',value=row.source==='黑馬',live=' data-wbk-row',parts=radar||value?detailAnalysis(row,d,'',true):null;
    var waiting={'黑馬':[['value','現在貴不貴？'],['revenue','營收有沒有成長？'],['profit','有沒有賺錢？']],'轉折':[['confirm','轉折確認了嗎？'],['who','誰在轉？'],['next','接下來看哪裡？']],
      '籌碼':[['chips','誰在買、誰在賣？'],['much','買得多不多？'],['price','法人買在多少？'],['crowd','散戶和大戶呢？']]}[row.source]||[];
    function analysis(html){return '<div class="wb-analysis">'+html+'</div>';}
    var out='<div data-wbv="cards">'+waiting.map(function(x){return spRow(x[0],x[1],'讀取中…','','','<p class="wbv-line">資料還在路上，等一下就會出現。</p>');}).join('')+'</div>';
    if(row.caution)out=spRow('caution','有沒有踩到雷？',row.caution.text,row.caution.word,'warn',row.caution.body).replace('<i></i>',row.caution.picture)+out;
    out+=spRow('trend','股價/技術面','讀取中…','','',(radar?'':'<div class="wbk-verdict" data-wbk="verdict"></div>')+'<div data-wbk="chart"></div>',live);
    if(radar)out+=spRow('chase','現在追，位置好嗎？','讀取中…','','','<div data-wbk="meter"></div>',live)
      +spRow('checks','轉強條件到齊了嗎？','讀取中…','','','<div data-wbk="checks"></div>',live);
    if(parts){
      out+=spRow('chips','法人在買還是賣？','讀取中…','','',analysis(parts.chips),live)+spRow('volume','成交量有沒有放大？','讀取中…','','',analysis(parts.trading),live);
      if(radar){
        var yoy=d.revenue_yoy==null||d.revenue_yoy===''?NaN:Number(d.revenue_yoy),pe=Number(d.pe),bits=[];
        if(isFinite(yoy))bits.push('單月年增 '+(yoy>0?'+':'')+yoy.toFixed(0)+'%');
        if(pe>0)bits.push('本益比 '+pe.toFixed(1));
        out+=spRow('fund','營收和估值怎麼樣？',bits.join('、')||'這份資料沒有營收或估值',!isFinite(yoy)?'—':yoy>=5?'成長':yoy<=-5?'衰退':'持平',yoy>=5?'up':yoy<=-5?'down':'soft',analysis(parts.fundamentals));
      }
      out+=spRow('why','為什麼選進來？',parts.reasons[0]||'這份資料沒有保存原因',parts.reasons.length?parts.reasons.length+' 個原因':'—','soft',analysis(parts.evidence));
    }
    out+=spRow('cost','大家的成本在哪？','估算現在的股東買在哪','看分布','soft','<div class="wb-chip-dist"><div class="wb-chip-dist-body"></div></div>');
    return '<section class="wbk-card sp-qa">'+out+'</section>';
  }
  /* 收合列點開才需要的內容：法人每日圖、套牢籌碼分布。 */
  function bindRows(host,row){
    var chart=host.querySelector('[data-analysis-institutional]'),cost=host.querySelector('.sp-q[data-q="cost"]');
    if(chart)chart.closest('.sp-q').addEventListener('toggle',function(event){
      if(!event.target.open||chart.dataset.ready)return;
      chart.dataset.ready='1';window.StockBotInstitutionalChart.load(chart,row.code,institutionalHistoryUrl(row.code));
    });
    if(cost)bindChipDist(cost,row);
  }
  function wbvMount(root,path,what,done){
    var top=root.querySelector('[data-wbv="top"]'),cards=root.querySelector('[data-wbv="cards"]'),dead=false;
    function fail(){
      top.innerHTML='<div class="wbv-wait off">'+what+'暫時讀不到<button type="button">再試一次</button></div>';
      top.querySelector('button').addEventListener('click',load);
      wait('暫時讀不到');
    }
    function wait(text){cards.querySelectorAll('.sp-t small').forEach(function(line){line.textContent=text;});}
    function load(){
      wait('讀取中…');
      top.innerHTML='<div class="wbv-wait" role="status">正在整理'+what+'…</div>';
      fetch(api(path),{credentials:'same-origin',headers:{Accept:'application/json'}})
        .then(function(r){return r.json();}).then(function(body){
          if(dead)return;
          if(!body||!body.ok)return fail();
          var opened=Array.from(cards.querySelectorAll('.sp-q[open]'),function(q){return q.dataset.q;});
          top.innerHTML=body.top;cards.innerHTML=body.cards;
          cards.querySelectorAll('.sp-q').forEach(function(q){q.open=opened.indexOf(q.dataset.q)>=0;});
          if(done)done(body);
        }).catch(function(){if(!dead)fail();});
    }
    load();
    return function(){dead=true;};
  }
  /* 產業別、籌碼的漲跌幅列表沒有，讀到後補在標題列。 */
  function wbfHead(root,body){
    var sub=root.querySelector('[data-wbf="sub"]'),box=root.querySelector('[data-wbf="price"]'),ch=body.change,day=String(body.price_day||'').split('-');
    if(body.price!=null){
      box.dataset.lim=window.sbLimit?window.sbLimit(body.price,ch,body.code):'';
      box.innerHTML='<b>'+money(body.price)+'</b><span class="'+(ch>0?'up':ch<0?'down':'')+'">'+(ch==null?'—':(ch>0?'▲':ch<0?'▼':'')+Math.abs(ch).toFixed(2)+'%')+'</span>';
      if(day.length===3)sub.textContent='資料\u00a0'+Number(day[1])+'/'+Number(day[2]);
    }
    if(body.industry)sub.textContent=[body.industry,sub.textContent].filter(Boolean).join(' · ');
  }
  /* App 換頁只換內容、不重載程式：部署新版後，手機裡留著的還是舊的 K 線程式。
     版本對不上就在這裡補載新版。WBK_V 要和 workbench-kline.js 的 VERSION 一致。 */
  var WBK_V=19;
  function wbkMount(root,opts){
    var lib=window.StockBotWorkbenchKline,stop=null,dead=false;
    if(lib&&lib.version===WBK_V)return lib.mount(root,opts);
    var chart=root.querySelector('[data-wbk="chart"]'),tag=document.createElement('script');
    chart.innerHTML='<div class="wbk-loading" role="status"><b>K 線正在載入中…</b></div>';
    function start(){
      tag.remove();if(dead)return;
      lib=window.StockBotWorkbenchKline;
      if(lib)stop=lib.mount(root,opts);
      else chart.innerHTML='<div class="wbk-loading" role="status"><b>K 線暫時載入不了</b><small>關掉再點開一次試試</small></div>';
    }
    tag.src='/static/workbench-kline.js?v='+WBK_V;tag.onload=tag.onerror=start;document.head.appendChild(tag);
    return function(){dead=true;if(stop)stop();};
  }
  function showDetail(row){
    clearDetailMotion();
    state.detailOpen=true;
    var host=document.getElementById('wb-detail'), dr=document.getElementById('wb-drawer'), mk=document.getElementById('wb-mask');
    if(!host||!dr)return;
    var y=window.scrollY||window.pageYOffset||0;
    state.returnScroll=y;
    dr.classList.add('open');dr.setAttribute('aria-hidden','false');if(mk)mk.hidden=false;
    /* 每次開啟新的詳細頁，抽屜本身都從最頂端開始；
       底層選股台／頁面位置則由 body fixed + returnScroll 保留。 */
    dr.scrollTop=0;
    host.scrollTop=0;
    if(window.requestAnimationFrame){
      window.requestAnimationFrame(function(){dr.scrollTop=0;host.scrollTop=0;});
    }
    host.innerHTML='<div class="wb-d-container"><div class="wb-d-loading"><div class="wb-d-loading-dot"></div><b>正在整理詳細資料…</b><small>正在讀取已保存資料</small></div></div>';
    try{
      row=row||{};var d=(row.detail&&typeof row.detail==='object')?row.detail:{};
      function txt(v){if(v==null||v==='')return '—';if(typeof v==='object'){try{return JSON.stringify(v)}catch(e){return String(v)}}return String(v)}
      function escv(v){return esc(txt(v))}
      function num(v){return v==null||v===''||isNaN(Number(v))?null:Number(v)}
      function pct(v){var n=num(v);return n==null?'—':(n>0?'+':'')+n.toFixed(1)+'%'}
      function section(title,sub,body,cls){return '<section class="wb-d-section '+(cls||'')+'"><div class="wb-d-section-head"><h4>'+esc(title)+'</h4>'+(sub?'<small>'+esc(sub)+'</small>':'')+'</div>'+body+'</section>'}
      var src=txt(row.source||'選股'),name=txt(row.name||row.code||'標的'),code=txt(row.code||'—');
      var score=num(row.score!=null?row.score:d.score),price=num(row.price!=null?row.price:d.price),ch=num(row.change_pct!=null?row.change_pct:d.change_pct);
      var isRadar=src==='雷達';
      var radarSignal=txt(row.signal||d.signal||row.radar_state||d.radar_state||row.breakout||d.breakout||'型態資料不足');
      var titleScore=isRadar?radarSignal:(score==null?'尚無保存分數':score.toFixed(0)+' 分');
      var scoreChange=d.score_change||null,oldScore=scoreChange?num(scoreChange.old_score):null,newScore=scoreChange?num(scoreChange.new_score):score;
      var delta=oldScore!=null&&newScore!=null?newScore-oldScore:null;
      var scoreBadge=scoreChange&&delta!=null?'<span class="wb-d-hero-delta '+(delta>0?'up':delta<0?'down':'flat')+'">'+(delta>0?'+':'')+delta.toFixed(0)+' 分</span>':'';

      /* 1. Hero */
      var hero='<div class="wb-d-hero wb-d-hero-premium"><div class="wb-d-hero-top"><div><span class="wb-d-label">'+esc(src)+'</span><h3>'+esc(name)+' <small>'+esc(code)+'</small></h3><p>'+esc(txt(row.industry||d.industry||''))+'</p><div class="wb-d-hero-meta"><span>資料日期 '+esc(txt(d.source_date||'未標日期'))+'</span>'+(row.radar_rank?' <span>雷達 #'+escv(row.radar_rank)+'</span>':'')+'</div></div><div class="wb-d-score"><span>'+(isRadar?'型態訊號':'綜合分數')+'</span><b>'+esc(titleScore)+'</b>'+(isRadar?'<small class="wb-d-score-note">雷達依型態與位階判讀，不套用黑馬綜合分數。</small>':scoreBadge)+'</div></div><div class="wb-d-price"><b>'+esc(price==null?'—':price)+'</b><span class="'+(ch!=null&&ch>0?'wb-up':ch!=null&&ch<0?'wb-down':'wb-flat')+'">'+esc(pct(ch))+'</span></div></div>';

      /* 2. Today's score change */
      var changeHtml='';
      if(src==='黑馬'){
        if(scoreChange){
          var of=scoreChange.old_factors||{},nf=scoreChange.new_factors||{},items=[];
          [['營收','rev',20],['估值','val',25],['產業動能','mom',30],['連續性','streak_score',5],['籌碼／技術','chip',20]].forEach(function(x){var ov=num(of[x[1]]),nv=num(nf[x[1]]);if(ov==null&&nv==null)return;var dd=(ov!=null&&nv!=null)?nv-ov:null;items.push('<div class="wb-d-change-row"><span>'+esc(x[0])+'</span><b>'+esc(ov==null?'—':ov.toFixed(0))+'</b><i>→</i><b>'+esc(nv==null?'—':nv.toFixed(0))+'</b><em class="'+(dd>0?'up':dd<0?'down':'flat')+'">'+(dd==null?'—':(dd>0?'+':'')+dd.toFixed(0))+'</em></div>')});
          changeHtml=section('今日分數變化','上次資料 → 最新資料','<div class="wb-d-change-summary"><b>'+esc(oldScore==null?'—':oldScore.toFixed(0))+' → '+esc(newScore==null?'—':newScore.toFixed(0))+' 分</b><span class="'+(delta>0?'wb-up':delta<0?'wb-down':'wb-flat')+'">'+esc(delta==null?'—':(delta>0?'+':'')+delta.toFixed(0)+' 分')+'</span></div>'+(items.length?'<div class="wb-d-change-list">'+items.join('')+'</div>':'<p class="wb-d-note">總分有變化，但五項分項沒有可辨識差異。</p>')+'<small class="wb-d-change-time">紀錄時間：'+escv(scoreChange.changed_at||'今日')+'</small>','wb-d-score-change');
        }else{
          changeHtml=section('今日分數變化','目前沒有第二次可比較資料','<div class="wb-d-empty-mini">今天目前沒有偵測到這檔黑馬的分數變化。第一次資料不會被當成變化。</div>','wb-d-score-change wb-d-score-change-none');
        }
      }

      /* 3. Factor chart */
      var factors=[],factorBars='';
      [['營收','score_rev','rev',20],['估值','score_val','val',25],['產業動能','score_mom','mom',30],['連續性','score_streak','streak_score',5],['籌碼／技術','score_chip','chip',20]].forEach(function(x){var v=num(d[x[1]]!=null?d[x[1]]:row[x[2]]);if(v==null)return;factors.push({name:x[0],v:v,max:x[3]});var w=Math.max(0,Math.min(100,v/x[3]*100));factorBars+='<div class="wb-d-factor"><div><span>'+esc(x[0])+'</span><b>'+v.toFixed(0)+' / '+x[3]+'</b></div><div class="wb-d-factor-track"><i style="width:'+w.toFixed(1)+'%"></i></div></div>';});
      var factorHtml=factors.length?section('五大因子評分','資料分數',factorBars,'wb-d-factor-section'):'';

      var kind={'黑馬':'blackhorse','雷達':'radar','轉折':'turning','籌碼':'chips'}[src],kline=!!kind&&/^\d{4}$/.test(code);
      var flow=kind==='turning'||kind==='chips';
      host.innerHTML='<div class="wb-d-container'+(kline?' wbk':'')+'">'+(kline?wbkHead(row,d)+wbkRows(row,d):hero+changeHtml+factorHtml+detailAnalysis(row,d,''))+'</div>';
      if(kline&&!isRadar){
        var page=host.querySelector('.wbk'),query='code='+encodeURIComponent(code);
        detailMotionCleanups.push(flow?wbvMount(page,'/web/api/workbench/flow?'+query+'&kind='+kind,'法人買賣',function(body){wbfHead(page,body);}):wbvMount(page,'/web/api/workbench/value?'+query,'估值與營收'));
      }
      if(kline)detailMotionCleanups.push(wbkMount(host.querySelector('.wbk'),{
        url:api('/web/api/workbench/kline?code='+encodeURIComponent(code)+'&mode='+kind),
        mode:kind,penalty:isRadar&&d.radar_score?d.radar_score.penalty:0}));
      if(kline)bindRows(host,row);
      else{appendChipSection(row,host.querySelector('#wb-analysis-institutional'));bindDetailAnalysis(host,dr,row);}
      /* 內容完成後再保證詳細頁仍在頂端。 */
      dr.scrollTop=0;
      host.scrollTop=0;
      animateDetailScoreChange(host,dr);
      animateDetailFactors(host,dr);
    }catch(err){
      console.error('showDetail error',err);
      host.innerHTML='<div class="wb-d-container"><div class="wb-d-error"><b>詳細資料整理失敗</b><small>'+esc(err&&err.message?err.message:String(err))+'</small></div></div>';
    }
  }
  function bindScoreValidation(mode,row,box){
    if(!box||box.dataset.bound)return;
    box.dataset.bound='1';
    box.addEventListener('toggle',function(){
      if(!box.open||box.dataset.loaded)return;
      box.dataset.loaded='1';
      var body=box.querySelector('.wb-score-validation-body');
      body.innerHTML='<div class="wb-sv-loading">正在計算歷史推薦的 5／10／20 個交易日報酬…</div>';
      var url=api('/web/api/score-validation?mode='+encodeURIComponent(mode)+(row&&row.code?'&code='+encodeURIComponent(row.code):''));
      fetch(url,{credentials:'same-origin'}).then(function(r){if(!r.ok)throw new Error((r.status>=500?'伺服器暫時忙碌，請稍後再試':r.status===401||r.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理'));return r.json();}).then(function(data){
        if(data.error)throw new Error(data.error);
        var m=data.mature||{};
        function f(v){if(v==null||isNaN(Number(v)))return '—';var n=Number(v);return (n>0?'+':'')+n.toFixed(1)+'%';}
        function n(v){return v==null?'—':String(v);}
        function verdict(x){
          if(!x||x.corr==null||x.gap==null)return '<span class="wb-sv-neutral">樣本不足，暫不判斷</span>';
          if(x.high_n<10||x.low_n<10)return '<span class="wb-sv-neutral">兩組未各滿 10 筆</span>';
          if(x.gap>=3&&x.corr>0.15)return '<span class="wb-sv-good">有初步正向關聯</span>';
          if(x.gap<=-3&&x.corr<-0.15)return '<span class="wb-sv-bad">可能為反向訊號</span>';
          return '<span class="wb-sv-neutral">關聯偏弱</span>';
        }
        var selectedH=5;
        function chartFor(h){
          var x=m[String(h)]||{}, pts=x.points||[];
          if(!pts.length)return '<div class="wb-sv-chart-empty">目前沒有足夠的成熟樣本可以畫圖。<br>隨著推薦紀錄累積，這裡會逐點出現。</div>';
          var xs=pts.map(function(p){return Number(p.score)}), ys=pts.map(function(p){return Number(p.return)});
          var xmin=Math.min.apply(null,xs), xmax=Math.max.apply(null,xs), ymin=Math.min.apply(null,ys), ymax=Math.max.apply(null,ys);
          if(xmin===xmax){xmin-=1;xmax+=1;} if(ymin===ymax){ymin-=1;ymax+=1;}
          var padX=Math.max((xmax-xmin)*.12,1), padY=Math.max((ymax-ymin)*.15,1); xmin-=padX;xmax+=padX;ymin-=padY;ymax+=padY;
          var W=680,H=330,L=58,R=20,T=34,B=48;
          function px(v){return L+(v-xmin)/(xmax-xmin)*(W-L-R)}
          function py(v){return T+(ymax-v)/(ymax-ymin)*(H-T-B)}
          var zero=py(0), grid='';
          [0,.25,.5,.75,1].forEach(function(t){var yy=T+t*(H-T-B), val=ymax-t*(ymax-ymin);grid+='<line x1="'+L+'" y1="'+yy+'" x2="'+(W-R)+'" y2="'+yy+'" stroke="#e7edf2" stroke-width="1"/><text x="'+(L-10)+'" y="'+(yy+4)+'" text-anchor="end" fill="#7c8c99" font-size="10">'+val.toFixed(1)+'%</text>';});
          var line='<line x1="'+L+'" y1="'+zero+'" x2="'+(W-R)+'" y2="'+zero+'" stroke="#aebdca" stroke-width="1.5" stroke-dasharray="5 4"/>';
          var meanX=xs.reduce(function(a,b){return a+b},0)/xs.length, meanY=ys.reduce(function(a,b){return a+b},0)/ys.length;
          var den=xs.reduce(function(a,v){return a+(v-meanX)*(v-meanX)},0), slope=den?xs.reduce(function(a,v,i){return a+(v-meanX)*(ys[i]-meanY)},0)/den:0, intercept=meanY-slope*meanX;
          var y1=slope*xmin+intercept,y2=slope*xmax+intercept;
          line+='<line x1="'+px(xmin)+'" y1="'+py(y1)+'" x2="'+px(xmax)+'" y2="'+py(y2)+'" stroke="#5d7890" stroke-width="2" opacity=".65"/>';
          var dots=pts.map(function(p){var yy=Number(p.return);var fill=yy>=0?'#12a150':'#e53935';return '<circle cx="'+px(Number(p.score))+'" cy="'+py(yy)+'" r="6" fill="'+fill+'" opacity=".95" stroke="#fff" stroke-width="2"><title>'+esc(p.date||'')+'　'+esc(p.name||p.code||'')+'　分數 '+Number(p.score).toFixed(1)+'　'+(yy>0?'+':'')+yy.toFixed(1)+'%</title></circle>';}).join('');
          var xt=[xmin,xmin+(xmax-xmin)/2,xmax].map(function(v){return '<text x="'+px(v)+'" y="'+(H-27)+'" text-anchor="middle" fill="#7c8c99" font-size="10">'+v.toFixed(0)+'</text>';}).join('');
          var svg='<svg viewBox="0 0 '+W+' '+H+'" preserveAspectRatio="none" role="img" aria-label="分數與後續報酬散點圖">'+
            '<rect x="'+L+'" y="'+T+'" width="'+(W-L-R)+'" height="'+(H-T-B)+'" rx="6" fill="#ffffff" stroke="#e3e9ee"/>'+grid+line+dots+xt+
            '<text x="'+(L-1)+'" y="18" text-anchor="start" fill="#536b7e" font-size="10" font-weight="700">後續價格報酬</text>'+ 
            '<text x="'+(W/2)+'" y="'+(H-7)+'" text-anchor="middle" fill="#536b7e" font-size="10" font-weight="700">推薦當下分數</text>'+ 
            '</svg>';
          return '<div class="wb-sv-chart-wrap">'+svg+'<div class="wb-sv-chart-legend"><span><i class="pos"></i><b>正報酬</b></span><span><i class="neg"></i><b>負報酬</b></span><span>虛線＝0%</span><span>斜線＝線性趨勢</span><b>樣本 '+pts.length+' 筆</b></div></div>';
        }
        function renderCards(){
          var cards=[5,10,20].map(function(h){var x=m[String(h)]||{};return '<div class="wb-sv-card"><div class="wb-sv-card-head"><b>'+h+' 日</b>'+verdict(x)+'</div><div class="wb-sv-grid"><div><small>成熟樣本</small><b>'+n(x.n)+'</b></div><div><small>推薦日</small><b>'+n(x.days)+'</b></div><div><small>平均報酬</small><b>'+f(x.avg)+'</b></div><div><small>中位數</small><b>'+f(x.median)+'</b></div><div><small>勝率</small><b>'+((x.win==null)?'—':Number(x.win).toFixed(0)+'%')+'</b></div><div><small>分數相關 r</small><b>'+((x.corr==null)?'—':Number(x.corr).toFixed(2))+'</b></div></div>'+(x.gap!=null?'<div class="wb-sv-gap">高分組 '+f(x.high_avg)+'　vs　低分組 '+f(x.low_avg)+'　差 '+f(x.gap)+'</div>':'')+'</div>';}).join('');
          return '<div class="wb-sv-tabs">'+[5,10,20].map(function(h){return '<button type="button" class="wb-sv-tab '+(selectedH===h?'active':'')+'" data-h="'+h+'">'+h+'日</button>';}).join('')+'</div>'+cards+'<div class="wb-sv-chart-title">分數 × 後續價格報酬</div><div id="wbSvChart">'+chartFor(selectedH)+'</div>';
        }
        var hist=(data.history||[]).slice().sort(function(a,b){return String(a.date).localeCompare(String(b.date));});
        var histHtml='';
        if(hist.length){
          histHtml='<div class="wb-sv-history"><div class="wb-sv-history-title">這一檔的歷史推薦</div>'+hist.slice(-12).map(function(r){return '<div class="wb-sv-history-row"><span>'+esc(r.date||'—')+'</span><b>分數 '+(r.score==null?'—':esc(r.score))+'</b><i>第 '+esc(r.rank==null?'—':r.rank)+' 名</i><em>5日 '+f(r.r5)+'</em><em>10日 '+f(r.r10)+'</em><em>20日 '+f(r.r20)+'</em></div>';}).join('')+'</div>';
        }else if(row&&row.code){histHtml='<div class="wb-sv-note">這檔目前沒有足夠的歷史推薦紀錄；整體驗證仍可參考上面的成熟樣本。</div>';}
        body.innerHTML='<div class="wb-sv-note">只用推薦當下已保存的分數，觀察推薦後第 5／10／20 個交易日的價格報酬。尚未走滿天期的推薦不會硬算。這是回測驗證，不會自動改權重。</div>'+renderCards()+histHtml+'<div class="wb-sv-foot">目前樣本只有幾週時，10／20 日不足很正常；先累積資料，不硬湊樣本。判讀權重前仍要求高低分組各至少 10 筆，且涵蓋多個推薦日。</div>';
        body.querySelectorAll('.wb-sv-tab').forEach(function(btn){btn.addEventListener('click',function(){selectedH=Number(btn.dataset.h);body.querySelectorAll('.wb-sv-tab').forEach(function(b){b.classList.toggle('active',b===btn)});var c=body.querySelector('#wbSvChart');if(c)c.innerHTML=chartFor(selectedH);});});
      }).catch(function(e){box.dataset.loaded='';body.innerHTML='<div class="wb-sv-note">分數驗證載入失敗：'+esc(e&&e.message?e.message:e)+'</div>';});
    });
  }
  function appendChipSection(row,host){
    if(!row||!row.code||row.source==='ETF'||!host)return;
    var box=document.createElement('details');
    box.className='wb-chip-dist';
    box.innerHTML='<summary>套牢籌碼分布 <small>估算</small></summary><div class="wb-chip-dist-body"></div>';
    host.appendChild(box);
    bindChipDist(box,row);
  }
  function bindChipDist(box,row){
    box.addEventListener('toggle',function(){
      if(!box.open||box.dataset.loaded)return;
      box.dataset.loaded='1';
      var body=box.querySelector('.wb-chip-dist-body');
      body.textContent='計算中…';
      fetch(api('/web/api/chip-bins?code='+encodeURIComponent(row.code)),{credentials:'same-origin'})
        .then(function(r){if(!r.ok)throw new Error((r.status>=500?'伺服器暫時忙碌，請稍後再試':r.status===401||r.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理'));return r.text();})
        .then(function(html){body.innerHTML=html;})
        .catch(function(e){box.dataset.loaded='';body.textContent='籌碼分布載入失敗：'+(e&&e.message?e.message:e);});
    });
  }
  function ensureWorkbenchRankingRefresh(){
    if(!state.marketOpen){if(state.screenerRefreshTimer){clearInterval(state.screenerRefreshTimer);state.screenerRefreshTimer=null;}return;}
    if(state.screenerRefreshTimer)return;
    // Quote polling only changes prices; this separate timer reloads ranked rows.
    // Fetch only the visible Blackhorse/Radar tab every 2 minutes during market hours.
    state.screenerRefreshTimer=window.setInterval(function(){
      if(!state.marketOpen||document.hidden||state.detailOpen||state.closingDrawer)return;
      var source=state.source;
      if(source!=='黑馬'&&source!=='雷達')return;
      if(state.loadingSources[source])return;
      fetchWorkbenchSource(source,true).then(function(data){
        if(data&&state.source===source&&!state.detailOpen&&!state.closingDrawer){
          render();
          status.textContent=source+'排名已自動重新讀取 '+new Date().toLocaleTimeString('zh-TW',{hour12:false});
        }
      }).catch(function(err){console.warn('[台股 BOT] '+source+'排名自動更新失敗',err);});
    },120000);
  }
  function updateQuotes(){if(!state.marketOpen||document.hidden||state.quoteLoading)return;var epoch=state.viewEpoch||0;var codes=filtered().slice(0,30).map(function(r){return r.code}).join(',');if(!codes)return;state.quoteLoading=true;fetch(api('/web/api/workbench/quotes?codes='+encodeURIComponent(codes)),{credentials:'same-origin'}).then(function(r){if(r.status===401)throw new Error('AUTH');if(!r.ok)throw new Error((r.status>=500?'伺服器暫時忙碌，請稍後再試':r.status===401||r.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理'));return r.json()}).then(function(data){(data.updates||[]).forEach(function(q){state.rows.forEach(function(r){if(r.code===q.code&&q.price!=null){r.price=q.price;r.change_pct=q.change_pct;r.metric_label='當日漲跌';}});});state.quoteUpdatedAt=data.fetched_at||'';if(data.note)note.textContent=data.note+(state.quoteUpdatedAt?' 最後取得 '+state.quoteUpdatedAt+'。':'');status.textContent=state.quoteUpdatedAt?'盤中行情已更新 '+state.quoteUpdatedAt:'盤中行情局部更新中';if(epoch===(state.viewEpoch||0)&&!state.detailOpen&&!state.closingDrawer)render();}).catch(function(e){if(e.message==='AUTH')location.reload();}).finally(function(){state.quoteLoading=false;});}
  document.addEventListener('visibilitychange',function(){
    if(document.hidden||!state.marketOpen)return;
    updateQuotes();
    ensureWorkbenchRankingRefresh();
    if((state.source==='黑馬'||state.source==='雷達')&&!state.detailOpen&&!state.closingDrawer&&!state.loadingSources[state.source]){
      fetchWorkbenchSource(state.source,true).then(function(data){
        if(data&&state.source&&!state.detailOpen&&!state.closingDrawer)render();
      }).catch(function(err){console.warn('[台股 BOT] 回到前景時重新讀取排名失敗',err);});
    }
  });
  // 選股台採「一次並行載入」：目前分頁先顯示，其他資料同時在背景載入，
  // 不採用「點哪頁才載哪頁」，避免使用者切頁時才開始等待。
  state.viewEpoch = state.viewEpoch || 0;
  state.detailOpen = !!state.detailOpen;
  state.closingDrawer = !!state.closingDrawer;
  state.loadingSources = state.loadingSources || {};
  state.snapshotRetryCounts = state.snapshotRetryCounts || {};
  var workbenchSources = ['雷達','籌碼'];

  // 選股台限制背景預載併發：目前可見來源優先，其他資料一次載一個，
  // 避免 5 個來源加成效 API 同時打到只有 4 個 Gunicorn threads 的服務而互相排隊。
  function preloadWorkbenchSourcesSequential(sourceList){
    var queue=(sourceList||[]).slice();
    function next(){
      var source=queue.shift();
      if(!source)return;
      fetchWorkbenchSource(source).then(function(){
        if(state.source===source && !state.detailOpen && !state.closingDrawer)render();
      }).catch(function(){}).finally(next);
    }
    next();
  }

  var batchesBySource = new Map(), arrivalsBySource = new Map();
  var animatedBySource = new Map(), radarAcknowledged = false, arrivalObserver;
  var radarBanner = root.querySelector('#wb-radar-arrivals');
  var radarMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  function radarTimestamp(value){
    var stamp=String(value||'').trim().replace(' ','T');
    if (/^\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d(?:\.\d+)?)?$/.test(stamp)) stamp+='+08:00';
    return Date.parse(stamp);
  }
  function acceptRankingBatch(source, rows, meta){
    if(!meta||meta.stale||meta.building||meta.deferred||meta.available===false) return false;
    var stamp=radarTimestamp(meta.computed_at), previous=batchesBySource.get(source);
    if(!Number.isFinite(stamp)||(previous&&stamp<=previous.stamp)) return false;
    var codes=new Set(rows.filter(row=>row.source===source&&row.code).map(row=>String(row.code)));
    var arrivals=new Set(previous ? Array.from(codes).filter(code=>!previous.codes.has(code)) : []);
    batchesBySource.set(source,{stamp:stamp,codes:codes});
    arrivalsBySource.set(source,arrivals);
    animatedBySource.set(source,new Set());
    if(source==='雷達') radarAcknowledged=false;
    return true;
  }
  function radarAnchor(){
    if(state.source!=='雷達'||window.scrollY<100) return null;
    var row=Array.from(rowsEl.querySelectorAll('.wb-row[data-code]')).find(function(item){
      if(!item.getClientRects().length) return false;
      var bounds=item.getBoundingClientRect();
      return bounds.bottom>115&&bounds.top<window.innerHeight-90;
    });
    return row?{code:row.dataset.code,top:row.getBoundingClientRect().top}:null;
  }
  function keepRadarAnchor(anchor){
    if(!anchor) return;
    var row=rowsEl.querySelector('.wb-row[data-code="'+CSS.escape(anchor.code)+'"]');
    if(row&&row.getClientRects().length) window.scrollBy({top:row.getBoundingClientRect().top-anchor.top,behavior:'instant'});
  }
  function animateWorkbenchArrival(row){
    var played=animatedBySource.get(row.dataset.source);
    if(!played||played.has(row.dataset.code)) return;
    if(window.StockBotDashboardMotion?.signal(row.querySelector('.wb-radar-reason'))) {
      played.add(row.dataset.code);
    }
  }
  function renderRadarArrivals(){
    var arrivals=arrivalsBySource.get('雷達');
    radarBanner.hidden=state.source!=='雷達'||!arrivals?.size||radarAcknowledged;
    if(!radarBanner.hidden){
      radarBanner.textContent='雷達新增 '+arrivals.size+' 檔 · 查看';
      var header=document.querySelector('.app-header');
      if(header) radarBanner.style.top=Math.max(16,header.getBoundingClientRect().bottom+8)+'px';
    }
    arrivalObserver?.disconnect();
    if(radarMotion.matches||!('IntersectionObserver' in window)) return;
    arrivalObserver=new IntersectionObserver((entries, observer)=>{
      entries.forEach(entry=>{
        if(!entry.isIntersecting||entry.intersectionRatio<.65) return;
        observer.unobserve(entry.target);
        var row=entry.target.closest('.wb-row[data-wb-new]');
        if(row?.isConnected) animateWorkbenchArrival(row);
      });
    },{threshold:.65,rootMargin:'-95px 0px -85px'});
    rowsEl.querySelectorAll('.wb-row[data-wb-new] .wb-radar-reason').forEach(label=>{
      var row=label.closest('.wb-row');
      if(!animatedBySource.get(row.dataset.source)?.has(row.dataset.code)) arrivalObserver.observe(label);
    });
  }
  document.addEventListener('stockbot:pageleaving',()=>arrivalObserver?.disconnect(),{once:true});
  radarBanner.addEventListener('click',function(){
    var row=rowsEl.querySelector('.wb-row[data-radar-new]');
    if(!row){
      state.query='';state.dir='all';state.kind='all';
      root.querySelector('#wb-search').value='';
      root.querySelectorAll('#wb-filter-panel [data-dir]').forEach(function(button){
        button.classList.toggle('on',button.dataset.dir==='all');
      });
      render();
      row=rowsEl.querySelector('.wb-row[data-radar-new]');
    }
    if(!row) return;
    var more=row.closest('.wb-result-more');
    if(more) more.open=true;
    row.focus({preventScroll:true});
    row.scrollIntoView({block:'center',behavior:radarMotion.matches?'instant':'smooth'});
    radarAcknowledged=true;
    radarBanner.hidden=true;
  });

  function fetchWorkbenchSource(source, forceRefresh){
    if(!source || source==='成效' || source==='我的排行') return Promise.resolve(null);
    // forceRefresh 只重新讀取後端已保存資料，不觸發全市場重掃；避免分頁永遠沿用初次進入時的舊資料。
    if(state.loadingSources[source]) return state.loadingSources[source];
    if(state.loadedSources[source]&&!forceRefresh) return Promise.resolve({source:source,loaded:true});
    var hasPrevious=state.loadedSources[source]&&state.rows.some(function(row){return row.source===source;});

    // 選股台入口不能因為單一資料 API 卡住而永遠停在「正在載入」。
    // Render／資料庫偶發延遲時，12 秒後放棄該來源，讓頁面仍可進入並顯示其他資料。
    var controller = (typeof AbortController !== 'undefined') ? new AbortController() : null;
    var timeoutId = null;
    if(controller) timeoutId = window.setTimeout(function(){try{controller.abort();}catch(e){}},12000);
    var fetchOptions={credentials:'same-origin',cache:'no-store'};
    if(controller) fetchOptions.signal=controller.signal;
    var sourceViewEpoch=state.viewEpoch||0;
    var sourceStartedAt=performance.now();
    if(status)status.setAttribute('data-loading-source',source);
    var sourceUrl='/web/api/workbench/source?source='+encodeURIComponent(source)+(forceRefresh?'&refresh=1':'');
    var readSource = !forceRefresh && window.stockBotFetchPreloaded ? window.stockBotFetchPreloaded : fetch;
    var promise = readSource(api(sourceUrl),fetchOptions)
      .finally(function(){if(timeoutId)window.clearTimeout(timeoutId);})
      .then(function(r){
        if(r.status===401)throw new Error('AUTH');
        return r.text().then(function(raw){
          var data=null;
          try{data=raw?JSON.parse(raw):{};}catch(parseErr){
            if(!r.ok)throw new Error((r.status>=500?'伺服器暫時忙碌，請稍後再試':r.status===401||r.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理')+'（回傳非 JSON；可能是登入跳轉或伺服器錯誤頁）');
            throw new Error('回傳資料不是有效 JSON');
          }
          if(!r.ok)throw new Error((r.status>=500?'伺服器暫時忙碌，請稍後再試':r.status===401||r.status===403?'登入已過期，請重新開啟':'網路不穩，請重新整理')+(data&&data.error?'：'+data.error:''));
          return data;
        });
      })
      .then(function(data){
        if(!data.ok)throw new Error(data.error||'載入失敗');
        var returnedRows=Array.isArray(data.rows)?data.rows:[];
        var rankingUpdated=(source==='雷達'||source==='黑馬')&&acceptRankingBatch(source,returnedRows,data.meta);
        var anchor=rankingUpdated?radarAnchor():null;
        var building=!!(data.meta&&data.meta.building);
        var keepPrevious=hasPrevious&&!returnedRows.length&&
          (building||(data.meta&&(data.meta.available===false||data.meta.deferred)));
        if(!keepPrevious)state.rows=state.rows.filter(function(r){return r.source!==source;}).concat(returnedRows);
        if(source==='黑馬') state.scoreChanges=Array.isArray(data.score_changes)?data.score_changes:state.scoreChanges;
        if(source==='持股') note.textContent='持股已載入：優先使用最近已保存的自選股評分資料。';
        var previous=state.sources[source]||{};
        state.sources[source]=keepPrevious?Object.assign({},previous,{stale:true,building:building,note:'保留上次資料，等候新資料'}):
          Object.assign({},previous,{stale:false,building:false,error:null},data.meta||{available:true});
        if(data.meta && typeof data.meta.market_open === 'boolean' &&
           (source==='黑馬'||source==='雷達')){
          state.marketOpen=data.meta.market_open;
          ensureWorkbenchRankingRefresh();
          if(state.marketOpen && !state.timer){updateQuotes();state.timer=window.setInterval(updateQuotes,15000);}
          if(!state.marketOpen && state.timer){clearInterval(state.timer);state.timer=null;}
        }
        if(building){
          if(!keepPrevious)delete state.loadedSources[source];
          state.snapshotRetryCounts[source]=(state.snapshotRetryCounts[source]||0)+1;
        }else{
          state.loadedSources[source]=true;
          state.snapshotRetryCounts[source]=0;
        }
        delete state.loadingSources[source];
        if(source===state.source){
          status.removeAttribute('data-loading-source');
          status.textContent=source+(building?'資料更新中':data.meta&&data.meta.stale?'舊資料待更新':data.meta&&data.meta.available===false?'暫緩':'已載入');
        }
        var sourceElapsed=Math.max(0,(performance.now()-sourceStartedAt)/1000);
        console.info('[台股 BOT] 選股資料 '+source+' API 耗時 '+sourceElapsed.toFixed(2)+' 秒'+(building?'（更新中）':''));
        if(source===state.source){
          finishWorkbenchLoad(building?'資料更新中':data.meta&&data.meta.available===false?'暫緩':'完成');
        }
        renderTabs();
        if(state.source===source && sourceViewEpoch===(state.viewEpoch||0) && !state.detailOpen && !state.closingDrawer) {
          render();
          keepRadarAnchor(anchor);
        }
        if(building){
          var attempts=state.snapshotRetryCounts[source]||0;
          if(attempts<=60){
            window.setTimeout(function(){
              if(root.isConnected&&!document.hidden&&state.source===source&&!state.loadingSources[source])fetchWorkbenchSource(source,keepPrevious);
            },8000);
          }else{
            state.sources[source].building=false;
            state.sources[source].note='資料還在更新，稍後切換分頁或重新整理再看一次。';
            if(state.source===source&&!state.detailOpen&&!state.closingDrawer)render();
          }
        }
        return data;
      })
      .catch(function(e){
        delete state.loadingSources[source];
        if(e&&e.message==='AUTH'){location.reload();return null;}
        console.warn('工作台資料 '+source+' 載入失敗',e);
        var em=String(e&&e.name==='AbortError'?'逾時（12 秒）':(e&&e.message||e));
        var sourceElapsed=Math.max(0,(performance.now()-sourceStartedAt)/1000);
        console.error('[台股 BOT] 選股資料 '+source+' 失敗，耗時 '+sourceElapsed.toFixed(2)+' 秒：'+em);
        state.sources[source]=Object.assign({},state.sources[source]||{},hasPrevious?
          {stale:true,error:em}:{available:false,error:em});
        if(source===state.source){
          status.removeAttribute('data-loading-source');
          status.textContent=hasPrevious?source+' 暫時無法更新，保留上次資料':source+'載入失敗';
        }
        if(source===state.source)finishWorkbenchLoad('失敗');
        renderTabs();
        var retryCount=state.snapshotRetryCounts[source]||0;
        if(hasPrevious)return null;
        if(retryCount<3 && (!e || e.name==='AbortError' || /HTTP 5\d\d|非 JSON|有效 JSON|Failed to fetch|NetworkError|逾時/.test(em))){
          state.snapshotRetryCounts[source]=retryCount+1;
          if(source===state.source){status.textContent=source+' 載入失敗，正在重試 '+(retryCount+1)+'/3…';rowsEl.innerHTML='<div class="wb-empty"><b>暫時無法取得資料</b><small>'+esc(em)+'；系統正在自動重試。</small></div>';}
          window.setTimeout(function(){if(root.isConnected&&!document.hidden&&state.source===source&&!state.loadedSources[source]&&!state.loadingSources[source])fetchWorkbenchSource(source);},2000*(retryCount+1));
        }else if(source===state.source){status.textContent=source+' 資料載入失敗（'+sourceElapsed.toFixed(2)+' 秒）';rowsEl.innerHTML='<div class="wb-empty wb-load-error"><b>'+esc(source)+' 資料載入失敗</b><small>'+esc(em)+'；可按「重新整理」重試，其他分頁仍可使用。</small></div>';}
        return null;
      });
    state.loadingSources[source]=promise;
    return promise;
  }

  function loadSource(source, forceRefresh){
    if(!source||source==='波段'||source==='成效'||source==='我的排行')return;
    state.source=source;
    // Explicit navigation may finish during drawer dismissal. viewEpoch still rejects older responses.
    state.closingDrawer=false;
    render();
    if(state.loadedSources[source]&&!forceRefresh){
      status.removeAttribute('data-loading-source');
      status.textContent=source+((state.sources[source]||{}).stale?' · 舊資料待更新':'已載入');
      return;
    }
    state.snapshotRetryCounts[source]=0;
    status.textContent='正在載入 '+source+' 資料…';
    if(!state.loadedSources[source]){
      count.textContent='正在讀取 '+source;
      note.textContent='';
      rowsEl.innerHTML='<div class="wb-empty" role="status">正在讀取已保存資料…</div>';
    }
    fetchWorkbenchSource(source, !!forceRefresh);
  }

  function preloadSource(source){ return fetchWorkbenchSource(source); }

  function preloadAllWorkbench(){
    // V253：不要在入口背景預載其他 4 個來源與成效 API。Render 日誌顯示這些
    // 背景請求會在使用者離開選股台後仍與首頁／持股／排行榜爭用 4 個 Gunicorn threads
    // 及 DB pool。只有使用者點選分頁時才呼叫 loadSource()/requestReview()。
    return Promise.resolve();
  }

  function load(){
    var target=initialTab;
    initialTab='';
    if(workbenchSources.indexOf(target)<0){
      state.source=(target==='成效'||target==='我的排行')?target:'波段';render();
      finishWorkbenchLoad('已開啟');
      if(window.stockBotFinishPageLoading)window.stockBotFinishPageLoading();
      return;
    }
    loadSource(target,false);
  }
  tabs.addEventListener('click',function(e){
    var button=e.target.closest('button[data-source]');
    if(!button)return;
    var source=button.dataset.source;
    if(source==='波段'||source==='成效'||source==='我的排行'){
      state.source=source;
      render();
      return;
    }
    loadSource(source,source==='雷達');
  });
  document.getElementById('wb-search').addEventListener('input',function(e){
    state.query=e.target.value;
    render();
  });
  document.getElementById('wb-filter').onclick=function(){
    state.filterOpen=!state.filterOpen;
    document.getElementById('wb-filter-panel').hidden=!state.filterOpen;
    this.setAttribute('aria-expanded',String(state.filterOpen));
  };
  document.getElementById('wb-refresh').onclick=function(){
    if(state.source==='波段'){state.swingHtml=null;render();}
    else if(state.source==='成效'){state.reviewPollCount=0;requestReview(true);}
    else loadSource(state.source||'雷達',true);
  };
  document.getElementById('wb-filter-panel').addEventListener('click',function(e){
    var button=e.target.closest('button');
    if(!button)return;
    ['kind','dir'].forEach(function(key){
      if(!button.dataset[key])return;
      state[key]=button.dataset[key];
      root.querySelectorAll('[data-'+key+']').forEach(function(option){
        option.classList.toggle('on',option===button);
      });
    });
    render();
  });
  function setSort(button){
    if(!button)return;
    state.desc=state.sort===button.dataset.sort?!state.desc:true;
    state.sort=button.dataset.sort;
    root.querySelectorAll('[data-sort]').forEach(function(option){
      option.classList.toggle('on',option.dataset.sort===state.sort);
    });
    render();
  }
  root.querySelector('.wb-head').onclick=function(e){setSort(e.target.closest('button[data-sort]'));};
  document.getElementById('wb-mobile-sort').onclick=function(e){setSort(e.target.closest('button[data-sort]'));};
  // 點擊保險：即使 rowsEl 被其他重新渲染／事件處理影響，仍由捕獲階段直接開啟詳情。
  document.addEventListener('click',function(e){
    var b=e.target&&e.target.closest?e.target.closest('#wb-rows .wb-row'):null;
    if(!b||!rowsEl.contains(b))return;
    var row=b.dataset.rowKey?state.rows.find(function(x){return x.row_key===b.dataset.rowKey}):state.rows.find(function(x){return x.code===b.dataset.code&&x.source===b.dataset.source});
    if(!row)return;
    e.preventDefault();
    e.stopPropagation();
    showDetail(row);
  },true);function restoreWorkbenchScroll(){var y=Number(document.body.dataset.wbScroll||state.returnScroll||0);document.body.style.position='';document.body.style.top='';document.body.style.left='';document.body.style.right='';document.body.style.width='';delete document.body.dataset.wbScroll;window.scrollTo(0,y);}
  function closeDrawer(e){
    /* 換頁回來後舊的選股台腳本仍掛在 document 上：舊實例不得攔下事件，交給目前頁面的實例。 */
    if(!root.isConnected)return false;
    if(e){e.preventDefault();e.stopPropagation();if(e.stopImmediatePropagation)e.stopImmediatePropagation();}
    if(!drawer.classList.contains('open'))return false;
    clearDetailMotion();
    /* v194：關閉詳細頁只改現有 DOM；任何關閉前已發出的 async callback 都不得再 render 清單。 */
    state.closingDrawer=true;
    state.detailOpen=false;
    state.viewEpoch=(state.viewEpoch||0)+1;
    if(state.timer){clearInterval(state.timer);state.timer=null;}
    drawer.classList.remove('open');drawer.setAttribute('aria-hidden','true');if(mask)mask.hidden=true;
    var detail=document.getElementById('wb-detail');if(detail)detail.innerHTML='';
    /* v198：底層選股台沒有被 fixed 化，因此關閉 Drawer 不需要 window.scrollTo；原 scroll 直接保留。 */
    window.setTimeout(function(){
      state.closingDrawer=false;
      if(state.marketOpen && !document.hidden && !state.timer) state.timer=setInterval(updateQuotes,15000);
      ensureWorkbenchRankingRefresh();
    },700);
    return false;
  }
  document.getElementById('wb-close').onclick=function(e){return closeDrawer(e);};
  document.getElementById('wb-back').onclick=function(e){return closeDrawer(e);};
  mask.onclick=function(e){return closeDrawer(e);};
  if(mask){mask.addEventListener('touchmove',function(e){e.preventDefault();e.stopPropagation();},{passive:false});}
  document.addEventListener('click',function(e){
    if(!root.isConnected)return;
    var b=e.target&&e.target.closest?e.target.closest('#wb-close,#wb-back'):null;
    if(!b)return;
    /* iPhone 觸覺回饋：按鈕上蓋著透明開關，讓開關先震、再由它把點擊轉給按鈕。 */
    if(e.target.classList&&e.target.classList.contains('hx-cover'))return;
    e.preventDefault();e.stopPropagation();if(e.stopImmediatePropagation)e.stopImmediatePropagation();
    if(!state.closingDrawer)closeDrawer(e);
  },true);
  /* iPhone：詳情頁頂端的「回到選股清單」與 × 有時收不到 click（被觸覺開關或捲動手勢吃掉）。
     手指放開時直接關閉；手指有移動（在捲動）就不算。 */
  (function(){
    var start=null;
    document.addEventListener('touchstart',function(e){
      if(!root.isConnected){start=null;return;}
      var b=e.target&&e.target.closest?e.target.closest('#wb-close,#wb-back'):null;
      var t=e.touches&&e.touches[0];
      start=b&&t?{x:t.clientX,y:t.clientY,at:Date.now()}:null;
    },{capture:true,passive:true});
    document.addEventListener('touchend',function(e){
      if(!root.isConnected)return;
      if(e.target.classList&&e.target.classList.contains('hx-cover'))return;
      var b=e.target&&e.target.closest?e.target.closest('#wb-close,#wb-back'):null;
      var t=e.changedTouches&&e.changedTouches[0],s=start;start=null;
      if(!b||!s||!t)return;
      if(Math.abs(t.clientX-s.x)>12||Math.abs(t.clientY-s.y)>12||Date.now()-s.at>800)return;
      if(state.closingDrawer)return;
      closeDrawer(e);
    },{capture:true,passive:false});
  })();
  /* v193：關閉詳細頁不得觸發重新抓價／render；盤中更新只由既有 timer 負責。 */
  document.addEventListener('visibilitychange',function(){});
  try {
    load();
  } catch (error) {
    finishWorkbenchLoad('開啟失敗');
    status.textContent='選股台暫時無法開啟';
    rowsEl.innerHTML='<div class="wb-empty">請按「重新整理」重試。</div>';
    console.error('[台股 BOT] 選股台初始化失敗', error);
  }
})();
</script>'''
    body += ''''''

    # ETF 原始資料仍依短期／長期及四類分組；只在結果渲染完成後加入橫向類別選擇器。
    # 這樣不會改變既有分組、排名、前三檔與其餘收合的資料邏輯。
    body += '''<script>
(function(){
  var rows=document.getElementById('wb-rows');
  if(!rows)return;
  function arrange(period){
    if(!period||period.dataset.etfTabsReady==='1')return;
    var categories=Array.prototype.slice.call(period.querySelectorAll('.wb-etf-category'));
    if(!categories.length)return;
    period.dataset.etfTabsReady='1';
    var tabs=document.createElement('div');tabs.className='wb-etf-category-tabs';tabs.setAttribute('aria-label','ETF 類別');
    categories.forEach(function(category,index){
      var heading=category.querySelector('h4'),label=(heading&&heading.childNodes[0]&&heading.childNodes[0].textContent||'ETF 類別').trim();
      var button=document.createElement('button');button.type='button';button.className='wb-etf-category-tab'+(index===0?' active':'');button.textContent=label;button.dataset.etfCategory=String(index);button.setAttribute('aria-selected',index===0?'true':'false');
      button.onclick=function(){categories.forEach(function(item,itemIndex){var active=itemIndex===index;item.hidden=!active;tabs.children[itemIndex].classList.toggle('active',active);tabs.children[itemIndex].setAttribute('aria-selected',active?'true':'false');});};
      tabs.appendChild(button);if(index>0)category.hidden=true;
    });
    period.insertBefore(tabs,categories[0]);
  }
  function arrangeAll(){Array.prototype.slice.call(rows.querySelectorAll('.wb-etf-period')).forEach(arrange);}
  new MutationObserver(arrangeAll).observe(rows,{childList:true});
  arrangeAll();
})();
</script>'''
    return body.replace("__INITIAL_TAB__", html.escape(initial_tab, quote=True)) + "<style>" + WORKBENCH_TOUCH_CSS + "</style>"


def _workbench_score_changes_and_rows(snapshot, mode):
    rows = _workbench_screener_rows(mode, snapshot) if snapshot else []
    changes = []
    if mode != "blackhorse":
        return rows, changes
    change_map = _load_today_screener_score_changes(mode)
    labels = (("rev", "營收"), ("val", "估值"), ("mom", "產業動能"),
              ("streak_score", "連續性"), ("chip", "籌碼／技術"))
    for item in rows:
        chg = change_map.get(str(item.get("code") or ""))
        if not chg:
            continue
        item.setdefault("detail", {})["score_change"] = chg
        of, nf = chg.get("old_factors") or {}, chg.get("new_factors") or {}
        fc=[]
        for fk,label in labels:
            ov,nv=of.get(fk),nf.get(fk)
            if ov != nv:
                fc.append({"key":fk,"label":label,"old":ov,"new":nv})
        old_score,new_score=chg.get("old_score"),chg.get("new_score")
        delta=None
        try:
            if old_score is not None and new_score is not None:
                delta=float(new_score)-float(old_score)
        except Exception: pass
        changes.append({"code":str(item.get("code") or ""),"name":str(item.get("name") or item.get("code") or ""),
                        "old_score":old_score,"new_score":new_score,"delta":delta,
                        "changed_at":chg.get("changed_at"),"factors":fc})
    changes.sort(key=lambda x:str(x.get("changed_at") or ""), reverse=True)
    return rows, changes


def _workbench_holding_rows(uid):
    """只讀本人持股與已保存 watchlist_scores，供選股台 lazy tab 使用。"""
    positions=[]
    try:
        for position in merge_positions(get_positions(uid)):
            code=str(position.get("code") or "").strip()
            if re.fullmatch(r"\d{4,6}", code):
                positions.append(position)
    except Exception as exc:
        print(f"⚠️ 工作台讀取持股失敗：{exc}")
    if not positions:
        return [], {"available": True, "date": "未標日期"}
    codes=[str(x.get("code") or "").strip() for x in positions]
    holding_scores={}
    conn=None
    try:
        conn=get_db_connection();cur=conn.cursor()
        cur.execute("""
            SELECT DISTINCT ON (code) code, snapshot_date, total, chip, position, revenue, valuation,
                   close, support, resistance, asset_type, category, factor_revenue, factor_valuation,
                   factor_momentum, factor_streak, factor_chip_tech, factor_caps
            FROM watchlist_scores
            WHERE user_id=%s AND code=ANY(%s)
            ORDER BY code, snapshot_date DESC
        """,(str(uid),codes))
        for rr in cur.fetchall():
            holding_scores[str(rr[0])] = {"source_date":str(rr[1] or ""),"total":rr[2],"chip":rr[3],
                "position":rr[4],"revenue":rr[5],"valuation":rr[6],"close":rr[7],
                "support":rr[8],"resistance":rr[9],"asset_type":rr[10],"category":rr[11],
                "factor_revenue":rr[12],"factor_valuation":rr[13],"factor_momentum":rr[14],
                "factor_streak":rr[15],"factor_chip_tech":rr[16],"factor_caps":rr[17]}
        cur.close()
    except Exception as exc:
        print(f"⚠️ 工作台讀取持股評分快照失敗：{exc}")
    finally:
        if conn: release_db_connection(conn)
    # 持股頁第一層直接顯示目前權重。權重變化採「今日價格變動造成的估算」，
    # 不把缺資料猜成 0；此分頁本身是 lazy load，不阻塞選股台首屏。
    quote_map = {}
    try:
        live_quotes = fetch_quotes_bulk(codes)
        quote_map = {str(code): (q or {}) for code, q in live_quotes.items()}
    except Exception as exc:
        print(f"⚠️ 工作台持股即時報價略過：{exc}")
    value_rows=[]
    for position in positions:
        code=str(position.get("code") or "").strip();saved=holding_scores.get(code) or {}
        score=_workbench_number(saved.get("total"));score_date=str(saved.get("source_date") or "")
        shares=_workbench_number(position.get("shares"),0);cost=_workbench_number(position.get("cost"))
        saved_close=_workbench_number(saved.get("close"));q=quote_map.get(code) or {}
        live_close=_workbench_number(q.get("close")) or saved_close;live_pct=_workbench_number(q.get("pct"))
        market_value=(float(live_close)*float(shares) if live_close is not None and shares else None)
        value_rows.append({"position":position,"code":code,"score":score,"score_date":score_date,"shares":shares,"cost":cost,"saved_close":saved_close,"live_close":live_close,"live_pct":live_pct,"market_value":market_value})
    total_market_value=sum(float(x["market_value"] or 0) for x in value_rows)
    prior_values=[]
    for x in value_rows:
        v=float(x["market_value"] or 0);pct0=x["live_pct"]
        try:
            prior=v/(1+float(pct0)/100) if v>0 and pct0 is not None and (1+float(pct0)/100)>0 else None
        except (TypeError,ValueError,ZeroDivisionError): prior=None
        x["prior_value"]=prior; x["current_weight"]=(v/total_market_value*100) if total_market_value>0 else None; prior_values.append(prior)
    prior_total=sum(v for v in prior_values if v is not None)
    for x in value_rows:
        x["prior_weight"]=(x["prior_value"]/prior_total*100) if x["prior_value"] is not None and prior_total>0 else None
        x["weight_delta"]=(x["current_weight"]-x["prior_weight"]) if x["current_weight"] is not None and x["prior_weight"] is not None else None
    rows=[]
    for x in value_rows:
        position=x["position"];code=x["code"];score=x["score"];score_date=x["score_date"];shares=x["shares"];cost=x["cost"];saved_close=x["saved_close"];live_close=x["live_close"];live_pct=x["live_pct"]
        rows.append({"source":"持股","code":code,"name":_workbench_display_name(position,code),"industry":"個人庫存","score":score,"price":live_close,"change_pct":live_pct,"metric_label":"今日漲跌","institutional_lots":None,"signal":f"持有 {int(shares or 0):,} 股","quality":"已有自選股評分資料" if score is not None else None,"analysis_available":score is not None,"weight":x["current_weight"],"weight_delta":x["weight_delta"],"detail":{"average_cost":cost,"position_shares":shares,"bought_on":str(position.get("bought_on") or ""),"analysis_available":score is not None,"analysis_note":(f"自選股評分資料：{score_date}" if score is not None else "此庫存尚未有已保存的自選股評分資料"),"source_date":score_date,"score":score,"chip":saved.get("chip"),"position":saved.get("position"),"revenue":saved.get("revenue"),"valuation":saved.get("valuation"),"category":saved.get("category"),"factor_revenue":saved.get("factor_revenue"),"factor_valuation":saved.get("factor_valuation"),"factor_momentum":saved.get("factor_momentum"),"factor_streak":saved.get("factor_streak"),"factor_chip_tech":saved.get("factor_chip_tech"),"factor_caps":saved.get("factor_caps"),"snapshot_price":saved_close,"support":saved.get("support"),"resistance":saved.get("resistance"),"asset_type":saved.get("asset_type"),"live_price":live_close,"live_change_pct":live_pct,"weight":x["current_weight"],"weight_delta":x["weight_delta"]}})
    return rows,{"available":True,"date":max((r["detail"]["source_date"] for r in rows if r["detail"]["source_date"]),default="未標日期")}


def _build_workbench_core_payload(uid):
    """選股台首屏只讀兩份已保存快照；禁止在 HTTP 首屏做任何重掃描或額外排行查詢。

    黑馬：正式 screener 快照。
    雷達：盤中先讀最近 radar_live 快照，沒有才讀正式 radar 快照。
    成效、轉折、籌碼、ETF、持股與個人排行全部延後，不阻塞入口。
    """
    cache_key = "core:" + str(uid or "anonymous")
    now = time.time()
    with _workbench_snapshot_cache_lock:
        cached = _workbench_snapshot_cache.get(cache_key)
        if cached and now - cached.get("at", 0) < 60:
            return cached.get("value")

    sources = {
        "黑馬": {"available": False, "lazy": False},
        "雷達": {"available": False, "lazy": False},
        "轉折": {"available": True, "lazy": True, "note": "點開分頁後才載入最近有效轉折資料。"},
        "籌碼": {"available": True, "lazy": True, "note": "點開分頁後才載入最近有效籌碼資料。"},
        "ETF": {"available": True, "lazy": True, "note": "點開分頁後才載入最近有效 ETF 排名。"},
        "持股": {"available": True, "lazy": True, "note": "我的持股與已保存自選股評分；點開即可查看目前評分。"},
        "成效": {"available": True, "lazy": True, "note": "點開成效後才載入實驗資料。"},
    }
    rows=[]

    # 只做兩次極輕量快照讀取；任何一份失敗都不能阻塞另一份。
    try:
        snap = _load_persisted_screener_snapshot("blackhorse")
        if snap:
            rows.extend(_workbench_screener_rows("blackhorse", snap))
            sources["黑馬"].update({"available": True,
                "date": str(snap.get("source_date") or "未標日期"),
                "computed_at": str(snap.get("computed_at") or "")})
        else:
            started = _start_screener_background_refresh("blackhorse")
            sources["黑馬"].update(_screener_refresh_status("blackhorse", started))
            print("⚠️ 工作台首屏黑馬快照不可用，背景重建%s" % ("已啟動" if started else "已在執行"))
    except Exception as exc:
        print(f"⚠️ 工作台黑馬快照讀取失敗：{exc}")
        sources["黑馬"]["note"]="黑馬資料暫時無法載入，其他來源不受影響。"

    try:
        radar = None
        if _is_taiwan_intraday_window():
            try:
                radar = _load_recent_live_radar_snapshot(max_age_seconds=RADAR_LIVE_SNAPSHOT_MAX_AGE_SECONDS)
            except Exception as exc:
                print(f"⚠️ 工作台盤中雷達快照略過：{exc}")
        if radar:
            sources["雷達"].update({"available": True,
                "date": str(radar.get("source_date") or "未標日期"),
                "computed_at": str(radar.get("scan_finished_at") or ""),
                "intraday": True, "source": "盤中雷達快照"})
        else:
            radar = _load_persisted_screener_snapshot("radar")
            if radar:
                sources["雷達"].update({"available": True,
                    "date": str(radar.get("source_date") or "未標日期"),
                    "computed_at": str(radar.get("computed_at") or ""),
                    "intraday": False, "source": "最近已保存雷達資料"})
        if radar:
            radar_rows = _workbench_screener_rows("radar", radar)
            rows.extend(radar_rows)
            if not radar_rows:
                sources["雷達"].update({"no_candidates": True,
                    "note": "完整掃描已完成，但目前沒有通過雷達條件的標的。"})
        else:
            started = _start_screener_background_refresh(
                "radar", intraday=_is_taiwan_intraday_window(),
                radar_deep_limit=RADAR_SCHEDULED_DEEP_SCAN_LIMIT if _is_taiwan_intraday_window() else None)
            sources["雷達"].update(_screener_refresh_status("radar", started))
            print("⚠️ 工作台首屏雷達快照不可用，背景重建%s" % ("已啟動" if started else "已在執行"))
    except Exception as exc:
        print(f"⚠️ 工作台雷達快照讀取失敗：{exc}")
        sources["雷達"]["note"]="雷達資料暫時無法載入，其他來源不受影響。"

    # 分數變化不再阻塞首屏；點開黑馬／成效時再讀取。
    server_time=taiwan_now().isoformat()
    for meta in sources.values():
        if isinstance(meta,dict): meta.setdefault("server_time",server_time)
    seen=set();deduped=[]
    for row in rows:
        key=row.get("row_key") or (row.get("source"),row.get("code"))
        if key not in seen:
            seen.add(key);deduped.append(row)
    value={"ok":True,"rows":deduped,"sources":sources,
           "personal":{"positions":[],"rank_summary":{}},
           "score_changes":[],
           "market_open":bool(_is_taiwan_intraday_window()),
           "server_time":server_time,
           "note":"首屏只讀已保存的黑馬／雷達資料；分數變化、成效、轉折、籌碼、ETF、持股與排行均延後載入。"}
    with _workbench_snapshot_cache_lock:
        _workbench_snapshot_cache[cache_key]={"at":time.time(),"value":value}
    return value


def _mark_caution(rows):
    """中兩個以上警訊的股票，名單和內頁都標出來。"""
    flags = _caution_flags()
    for row in rows:
        found = caution.list_field(flags.get(row["code"]))
        if found:
            row["caution"] = found
    return rows


def _workbench_source_payload(uid, source):
    source=str(source or "").strip()
    if source in ("黑馬","雷達"):
        mode="blackhorse" if source=="黑馬" else "radar"
        snap = None
        snap_source = ""
        # 選股台必須先吃既有的程序內快照；只有沒有記憶體快取時才落到 Supabase。
        # 這是入口效能的關鍵：warmup 已經算好的結果不應再次建立 DB 讀取瓶頸。
        if mode == "radar" and _is_taiwan_intraday_window():
            try:
                snap = _load_recent_live_radar_snapshot(max_age_seconds=RADAR_LIVE_SNAPSHOT_MAX_AGE_SECONDS)
                if snap:
                    snap_source = "盤中雷達快照"
            except Exception as exc:
                print(f"⚠️ 工作台讀取盤中雷達快照失敗：{exc}")
        if not snap:
            try:
                snap, snap_source = _screener_recent_snapshot(mode)
            except Exception as exc:
                print(f"⚠️ 工作台讀取{source}最近快照失敗：{exc}")
                snap = None
        rows=_mark_caution(_workbench_screener_rows(mode, snap)) if snap else []
        # 快照缺失／過期／無效空清單不能被偽裝成「已載入 0 檔」；啟動背景重建並讓前端輪詢。
        if not snap:
            in_market = (mode == "radar" and _is_taiwan_intraday_window())
            started = _start_screener_background_refresh(
                mode, intraday=in_market,
                radar_deep_limit=RADAR_SCHEDULED_DEEP_SCAN_LIMIT if in_market else None)
            refresh_status = _screener_refresh_status(mode, started)
            return {"ok":True,"source":source,"rows":[],"score_changes":[],
                    "meta":{"available":False,**refresh_status,
                            "date":"尚無可用資料",
                            "source":"背景重新掃描",
                            "intraday": bool(_is_taiwan_intraday_window()),
                            "market_open": bool(_is_taiwan_intraday_window()),
                            "note": refresh_status["note"]}}
        # 黑馬首屏只讀快照；今日分數變化需要額外資料庫比對，不能阻塞首屏。
        changes=[]
        stale = bool(not _screener_snapshot_valid_for_today(snap)) if mode == "radar" else _blackhorse_snapshot_due(snap)[0]
        refresh_status = {}
        if stale:
            started = _start_screener_background_refresh(mode, intraday=_is_taiwan_intraday_window())
            refresh_status = _screener_refresh_status(mode, started)
        empty_radar = (mode == "radar" and not rows)
        diagnostics = ((snap or {}).get("radar_diagnostics") or
                       ((snap or {}).get("source_meta") or {}).get("radar_diagnostics") or {})
        deep_count = int(diagnostics.get("deep_candidate_count") or 0)
        qualified_count = int(diagnostics.get("spark_qualified_count") or 0)
        scan_limited = bool(mode == "radar" and deep_count and qualified_count > deep_count)
        market_open = bool(_is_taiwan_intraday_window())
        return {"ok":True,"source":source,"rows":rows,"score_changes":changes,
                "meta":{"available":True,
                        "building":bool(refresh_status.get("building")),
                        "stale":stale, "deferred":bool(refresh_status.get("deferred")),
                        "no_candidates":empty_radar,
                        "scan_limited":scan_limited,"deep_scanned":deep_count,
                        "intraday": market_open,
                        "market_open": market_open,
                        "computed_at": str((snap or {}).get("computed_at") or ""),
                        "quote_date": ((snap or {}).get("source_meta") or {}).get("quote_date"),
                        "quote_date_min": ((snap or {}).get("source_meta") or {}).get("quote_date_min"),
                        "unknown_quote_count": ((snap or {}).get("source_meta") or {}).get("unknown_quote_count", 0),
                        "refresh_interval_seconds": 1800 if mode == "blackhorse" else 600,
                        "note": (refresh_status.get("note", "") if stale else "完整掃描已完成，但目前沒有通過雷達條件的標的。" if empty_radar else ""),
                        "date":str((snap or {}).get("source_date") or "未標日期"),
                        "source":snap_source or "最近已保存資料"}}
    if source=="持股":
        rows,meta=_workbench_holding_rows(uid);return {"ok":True,"source":source,"rows":rows,"score_changes":[],"meta":meta}
    if source=="籌碼":
        result=build_chips_payload(allow_compute=False);rows=_mark_caution(_workbench_chips_rows(result))
        _refresh_chips_if_behind(result)
        return {"ok":True,"source":source,"rows":rows,"score_changes":[],"meta":{"available":bool(rows),"date":str(result.get("data_date") or "未標日期"),"note":result.get("source"),"gap":_institutional_gap_note()}}
    if source=="轉折":
        turning,fresh,src=_get_turning_web_snapshot()
        if not fresh:_start_turning_background_refresh()
        rows=_workbench_turning_rows(turning) if turning else []
        return {"ok":True,"source":source,"rows":rows,"score_changes":[],"meta":{"available":bool(rows),"date":str((turning or {}).get("data_date") or "未標日期"),"source":src,"fresh":fresh,"gap":_institutional_gap_note()}}
    if source=="ETF":
        payload,fresh,src=_load_etf_product_ranking_snapshot();rows=_workbench_etf_rows(payload) if payload else []
        return {"ok":True,"source":source,"rows":rows,"score_changes":[],"meta":{"available":bool(rows),"date":str((payload or {}).get("market_data_date") or (payload or {}).get("data_date") or "未標日期"),"source":src,"fresh":fresh}}
    return {"ok":False,"error":"不支援的工作台來源。"}


def render_workbench_page(tab=""):
    """工作台內容連同它的樣式；直接開籌碼網址也要用這份，不然版面會散掉。"""
    import home_chips
    import stock_page
    return (render_workbench_body(tab) + WORKBENCH_COMPACT_CSS + WORKBENCH_V2_CSS
            + f'<style>{home_chips.scoped_css("#wb-rows")}</style>'
            + "<style>" + (stock_page.ROW_CSS + caution.DETAIL_CSS).replace("#sp-detail", "#wb-detail") + stock_page.PANEL_CSS + "</style>")


@app.route("/web/workbench")
@web_login_required
def web_workbench(uid):
    """正式互動選股工作台：完整導覽使用 Loader；fragment 只回內容。"""
    body = render_workbench_page(request.args.get("tab"))
    if wants_fragment():
        return preserve_web_token(inject_csrf_inputs(body))
    return render_page("選股", body, nav_active="screener")


@app.route("/web/api/workbench/strategy-detail")
@web_login_required
def web_workbench_strategy_detail(uid):
    """按需載入單檔近 20 日法人買賣；首屏不呼叫。"""
    code = str(request.args.get("code") or "").strip()
    kind = str(request.args.get("kind") or "").strip()
    if not re.fullmatch(r"\d{4,6}", code) or kind != "institutional":
        return _workbench_json_response({"ok": False, "error": "參數不正確。"}, 400)
    try:
        conn = get_db_connection(); cur = conn.cursor()
        cur.execute("""
            SELECT trade_date, foreign_net_lots, trust_net_lots, dealer_net_lots, total_net_lots
            FROM inst_history WHERE code=%s
            ORDER BY trade_date DESC LIMIT 20
        """, (code,))
        rows=list(reversed(cur.fetchall())); cur.close(); release_db_connection(conn)
        data = [
            {"day": str(day), "foreign": _workbench_number(foreign),
             "trust": _workbench_number(trust), "dealer": _workbench_number(dealer),
             "net": _workbench_number(total)}
            for day, foreign, trust, dealer, total in rows
        ]
        return _workbench_json_response({"ok":True,"kind":kind,"code":code,"data":data,"note":"使用已保存法人歷史資料；點開才查詢，不影響研究室首屏。"})
    except Exception as exc:
        try: release_db_connection(conn)
        except Exception: pass
        print(f"⚠️ 研究圖表按需資料失敗（{kind}/{code}）：{exc}")
        return _workbench_json_response({"ok":False,"error":"詳細圖表資料暫時無法取得。"},503)


@app.route("/web/api/workbench/snapshot")
@web_login_required
def web_workbench_snapshot(uid):
    try:
        return _workbench_json_response(_build_workbench_core_payload(uid))
    except Exception as exc:
        print(f"❌ 工作台首屏快照 API 失敗（uid={uid}）：{exc}")
        return _workbench_json_response({"ok": False,"error": "工作台首屏暫時無法載入；沒有顯示推測資料。"}, 503)

_WORKBENCH_SOURCE_PAYLOAD_CACHE = {}

_WORKBENCH_SOURCE_PAYLOAD_CACHE_LOCK = threading.RLock()

_WORKBENCH_SOURCE_PAYLOAD_CACHE_MAX = 80


@app.route("/web/api/workbench/source")
@web_login_required
def web_workbench_source(uid):
    source = str(request.args.get("source") or "").strip()
    force_refresh = str(request.args.get("refresh") or "").strip().lower() in ("1", "true", "yes")
    # 來源快照更新頻率遠低於使用者切頁頻率；短暫快取避免重複搶 DB 連線。
    # 使用者主動／定時刷新時略過這層 25 秒回應快取，讀取最新持久化快照。
    ttl = 10 if source == "持股" else 25
    cache_key = (str(uid), source)
    now = time.monotonic()
    with _WORKBENCH_SOURCE_PAYLOAD_CACHE_LOCK:
        cached = _WORKBENCH_SOURCE_PAYLOAD_CACHE.get(cache_key)
        if not force_refresh and cached and now - cached[0] < ttl:
            print("⚡ 工作台來源命中短快取：%s" % source, flush=True)
            return _workbench_json_response(cached[1])
    try:
        payload = _workbench_source_payload(uid, source)
        if (isinstance(payload, dict) and payload.get("ok")
                and not ((payload.get("meta") or {}).get("building"))):
            with _WORKBENCH_SOURCE_PAYLOAD_CACHE_LOCK:
                if len(_WORKBENCH_SOURCE_PAYLOAD_CACHE) >= _WORKBENCH_SOURCE_PAYLOAD_CACHE_MAX:
                    oldest = min(_WORKBENCH_SOURCE_PAYLOAD_CACHE, key=lambda k: _WORKBENCH_SOURCE_PAYLOAD_CACHE[k][0])
                    _WORKBENCH_SOURCE_PAYLOAD_CACHE.pop(oldest, None)
                _WORKBENCH_SOURCE_PAYLOAD_CACHE[cache_key] = (time.monotonic(), payload)
        return _workbench_json_response(payload)
    except Exception as exc:
        import traceback
        print(f"❌ 工作台分頁 API 失敗（uid={uid}, source={source!r}）：{type(exc).__name__}: {exc}", flush=True)
        traceback.print_exc()
        # 回傳可辨識的錯誤類型，前端會顯示 HTTP 狀態與錯誤摘要；不暴露完整堆疊給使用者。
        return _workbench_json_response({"ok":False,"error":f"{type(exc).__name__}: {str(exc)[:240]}"},503)


@app.route("/web/api/workbench/quotes")
@web_login_required
def web_workbench_quotes(uid):
    if not _is_taiwan_intraday_window():
        return _workbench_json_response({"ok": True, "updates": [],
                                         "market_open": False,
                                         "note": "目前非一般盤中時段；維持既有正式收盤紀錄。"})
    requested = [code for code in str(request.args.get("codes") or "").split(",")
                 if re.fullmatch(r"\d{4,6}", code.strip())]
    requested = list(dict.fromkeys(code.strip() for code in requested))[:30]
    if not requested:
        return _workbench_json_response({"ok": True, "updates": [], "market_open": True})
    # 限制只能查工作台目前已有的快照標的，不讓權杖變成任意行情查詢 API。
    core = _build_workbench_core_payload(uid)
    allowed = {str(row.get("code")) for row in core.get("rows") or []}
    try:
        allowed.update(str(p.get("code")) for p in merge_positions(get_positions(uid)) if p.get("code"))
    except Exception:
        pass
    codes = [code for code in requested if code in allowed]
    if not codes:
        return _workbench_json_response({"ok": True, "updates": [], "market_open": True})
    try:
        official_quotes = _fetch_twse_mis_quotes(
            codes, force_refresh=False, quick_mode=True)
        updates = []
        for code in codes:
            # This endpoint is polled by the workbench UI. Never turn a missed
            # intraday quote into a forced 3-month history download: that path
            # can block a Gunicorn worker for minutes when MIS is unavailable.
            # The browser keeps its last valid value until the next MIS poll.
            quote_data = official_quotes.get(code)
            if not isinstance(quote_data, dict):
                continue
            price = _workbench_number(quote_data.get("close"))
            pct = _workbench_number(quote_data.get("pct"))
            if price is not None:
                updates.append({"code": code, "price": price, "change_pct": pct,
                                "updated_at": quote_data.get("updated_at") or quote_data.get("close_time"),
                                "source": quote_data.get("source") or "既有批次行情"})
        fetched_at = taiwan_now().strftime("%Y-%m-%d %H:%M:%S")
        return _workbench_json_response({"ok": True, "updates": updates, "market_open": True,
                                         "fetched_at": fetched_at,
                                         "note": "僅更新成功取得的官方盤中行情；暫缺標的保留畫面最後有效值，選股判斷維持最近完成資料。"})
    except Exception as exc:
        print(f"⚠️ 工作台盤中行情更新失敗（uid={uid}）：{exc}")
        return _workbench_json_response({"ok": False, "updates": [], "market_open": True,
                                         "note": "盤中行情暫時無法更新；保留最近有效紀錄。"}, 503)


@app.route("/web/screener")
@web_login_required
def web_screener(uid):
    mode = request.args.get("mode", "blackhorse")
    if mode == "review" and request.args.get("legacy") != "1":
        return redirect("/web/workbench?tab=成效")
    detail_request = request.args.get("detail") == "1"
    if mode == "turning":
        if not wants_fragment():
            return render_loading_shell(
                "轉折觀察", "screener",
                ["正在讀取最近一次轉折資料…", "若需更新，正在整理法人與行情…"],
                note="先顯示最近可用的真實資料；完整刷新不阻塞頁面。",
                staged=False)
        snapshot, fresh, source = _get_turning_web_snapshot()
        if snapshot is None:
            _start_turning_background_refresh()
            snapshot = {"data_date": None, "prior_days": 5, "items": []}
            note = "轉折資料正在準備，稍後重新整理即可看到結果。"
        elif fresh:
            note = None
        else:
            _start_turning_background_refresh()
            note = (f"目前先顯示{source}的最近結果（資料日 {snapshot.get('data_date') or '未標日期'}）；"
                    "最新法人與行情正在背景更新，不會阻塞本頁。")
        return respond_page("轉折觀察", render_turning_observation_web_body(
            snapshot, status_note=note), "screener")
    if not wants_fragment():
        # 選股台是全站最重的一頁（候選池上百檔），先秒回骨架再慢慢填
        return render_loading_shell(
            "選股台", "screener",
            (["正在讀取歷史推薦名單…", "正在抓現價比對…", "正在計算報酬與勝率…"]
             if mode == "review" else
             ["正在抓三大法人買賣超…", "正在抓月營收與估值…",
              "正在挑選候選池…",
              ("正在逐檔抓報價（上百檔）…" if mode != "radar"
               else "正在抓當日強勢股報價…"),
              "正在評分與排序…"]),
            note=("回頭比對過去推薦過的名單，需要抓這些股票的現價。"
                  if mode == "review" else
                  "先顯示最近成功資料，再補上最新選股結果。"),
            staged=(mode != "review"))

    if request.method == "GET" and wants_fragment() and request.args.get("fast") == "1" and mode != "review":
        return respond_page("選股台", render_screener_fast_summary(mode), "screener")

    # 完整片段（包含黑馬／雷達預覽後的 detail=1）一律先讀快照，
    # 不可因為使用者再次點擊或前端輪詢，又在 HTTP request 內同步掃描全市場。
    # 雷達盤中優先讀最近 10 分鐘定時 radar_live；只有完全沒有任何快照時，
    # 才做一次冷啟動背景工作，之後由 Render Cron 固定更新。
    snapshot_rows = None
    snapshot_skipped = 0
    snapshot_momentum = {}
    snapshot_source = None
    radar_diagnostics = {}
    live_radar_request = (mode == "radar" and detail_request)
    if (request.method == "GET" and wants_fragment()
            and mode in ("blackhorse", "radar")):
        if mode == "radar":
            live_snapshot = _load_recent_live_radar_snapshot(
                max_age_seconds=RADAR_LIVE_SNAPSHOT_MAX_AGE_SECONDS)
            if live_snapshot:
                live_meta = live_snapshot.get("source_meta") or {}
                live_cache = {
                    "at": time.time(),
                    "rows": live_snapshot.get("rows") or [],
                    "radar_live": True,
                    "skipped": live_snapshot.get("skipped", 0),
                    "momentum": live_snapshot.get("momentum") or {},
                    "source_date": live_snapshot.get("source_date"),
                    "scan_universe_count": live_snapshot.get("scan_universe_count") or live_meta.get("scan_universe_count"),
                    "scan_finished_at": live_snapshot.get("scan_finished_at") or live_meta.get("scan_finished_at"),
                    "radar_diagnostics": live_snapshot.get("radar_diagnostics") or live_meta.get("radar_diagnostics") or {},
                }
                _screener_cache["radar"] = live_cache
                snapshot_source = "盤中定時快照"
                snapshot_rows = list(live_cache.get("rows") or [])
                snapshot_skipped = live_cache.get("skipped", 0)
                snapshot_momentum = live_cache.get("momentum") or {}
                radar_diagnostics = live_cache.get("radar_diagnostics") or {}
            else:
                # 定時快照尚未到下一輪時，先顯示最近收盤結果，但明示不是盤中即時資料。
                recent, snapshot_source = _screener_recent_snapshot("radar")
                if recent is not None:
                    recent_cache = {
                        "at": time.time(),
                        "rows": recent.get("rows") or [],
                        "skipped": recent.get("skipped", 0),
                        "momentum": recent.get("momentum") or {},
                        "source_date": recent.get("source_date"),
                        "radar_diagnostics": recent.get("radar_diagnostics") or {},
                    }
                    _screener_cache["radar"] = recent_cache
                    snapshot_rows = list(recent_cache.get("rows") or [])
                    snapshot_skipped = recent_cache.get("skipped", 0)
                    snapshot_momentum = recent_cache.get("momentum") or {}
                    radar_diagnostics = recent_cache.get("radar_diagnostics") or {}
                else:
                    started = _start_screener_background_refresh(
                        "radar", intraday=True,
                        radar_deep_limit=RADAR_SCHEDULED_DEEP_SCAN_LIMIT)
                    state = ("已啟動一次冷啟動背景掃描；完成後本頁會自動顯示結果。"
                             if started else "已有背景掃描正在處理；完成後本頁會自動顯示結果。")
                    return respond_page("選股台", f'''<section class="screener-fast-card" data-screener-pending="1">
  <div class="screener-fast-state"><span class="screener-fast-state-mark"></span><div>
    <b>等待盤中雷達定時資料</b>
    <div class="screener-fast-note">{html.escape(state)}之後由每 10 分鐘排程更新；不在網頁請求中等待全市場掃描。</div>
  </div></div>
  <div class="screener-fast-note">資料源失敗時會保留真實錯誤狀態，不用空白或虛構數字代替。</div>
</section>''', "screener")
        else:
            recent, snapshot_source = _screener_recent_snapshot(mode)
            if recent is None:
                _start_screener_background_refresh(mode)
                return respond_page("選股台", _screener_building_fragment(mode), "screener")
            snapshot_rows = list(recent.get("rows") or [])
            snapshot_skipped = recent.get("skipped", 0)
            snapshot_momentum = recent.get("momentum") or {}
            radar_diagnostics = recent.get("radar_diagnostics") or {}

    limit = request.args.get("limit", "20")
    limit = int(limit) if limit.isdigit() and int(limit) in (10, 20, 50) else 20
    sort_key = request.args.get("sort", "score")
    min_score = request.args.get("min_score", "")
    max_pe = request.args.get("max_pe", "")
    industry_filter = request.args.get("industry", "")
    cat_filter = request.args.get("cat", "")   # 空=全部；僅作顯示篩選，不影響候選池
    view = request.args.get("view", "list")         # list=總排行, sector=依產業

    if mode == "review":
        return respond_page("選股台", build_review_body(), "screener")

    # 選股台每次要掃上百檔，是全站最耗資源的一頁。
    # 快取命中時很便宜，但快取過期後的重算不該讓人連續觸發。
    allowed, wait = rate_limit_ok(uid, "heavy")
    if not allowed:
        return respond_page("選股台", f"""
<div class="empty">查詢太頻繁了，請稍等 {wait} 秒再重新整理。<br><br>
<span style="font-size:12.5px">選股台每次要掃描上百檔股票並逐檔取得報價，
短時間內重複查詢會影響其他使用者。</span></div>""", "screener")

    # 先嘗試跨 worker 的完整快照；命中時不再先抓法人或逐檔 Yahoo 行情。
    # 若快照不存在、過期或來源日不合規，才走原本完整掃描流程。
    inst = None
    ind_map = {}
    if snapshot_rows is not None:
        rows = snapshot_rows
        skipped_liquidity = snapshot_skipped
        momentum = snapshot_momentum
        current_cache = _screener_cache.get(mode) or {}
        source_date = current_cache.get("source_date")
        if mode == "radar" and snapshot_source == "盤中定時快照":
            finished_at = current_cache.get("scan_finished_at") or "未標時間"
            source_note = (f'資料來源：盤中資料（每 {RADAR_LIVE_SNAPSHOT_INTERVAL_SECONDS // 60} 分鐘更新）；'
                           f'掃描完成 {str(finished_at).replace("T", " ")[:19]}；'
                           f'法人資料日 {source_date or "未標日期"}')
        else:
            source_note = (f'資料來源：{snapshot_source or "最近完整資料"}，資料日 '
                           f'{source_date or "未標日期"}；有新資料時會自動更新')
    else:
        if live_radar_request:
            # 盤中 detail 不能把全市場行情與深度技術計算放在 HTTP request 內；
            # 否則 Render 會先等到 request timeout，前端再也拿不到完成結果。
            # 由單例背景 worker 直接更新記憶體快取，前端以 detail 輪詢取得。
            radar_cache = _screener_cache.get("radar") or {}
            live_snapshot = _load_recent_live_radar_snapshot(
                max_age_seconds=RADAR_LIVE_SNAPSHOT_MAX_AGE_SECONDS)
            if live_snapshot:
                live_meta = live_snapshot.get("source_meta") or {}
                radar_cache = {
                    "at": time.time(),
                    "rows": live_snapshot.get("rows") or [],
                    "radar_live": True,
                    "skipped": live_snapshot.get("skipped", 0),
                    "momentum": live_snapshot.get("momentum") or {},
                    "source_date": live_snapshot.get("source_date"),
                    "scan_universe_count": live_snapshot.get("scan_universe_count") or live_meta.get("scan_universe_count"),
                    "scan_finished_at": live_snapshot.get("scan_finished_at") or live_meta.get("scan_finished_at"),
                    "radar_diagnostics": live_snapshot.get("radar_diagnostics") or live_meta.get("radar_diagnostics") or {},
                }
                _screener_cache["radar"] = radar_cache
            finished_at = radar_cache.get("scan_finished_at")
            scan_is_recent = False
            if finished_at:
                try:
                    finished_dt = datetime.fromisoformat(str(finished_at).replace("Z", "+00:00"))
                    if finished_dt.tzinfo is None:
                        finished_dt = finished_dt.replace(tzinfo=TW_TZ)
                    scan_is_recent = (taiwan_now() - finished_dt.astimezone(TW_TZ)).total_seconds() <= RADAR_LIVE_SNAPSHOT_MAX_AGE_SECONDS
                except (TypeError, ValueError):
                    scan_is_recent = False
            if not scan_is_recent:
                _start_screener_background_refresh(
                    "radar", intraday=True,
                    radar_deep_limit=RADAR_SCHEDULED_DEEP_SCAN_LIMIT)
                return respond_page("選股台", f'''<section class="screener-fast-card" data-screener-pending="1">
  <div class="screener-fast-state"><span class="screener-fast-state-mark"></span><div>
    <b>即時雷達全市場掃描中</b>
    <div class="screener-fast-note">正在取得全市場最新行情與雷達訊號；完成後本頁會自動更新，不展示舊報酬率。</div>
  </div></div>
  <div class="screener-fast-note">本次掃描由背景單例執行，避免網頁請求逾時；若資料源失敗，完成後會明示真實原因。</div>
</section>''', "screener")
            rows = list(radar_cache.get("rows") or [])
            skipped_liquidity = radar_cache.get("skipped", 0)
            momentum = radar_cache.get("momentum") or {}
            radar_diagnostics = radar_cache.get("radar_diagnostics") or {}
            source_date = radar_cache.get("source_date") or _screener_source_date()
            scan_count = int(radar_cache.get("scan_universe_count") or 0)
            finished_text = str(finished_at).replace("T", " ")[:19]
            source_note = (f'資料來源：雷達即時全市場掃描，已掃 {scan_count or "全市場"} 檔；'
                           f'行情更新時間 {finished_text}；法人資料日 {source_date or "未標日期"}')
        else:
            persisted = _load_persisted_screener_snapshot(mode)
            persisted_hit = bool(persisted and _screener_snapshot_valid_for_today(persisted))
            if persisted_hit:
                rows, skipped_liquidity, momentum = compute_screener_rows(mode)
                source_note = (f'資料來源：最近一次完整資料，資料日 '
                               f'{persisted.get("source_date") or "未標日期"}')
            else:
                # 無完整快照時不要讓使用者的頁面請求同步等待全市場抓價。
                # 仍使用同一套 compute_screener_rows 選股邏輯，只把全量計算移至背景；
                # 前端沿用既有 pending fragment 自動輪詢，不更動任何版面。
                started = _start_screener_background_refresh(mode)
                # 若同模式已有 worker，仍回傳 pending，前端會持續輪詢；
                # 若本次成功啟動，背景 worker 完成後快照會由 compute_screener_rows 寫入。
                pending_html = _screener_building_fragment(mode, _screener_source_date())
                if not started:
                    pending_html = pending_html.replace(
                        '系統每 5 秒自動檢查背景結果',
                        '同模式已有背景工作執行中，系統每 5 秒自動檢查結果')
                return respond_page("選股台", pending_html, "screener")
    # 直接網址、warmup 快照與 fragment 走不同分支；統一從同一份
    # worker cache 回填雷達診斷，避免零結果頁只剩「沒有符合條件」。
    if mode == "radar" and not radar_diagnostics:
        radar_diagnostics = (_screener_cache.get("radar") or {}).get(
            "radar_diagnostics") or {}
    rows = list(rows)   # 複製一份再篩選排序，避免就地排序動到快取裡那份
    unfiltered_row_count = len(rows)

    # ── 篩選 ──
    if min_score.isdigit():
        rows = [r for r in rows
                if r["score"] is not None and r["score"] >= int(min_score)]
    try:
        if max_pe:
            rows = [r for r in rows if r["pe"] and r["pe"] <= float(max_pe)]
    except ValueError:
        pass
    if industry_filter:
        rows = [r for r in rows if r["industry"] == industry_filter]
    if cat_filter:
        rows = [r for r in rows if r["category"] == cat_filter]

    # ── 雷達專屬篩選：型態導向，不用分數 ──
    if mode == "radar":
        bk = request.args.get("breakout", "")
        if bk == "60":
            rows = [r for r in rows if r["breakout"] == "季線新高"]
        elif bk == "20":
            rows = [r for r in rows if r["breakout"] in ("季線新高", "破月高")]
        try:
            min_vol = float(request.args.get("min_vol", "") or 0)
            if min_vol:
                rows = [r for r in rows
                        if r.get("vol_ratio") and r["vol_ratio"] >= min_vol]
        except ValueError:
            pass
        min_streak = request.args.get("min_streak", "")
        if min_streak.isdigit():
            rows = [r for r in rows if r["streak"] >= int(min_streak)]

    # ── 排序 ──
    sorters = {
        "score": lambda r: (r["score"] if r["score"] is not None else -1),
        "pct": lambda r: r["pct"],
        "yoy": lambda r: r["cum_yoy"] if r["cum_yoy"] is not None else -999,
        "pe": lambda r: -r["pe"] if r["pe"] else -9999,
        "streak": lambda r: r["streak"],
        "turnover": lambda r: r["turnover"],
        "yield": lambda r: r["yield"] if r.get("yield") else -1,
        "pb": lambda r: -r["pb"] if r.get("pb") else -9999,
    }
    if cat_filter == "金融" and sort_key == "score":
        sort_key = "yield"   # 金融股沒有分數，改用殖利率當預設排序
    if mode == "radar":
        # 突破位階 → 量能倍數 → 連買天數 → 漲幅，不加總成單一分數
        def radar_key(r):
            bk = 2 if r["breakout"] == "季線新高" else (1 if r["breakout"] else 0)
            fatigue = -1 if (r.get("up_streak") or 0) >= 5 else 0
            return (bk + fatigue, r.get("vol_ratio") or 0, r["streak"], r["pct"])
        radar_sorters = {
            "pattern": radar_key,
            "vol": lambda r: (r.get("vol_ratio") or 0,),
            "pct": lambda r: (r["pct"],),
            "streak": lambda r: (r["streak"],),
            "turnover": lambda r: (r["turnover"],),
        }
        rows.sort(key=radar_sorters.get(sort_key, radar_key), reverse=True)
    else:
        rows.sort(key=sorters.get(sort_key, sorters["score"]), reverse=True)
    shown = rows[:limit]

    # ── 分數分布：判斷今天整體訊號強不強 ──
    bands = [(80, "80 以上"), (70, "70–79"), (60, "60–69"), (0, "60 以下")]
    dist, rest = [], sorted(rows, key=lambda r: (r["score"] or -1), reverse=True)
    for i, (lo, label) in enumerate(bands):
        hi = bands[i - 1][0] if i else 999
        n = len([r for r in rest if r["score"] is not None
                 and lo <= r["score"] < hi])
        dist.append((label, n))

    industries = sorted({r["industry"] for r in rows})

    # ── 依產業檢視 ──
    # 總排行容易被當紅族群整片佔滿，看不到其他產業有沒有東西。
    # 這裡改成「每個有動能的產業各出代表」，並依產業動能排序，
    # 讓「哪些族群正在成長」和「該族群裡誰最強」兩個問題分開回答。
    sector_blocks = []
    if view == "sector":
        by_ind = {}
        for r in rows:
            by_ind.setdefault(r["industry"], []).append(r)
        ranked_inds = []
        for ind_txt, members in by_ind.items():
            members.sort(key=lambda x: (x["score"] or -1), reverse=True)
            code_of = next((c for c, v in ind_map.items()
                            if industry_name(v) == ind_txt), None)
            st = momentum.get(ind_map.get(code_of)) if code_of else None
            ranked_inds.append({
                "name": ind_txt,
                "p75": st["p75"] if st else None,
                "median": st["median"] if st else None,
                "count": st["count"] if st else None,
                "members": members,
            })
        # 有產業動能資料的排前面，並依領先群成長率高低排序
        ranked_inds.sort(key=lambda x: (x["p75"] is not None,
                                        x["p75"] if x["p75"] is not None else 0),
                         reverse=True)
        sector_blocks = ranked_inds

    def opt(v, t, cur):
        return f'<option value="{v}"{" selected" if str(cur) == str(v) else ""}>{t}</option>'

    def radar_row(r):
        """
        雷達不給綜合分數。雷達回答的是「今天什麼在動、動在什麼位置」，
        那是型態問題不是估值問題；硬給一個總分只會跟黑馬混淆。
        """
        badge = (f'<span class="badge">{r["breakout"]}</span>'
                 if r["breakout"] else '<span class="badge muted">區間內</span>')
        state = r.get("radar_state") or "狀態資料不足"
        state_class = "" if state in ("真正帶量突破", "帶量上漲") else " muted"
        state_badge = f'<span class="badge{state_class}">{state}</span>'
        q = r.get("data_quality") or {}
        missing = "、".join(q.get("missing") or [])
        quality = f'資料 {q.get("valid", 0)}/{q.get("total", 0)}'
        if missing:
            quality += f'・缺 {missing}'
        vr = r.get("vol_ratio")
        vol_txt = f"{vr:.1f} 倍" if vr else "—"
        vol_cls = "hot" if vr and vr >= 2 else ("warm" if vr and vr >= 1.5 else "")
        streak_txt = f"{r['streak']} 日" if r["streak"] else "—"
        return f"""
<div class="row">
  <div><span class="name">{r['name']}</span><span class="code">{r['code']}</span>{badge}{state_badge}</div>
  <div class="price">{fmt_pct(r['pct'])}</div>
  <div class="meta">
    <span><em>價</em> <span class="num">{r['close']:,.2f}</span></span>
    <span><em>量能</em> <span class="num {vol_cls}">{vol_txt}</span>（20日均量）</span>
    <span><em>距高點</em> <span class="num">{f"{r['pos']:+.1f}%" if r['pos'] is not None else '—'}</span></span>
    <span><em>連買</em> {streak_txt}</span>
    <span><em>金額</em> <span class="num">{r['turnover']:.1f}</span> 億</span>
    <span><em>產業</em> {r['industry']}</span>
    <span><em>資料</em> {quality}</span>
  </div>
</div>"""

    CAT_TAG = {"電子": "電", "傳產": "傳", "金融": "金"}

    def stock_row(r):
        cat_tag = (f'<span class="cat cat-{r["category"]}">'
                   f'{CAT_TAG.get(r["category"], "")}</span>')
        badge = (f'<span class="badge">{r["breakout"]}</span>'
                 if r["breakout"] else "")
        q = r.get("data_quality") or {}
        missing = "、".join(q.get("missing") or [])
        quality = f'資料 {q.get("valid", 0)}/{q.get("total", 0)}'
        if missing:
            quality += f'・缺 {missing}'
        quality_badge = f'<span class="badge muted">{quality}</span>'
        if r["score"] is None:
            # 金融股不評分，只列事實
            return f"""
<div class="row">
  <div>{cat_tag}<span class="name">{r['name']}</span><span class="code">{r['code']}</span>{badge}{quality_badge}</div>
  <div class="price num">{r['close']:,.2f}</div>
  <div class="meta">
    <span><em>產業</em> {r['industry']}</span>
    <span><em>PB</em> {f"{r['pb']:.2f}" if r['pb'] else '—'}</span>
    <span><em>殖利率</em> {f"{r['yield']:.1f}%" if r['yield'] else '—'}</span>
    <span><em>PE</em> {f"{r['pe']:.1f}" if r['pe'] else '—'}</span>
    <span><em>連買</em> {r['streak']} 日</span>
    <span><em>距高點</em> {f"{r['pos']:+.1f}%" if r['pos'] is not None else '—'}</span>
    <span><em>金額</em> <span class="num">{r['turnover']:.1f}</span> 億</span>
  </div>
  <div class="chg">{fmt_pct(r['pct'])}</div>
</div>"""
        c = r["caps"]
        extra = (f'<span><em>PEG代理</em> {r["peg"]:.2f}</span>' if r["peg"]
                 else (f'<span><em>PB</em> {r["pb"]:.2f}</span>' if r["pb"] else ""))
        return f"""
<div class="row">
  <div>{cat_tag}<span class="name">{r['name']}</span><span class="code">{r['code']}</span>{badge}{quality_badge}</div>
  <div class="price num">{r['score']}<span class="sub">分</span></div>
  <div class="meta">
    <span><em>價</em> <span class="num">{r['close']:,.2f}</span> {fmt_pct(r['pct'])}</span>
    <span><em>營收年增</em> {f"{r['cum_yoy']:+.1f}%" if r['cum_yoy'] is not None else '—'}</span>
    <span><em>PE</em> {f"{r['pe']:.1f}" if r['pe'] else '—'}</span>
    {extra}
    <span><em>殖利率</em> {f"{r['yield']:.1f}%" if r['yield'] else '—'}</span>
    <span><em>連買</em> {r['streak']} 日</span>
    <span><em>金額</em> <span class="num">{r['turnover']:.1f}</span> 億</span>
  </div>
  <div class="chg sub">營收{r['rev']}/{c[0]}·估值{r['val']}/{c[1]}·產業{r['mom']}/{c[2]}·籌碼{r['streak_score']}/{c[3]}·技術{r['chip']}/{c[4]}</div>
  <div class="bar"><div style="width:{r['score']}%"></div></div>
</div>"""

    def sector_block(b, per):
        mom = (f'領先群 {b["p75"]:+.1f}%・中位 {b["median"]:+.1f}%・{b["count"]} 家'
               if b["p75"] is not None else '無產業動能資料')
        picks = "".join(stock_row(r) for r in b["members"][:per])
        return f"""
<div class="sector">
  <div class="sector-head">
    <span class="sector-name">{b['name']}</span>
    <span class="sector-mom">{mom}</span>
  </div>
  <div class="rows">{picks}</div>
</div>"""

    if mode == "radar":
        controls = f"""
<form method="get" class="controls">
  <input type="hidden" name="mode" value="radar">
  <input type="hidden" name="cat" value="{cat_filter}">
  <input type="hidden" name="view" value="list">
  <div class="fields">
    <div><label>排序</label><select name="sort" onchange="this.form.requestSubmit()">
      {opt('pattern','型態（突破→量能→連買）',sort_key)}
      {opt('vol','量能倍數',sort_key)}{opt('pct','當日漲幅',sort_key)}
      {opt('streak','法人連買天數',sort_key)}{opt('turnover','成交金額',sort_key)}
    </select></div>
    <div><label>突破狀態</label><select name="breakout" onchange="this.form.requestSubmit()">
      {opt('','不限',request.args.get('breakout',''))}
      {opt('60','僅創季線新高',request.args.get('breakout',''))}
      {opt('20','已突破月高以上',request.args.get('breakout',''))}
    </select></div>
    <div><label>量能倍數</label><select name="min_vol" onchange="this.form.requestSubmit()">
      {opt('','不限',request.args.get('min_vol',''))}
      {opt('1.5','≥ 1.5 倍',request.args.get('min_vol',''))}
      {opt('2','≥ 2 倍',request.args.get('min_vol',''))}
      {opt('3','≥ 3 倍',request.args.get('min_vol',''))}
    </select></div>
    <div><label>法人連買</label><select name="min_streak" onchange="this.form.requestSubmit()">
      {opt('','不限',request.args.get('min_streak',''))}
      {opt('2','≥ 2 日',request.args.get('min_streak',''))}
      {opt('3','≥ 3 日',request.args.get('min_streak',''))}
      {opt('5','≥ 5 日',request.args.get('min_streak',''))}
    </select></div>
    <div><label>顯示筆數</label><select name="limit" onchange="this.form.requestSubmit()">
      {opt(10,'10 筆',limit)}{opt(20,'20 筆',limit)}{opt(50,'50 筆',limit)}
    </select></div>
  </div>
</form>"""
    else:
        controls = f"""
<form method="get" class="controls">
  <input type="hidden" name="mode" value="{mode}">
  <input type="hidden" name="view" value="{view}">
  <input type="hidden" name="cat" value="{cat_filter}">
  <div class="fields">
    <div><label>排序</label><select name="sort" onchange="this.form.requestSubmit()">
      {'' if cat_filter == '金融' else opt('score','綜合分數',sort_key)}{opt('pct','當日漲幅',sort_key)}
      {opt('yoy','營收年增',sort_key)}{opt('pe','本益比（低→高）',sort_key)}
      {opt('streak','法人連買天數',sort_key)}{opt('turnover','成交金額',sort_key)}
      {opt('yield','殖利率',sort_key)}{opt('pb','股價淨值比（低→高）',sort_key)}
    </select></div>
    <div><label>顯示筆數</label><select name="limit" onchange="this.form.requestSubmit()">
      {opt(10,'10 筆',limit)}{opt(20,'20 筆',limit)}{opt(50,'50 筆',limit)}
    </select></div>
    {'' if cat_filter == '金融' else f'''<div><label>最低分數</label><select name="min_score" onchange="this.form.requestSubmit()">
      {opt('','不限',min_score)}{opt(60,'60 以上',min_score)}
      {opt(70,'70 以上',min_score)}{opt(80,'80 以上',min_score)}
    </select></div>'''}
    <div><label>本益比上限</label><select name="max_pe" onchange="this.form.requestSubmit()">
      {opt('','不限',max_pe)}{opt(15,'15 倍',max_pe)}{opt(20,'20 倍',max_pe)}
      {opt(30,'30 倍',max_pe)}{opt(50,'50 倍',max_pe)}
    </select></div>
    <div><label>產業</label><select name="industry" onchange="this.form.requestSubmit()">
      {opt('','全部',industry_filter)}
      {''.join(opt(i, i, industry_filter) for i in industries)}
    </select></div>
    <div><label>類股範圍</label><select name="cat" onchange="this.form.requestSubmit()">
      {opt('','全部',cat_filter)}
      {opt('電子','電子科技',cat_filter)}
      {opt('傳產','傳統產業',cat_filter)}
      {opt('金融','金融保險',cat_filter)}
    </select></div>
  </div>
</form>"""

    n_60 = len([r for r in rows if r["breakout"] == "季線新高"])
    n_20 = len([r for r in rows if r["breakout"] == "破月高"])
    n_vol = len([r for r in rows if (r.get("vol_ratio") or 0) >= 2])
    n_streak = len([r for r in rows if r["streak"] >= 3])
    # 金融股不評分，分數分布全是 0，改列對它有意義的統計
    n_pb1 = len([r for r in rows if r.get("pb") and r["pb"] <= 1.0])
    n_dy4 = len([r for r in rows if r.get("yield") and r["yield"] >= 4])
    fin_dist = (f'<span class="dist-item"><b>{n_pb1}</b> 檔 PB≤1</span>'
                f'<span class="dist-item"><b>{n_dy4}</b> 檔殖利率≥4%</span>'
                f'<span class="dist-item"><b>{len([r for r in rows if r["streak"] >= 3])}</b>'
                f' 檔連買≥3日</span>')

    radar_dist = (f'<span class="dist-item"><b>{n_60}</b> 檔創季線新高</span>'
                  f'<span class="dist-item"><b>{n_20}</b> 檔破月高</span>'
                  f'<span class="dist-item"><b>{n_vol}</b> 檔量能≥2倍</span>'
                  f'<span class="dist-item"><b>{n_streak}</b> 檔連買≥3日</span>')

    cat_counts = {}
    for r in rows:
        cat_counts[r["category"]] = cat_counts.get(r["category"], 0) + 1
    cat_html = "".join(
        f'<span class="dist-item"><b>{cat_counts.get(k, 0)}</b> 檔{k}</span>'
        for k in ("電子", "傳產", "金融"))

    dist_html = "".join(
        f'<span class="dist-item"><b>{n}</b> 檔 {label}</span>' for label, n in dist)

    row_fn = radar_row if mode == "radar" else stock_row
    per_sector = 2 if limit >= 20 else 1
    if mode == "radar":
        view = "list"   # 雷達不看產業動能，依產業檢視對它沒有意義
    if view == "sector" and not ind_map:
        # 持久化 rows 已含產業名稱；只有依產業檢視需要補讀產業代碼對照，
        # 不讓預設總排行為了非必要資訊再等待共享資料。
        ind_map = get_industry_map() or {}
        by_ind = {}
        for r in rows:
            by_ind.setdefault(r["industry"], []).append(r)
        ranked_inds = []
        for ind_txt, members in by_ind.items():
            members.sort(key=lambda x: (x["score"] or -1), reverse=True)
            code_of = next((c for c, v in ind_map.items()
                            if industry_name(v) == ind_txt), None)
            st = momentum.get(ind_map.get(code_of)) if code_of else None
            ranked_inds.append({"name": ind_txt, "p75": st["p75"] if st else None,
                                "median": st["median"] if st else None,
                                "count": st["count"] if st else None,
                                "members": members})
        ranked_inds.sort(key=lambda x: (x["p75"] is not None,
                                        x["p75"] if x["p75"] is not None else 0),
                         reverse=True)
        sector_blocks = ranked_inds

    if view == "sector":
        main_html = ("".join(sector_block(b, per_sector) for b in sector_blocks)
                     or '<div class="empty">沒有符合條件的標的，試著放寬篩選。</div>')
        count_note = f"{len(sector_blocks)} 個產業・每個產業取前 {per_sector} 名"
    else:
        if shown:
            main_html = '<div class="rows">' + "".join(row_fn(r) for r in shown) + '</div>'
        elif mode == "radar" and unfiltered_row_count == 0:
            main_html = _render_radar_empty_state(
                radar_diagnostics, skipped_liquidity=skipped_liquidity)
        elif mode == "radar":
            main_html = _render_radar_empty_state(
                radar_diagnostics, skipped_liquidity=skipped_liquidity,
                filtered_out_count=unfiltered_row_count)
        else:
            main_html = f'''<div class="empty">沒有符合條件的標的。<br><br>
<span style="font-size:12.5px">
{cat_filter + "類" if cat_filter else ""}目前沒有同時滿足「法人買超」與流動性門檻
（電子 10 元／1 億，傳產與金融 8 元／0.3 億）的標的，
其中 {skipped_liquidity} 檔因流動性被排除。<br>
可試著切換類股範圍，或放寬上方篩選條件。</span></div>'''
        count_note = f"共 {len(rows)} 檔符合條件"

    body = f"""
<div class="tabs">
  <a href="/web/screener?mode=blackhorse&view={view}&cat={cat_filter}"
     class="{'on' if mode != 'radar' else ''}">黑馬</a>
  <a href="/web/screener?mode=radar&view={view}&cat={cat_filter}"
     class="{'on' if mode == 'radar' else ''}">雷達</a>
  <a href="/web/chips">籌碼超人</a>
  <a href="/web/screener?mode=review">成效</a>
  <a href="/web/screener?mode=turning">轉折觀察</a>
  {'' if mode == 'radar' else f'''<span class="tabs-gap"></span>
  <a href="/web/screener?mode={mode}&view=list&cat={cat_filter}"
     class="{'on' if view != 'sector' else ''}">總排行</a>
  <a href="/web/screener?mode={mode}&view=sector&cat={cat_filter}"
     class="{'on' if view == 'sector' else ''}">依產業</a>'''}
</div>
<div class="mode-note">{
  ('' if mode == 'radar' else CATEGORY_NOTE.get(cat_filter, ''))}{
  '候選池為電子 90 檔＋傳產 60 檔＋金融 30 檔（各類分別取近 10 日累計買超前段），'
  '每檔用所屬類別的權重評分後合併排名——電子看成長與 PEG，傳產看 PB 與殖利率，金融不評分。'
  if mode != 'radar' else
  '當日法人買超且漲幅 1.5% 以上，涵蓋全部類股。雷達看的是型態與位階，'
  '不給綜合分數——「今天什麼在動」跟「什麼值得抱幾個月」是兩個問題。'}{
  '　產業依「領先群營收年增率」由高至低排列。' if view == 'sector' else ''}<br>
  <span class="source-note">{html.escape(source_note)}</span></div>

<div class="dist">{radar_dist if mode == "radar" else (fin_dist if cat_filter == "金融" else dist_html + cat_html)}<span class="dist-note">{count_note}</span></div>
{controls}
{main_html}
"""
    return respond_page("選股台", body, "screener")
