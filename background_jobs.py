"""背景工作：排隊執行、記憶體門檻、工作紀錄。"""
import os
import resource
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from db_core import get_db_connection, release_db_connection
from flask import has_request_context, request
from tw_calendar import taiwan_now, taiwan_today


# Scheduled market jobs share a single 512 MiB web instance. Serialize their
# heavy phases so the nightly warm-up cannot overlap a portfolio snapshot or
# a full-market scan and evict the web process while users are trading.
_BACKGROUND_JOB_EXECUTOR = ThreadPoolExecutor(
    max_workers=1, thread_name_prefix="serialized-market-jobs")

_BACKGROUND_JOB_SUBMISSION_LOCK = threading.RLock()

_BACKGROUND_JOB_QUEUED = set()

# Daily snapshot and warm-up threads cap nested history downloads; web requests
# keep their own concurrency settings. Never mutate a global worker count.
_DAILY_SNAPSHOT_DOWNLOAD_CONTEXT = threading.local()


def _reclaim_market_scan_memory():
    from market_scan_memory import cache_owners, reclaim
    return reclaim(cache_owners())


def _background_work_memory_safe(reserve_mb=160, label="背景工作"):
    """Reclaim disposable caches, then measure again; never relax the reserve.

    label 是被擋下的工作名稱，略過時寫進日誌，才知道是誰被擋。
    """
    detail = []

    def used():
        total = _current_process_rss_bytes()
        # Container usage counts reclaimable file cache; the kernel drops it before any
        # OOM kill. Leave out inactive and unmapped active file pages plus reclaimable slab;
        # mapped file pages (running code and libraries) still count as used.
        for path, stat_path, stat_key in (
                ("/sys/fs/cgroup/memory.current", "/sys/fs/cgroup/memory.stat", "inactive_file"),
                ("/sys/fs/cgroup/memory/memory.usage_in_bytes", "/sys/fs/cgroup/memory/memory.stat", "total_inactive_file")):
            try:
                with open(path, "r", encoding="utf-8") as stream:
                    usage = int(stream.read().strip())
            except (OSError, ValueError):
                continue
            stat = {}
            try:
                with open(stat_path, "r", encoding="utf-8") as stream:
                    for line in stream:
                        name, _, value = line.partition(" ")
                        stat[name] = int(value.strip())
            except (OSError, ValueError):
                stat = {}
            prefix = "total_" if stat_key.startswith("total_") else ""
            mapped = stat.get(prefix + "file_mapped", stat.get(prefix + "mapped_file"))
            active = max(0, stat.get(prefix + "active_file", 0) - mapped) if mapped is not None else 0
            reclaimable = stat.get(stat_key, 0) + active + stat.get("slab_reclaimable", 0)
            detail[:] = [usage, stat.get("anon", stat.get("total_rss", 0)), reclaimable]
            total = max(total, usage - reclaimable)
            break
        return total / (1024 * 1024)
    try:
        rss_mb = used()
        limit_mb = float(RENDER_MEMORY_LIMIT_MB or 512)
        threshold = max(180.0, limit_mb - float(reserve_mb))
        if rss_mb >= threshold and _reclaim_market_scan_memory():
            before = rss_mb
            rss_mb = used()
            print("市場掃描快取回收：%.0f → %.0f MiB" % (before, rss_mb), flush=True)
        safe = rss_mb < threshold
        if not safe:
            container = "%.0f（可回收 %.0f）" % (detail[0] / 1048576, detail[2] / 1048576) if detail else "—"
            print("⚠️ 略過 %s：本程序 %.0f、容器 %s、採計 %.0f、門檻 %.0f MiB" %
                  (label, _current_process_rss_bytes() / 1048576, container, rss_mb, threshold), flush=True)
        return safe
    except Exception:
        print("⚠️ 無法確認記憶體餘裕，略過 %s" % label, flush=True)
        return False

# ── 背景工作 ──
# cron-job.org 的請求有 30 秒上限，但每日快照要逐一處理每個使用者的持股、
# 逐檔抓報價，一定超過。排程的意義是「準時觸發」而不是「等它做完」，
# 所以端點立刻回應，實際工作丟到背景執行緒。
#
# 狀態存資料庫而不是記憶體：gunicorn 開多個 worker 時，工作在 A 執行、
# 查詢卻可能連到 B，記憶體版本會看到空的；服務重啟也會全部消失。
JOB_STALE_MINUTES = 30   # 超過這麼久還標示執行中，視為當掉的殘留

JOB_RECOVERY_MINUTES = {"每日快照": 5, "短線盤中更新檢查": 5, "盤中雷達快照": 20}

# 每個網頁程序啟動時換一個新的代號（_start_boot_background_jobs），用來認出「被部署中斷的上一個程序」留下的工作。
_JOB_BOOT_ID = uuid.uuid4().hex

_JOB_BOOT_AT = time.monotonic()


def mark_job_boot():
    """網頁程序分出來後重設開機代號和時間。"""
    global _JOB_BOOT_ID, _JOB_BOOT_AT
    _JOB_BOOT_ID, _JOB_BOOT_AT = uuid.uuid4().hex, time.monotonic()

# 部署時新舊程序會短暫重疊：新的一上線 Render 就通知舊的結束，最多再給 30 秒收尾。
JOB_OWNER_OVERLAP_SECONDS = 40


def _job_owner_gone(boot_id):
    """執行這個工作的是上一個已經結束的程序：不用等逾時，可以馬上重跑。"""
    return bool(boot_id and boot_id != _JOB_BOOT_ID
                and time.monotonic() - _JOB_BOOT_AT >= JOB_OWNER_OVERLAP_SECONDS)


def _job_batch_id(name):
    """以台灣交易日識別批次；同日重試可續跑，隔日會從第一階段重新開始。"""
    return f"{name}:{taiwan_today().isoformat()}"


def _job_mark_start(name):
    """
    標記工作開始。若同名工作仍在執行且未逾時，不重複啟動；若是同一交易日
    的失敗或逾時重試，保留 progress_stage／progress_index 讓工作可以續跑。
    """
    batch_id = _job_batch_id(name)
    # 盤中雷達可能因 Render OOM 被殺，資料庫中的 running 狀態不會跟著程序重啟清除。
    # Cron 每 10 分鐘呼叫一次；雷達最慢可能接近一輪週期，20 分鐘門檻
    # 可避免前一輪尚未結束時又啟動第二個全市場工作。程序被 OOM 終止後，
    # 最遲 20 分鐘仍可自動恢復。
    stale_minutes = JOB_RECOVERY_MINUTES.get(name, JOB_STALE_MINUTES)
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO job_runs
                (name, running, started_at, run_id, progress_stage,
                 progress_index, progress_total, boot_id)
            VALUES (%s, TRUE, NOW(), %s, 'industry', 0, NULL, %s)
            ON CONFLICT (name) DO UPDATE SET
                running = TRUE, started_at = NOW(), result = NULL,
                finished_at = NULL, seconds = NULL,
                boot_id = EXCLUDED.boot_id,
                run_id = EXCLUDED.run_id,
                progress_stage = CASE
                    WHEN job_runs.run_id = EXCLUDED.run_id
                    THEN COALESCE(job_runs.progress_stage, 'industry')
                    ELSE 'industry' END,
                progress_index = CASE
                    WHEN job_runs.run_id = EXCLUDED.run_id
                    THEN COALESCE(job_runs.progress_index, 0)
                    ELSE 0 END,
                progress_total = CASE
                    WHEN job_runs.run_id = EXCLUDED.run_id
                    THEN job_runs.progress_total
                    ELSE NULL END
            WHERE job_runs.running = FALSE
               OR job_runs.started_at IS NULL
               OR job_runs.started_at < NOW() - INTERVAL '%s minutes'
               OR (%s AND job_runs.boot_id <> EXCLUDED.boot_id)
            RETURNING name
            """,
            (name, batch_id, _JOB_BOOT_ID, stale_minutes,
             name == "每日快照" and time.monotonic() - _JOB_BOOT_AT >= JOB_OWNER_OVERLAP_SECONDS),
        )
        got = cur.fetchone() is not None
        conn.commit()
        cur.close()
        return got
    except Exception as e:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                # A dropped SSL connection is already unusable. Do not let cleanup
                # prevent the in-process worker from attempting the scheduled job.
                pass
        if name == "盤中雷達快照":
            # 雷達會消耗大量 CPU／記憶體；DB 不可用時無法確認是否已有
            # 其他執行個體在跑，寧可略過本輪，也不能冒險重複啟動。
            print(f"⚠️ 盤中雷達無法取得共享工作鎖，本輪略過: {e}", flush=True)
            return False
        print(f"⚠️ 標記工作開始失敗（照樣執行）: {e}")
        return True      # 其他工作保留既有容錯行為
    finally:
        if conn is not None:
            release_db_connection(conn)


def _job_mark_done(name, result, seconds):
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE job_runs SET running = FALSE, finished_at = NOW(),
                   seconds = %s, result = %s,
                   progress_stage = CASE WHEN name = '每日快照'
                                         THEN COALESCE(progress_stage, 'industry')
                                         ELSE 'done' END
            WHERE name = %s
            """,
            (round(seconds, 1), str(result)[:2000], name),
        )
        conn.commit()
        cur.close()
    except Exception as e:
        conn.rollback()
        print(f"⚠️ 標記工作完成失敗: {e}")
    finally:
        release_db_connection(conn)


def log_trigger_source(name):
    """
    記錄是誰觸發了這個端點。

    推播會直接送訊息給使用者，所以「為什麼在我沒排程的時間發出去」
    必須查得出來。只看得到端點被呼叫、卻不知道來源，就只能猜。
    User-Agent 通常就足以分辨：cron-job.org 會帶自己的識別，
    瀏覽器手動打開會帶 Mozilla/…，其他排程服務也各有特徵。
    """
    try:
        ip = (request.headers.get("X-Forwarded-For", "")
              .split(",")[0].strip() or request.remote_addr or "?")
        ua = request.headers.get("User-Agent", "(無)")[:120]
        print(f"🔔 觸發 {name}｜來源 {ip}｜UA {ua}｜"
              f"時間 {taiwan_now().strftime('%Y-%m-%d %H:%M:%S')}（伺服器時區）")
    except Exception as e:
        print(f"⚠️ 記錄觸發來源失敗: {e}")


def _trim_freed_heap():
    """Return already-freed glibc heap pages to the OS (live data is untouched)."""
    try:
        import ctypes
        import gc
        gc.collect()
        ctypes.CDLL(None).malloc_trim(0)
    except Exception:
        pass


def run_in_background(name, fn):
    """把耗時工作丟到序列背景佇列並立刻回應，避免工作互搶記憶體。"""
    if has_request_context():
        log_trigger_source(name)
    name = str(name or "背景工作")
    with _BACKGROUND_JOB_SUBMISSION_LOCK:
        if name in _BACKGROUND_JOB_QUEUED:
            return f"{name} 已在執行或排隊中，本次略過。"
        _BACKGROUND_JOB_QUEUED.add(name)
    if not _job_mark_start(name):
        with _BACKGROUND_JOB_SUBMISSION_LOCK:
            _BACKGROUND_JOB_QUEUED.discard(name)
        return f"{name} 仍在執行中，本次略過。"

    def _wrap():
        t0 = time.time()
        context = _DAILY_SNAPSHOT_DOWNLOAD_CONTEXT
        previous_serial = getattr(context, "serial", False)
        if name in ("每日快照", "預熱快取"):
            context.serial = True
        try:
            print(f"🧠 背景工作開始 {name}（佇列等待 {max(0, time.time() - queued_at):.1f}s）",
                  flush=True)
            result = fn()
            _job_mark_done(name, result, time.time() - t0)
            print(f"✅ 背景工作 {name} 完成（{time.time() - t0:.1f}s）：{result}", flush=True)
        except Exception as e:
            _job_mark_done(name, f"失敗：{e}", time.time() - t0)
            print(f"❌ 背景工作 {name} 失敗: {e}", flush=True)
        finally:
            if context is not None:
                context.serial = previous_serial
            with _BACKGROUND_JOB_SUBMISSION_LOCK:
                _BACKGROUND_JOB_QUEUED.discard(name)
            # Hand freed download/JSON buffers back to the OS so the next job starts lean.
            _trim_freed_heap()

    queued_at = time.time()
    try:
        _BACKGROUND_JOB_EXECUTOR.submit(_wrap)
    except Exception as e:
        with _BACKGROUND_JOB_SUBMISSION_LOCK:
            _BACKGROUND_JOB_QUEUED.discard(name)
        _job_mark_done(name, f"未能排入背景佇列：{type(e).__name__}", 0)
        print(f"❌ 背景工作 {name} 無法排入佇列: {type(e).__name__}", flush=True)
        return f"{name} 無法啟動，請查看服務記錄。"
    return f"{name} 已排入背景工作佇列。稍候用 /job-status?token=... 看結果。"

# ── 系統健康／資料清理輔助 ──
RENDER_MEMORY_LIMIT_MB = float(os.environ.get("RENDER_MEMORY_LIMIT_MB", "512") or 512)


def _current_process_rss_bytes():
    try:
        with open("/proc/self/status", "r", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) * 1024
    except Exception:
        pass
    try:
        return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * 1024
    except Exception:
        return 0
