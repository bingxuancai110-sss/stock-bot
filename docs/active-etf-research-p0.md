# 主動式 ETF 研究中心 V1.1

開發基準為 `febd581`，也是查核時 Render 正式服務執行的版本。正式服務使用單一 Free Python Web Service、Gunicorn 一個 worker 與四條 threads。GitHub `main` 會觸發正式自動部署，PR 預覽關閉。程式接上 PostgreSQL 的 `DATABASE_URL`，Render 工作區沒有該平台託管的 PostgreSQL 實例。外部資料庫供應商、免費容量和備份權限尚待確認。12/10 台灣時間 18:01–19:01 正式服務每 5 分鐘抽樣峰值約 440.5 MiB，距 512 MiB 上限約 71.5 MiB。這是原版服務的讀值，新版負載仍須另測。

## 保存與啟用

- 保留原有五期快速顯示快照。另以基金、來源資料日及正規化內容 SHA-256 存檔，部位逐筆寫入，寫入交易和快照共用同一次 commit。
- 同內容重複下載不新增部位。官方重新發佈舊內容時更新最後在來源看到的時間，保留修訂版本。歷史寫入可接受早於快速快照窗口的日期。
- 匯入舊資料時保留來源 URL、來源日及數量單位。未知的公布時間、取得時間、市場或幣別留空，缺少數量單位的歷史標為 `unknown`。目前來源完整性一律為 `unconfirmed`，留待逐來源查核。持股不足會原樣保留舊筆。
- 排程可記錄每檔在一個目標日之嘗試次數、結果、實際觀測日及檢查時間。沿用現有具保護的 `/cron/active-etf-holdings?status=1` 查詢。來源未回有效部位時保留「未確認」，網路失敗及可辨識的資料錯誤另記。
- 啟用前先對隔離或獲授權的 PostgreSQL 備份原快照，將專用變數 `ACTIVE_ETF_MIGRATION_DB_URL` 指向該資料庫，執行 `python scripts/backfill_active_etf_history.py` 預覽。審核統計及隔離名單後，才用同指令加 `--apply` 建表和匯入。重跑會去重。確認讀回後將該環境的 `ACTIVE_ETF_HISTORY_ENABLED` 設為 `1`，背景同步會逐筆追加。關閉此旗標即可回到原有讀寫路徑，歷史表可留存供調查或匯出。
- 暫未對正式庫執行遷移。來源尚未全部完成完整性與使用條款審核。正式庫容量、備份還原和保留規則應在啟用前核實。

## 導航原型

沿用原有八個主入口與共用路由。主動式 ETF 模式目前只顯示「返回」及「ETF雷達」。收合和展開使用獨立的膠囊表面與按鈕位移，網路等待使用既有路由流程。鍵盤焦點、無動畫模式、深連結和返回都納入測試。待研究頁自備真實資料且通過驗收後，再增加相應入口。

## 資料與重現測試

12/10 的官方名單與收盤來源合計 51 檔，涉及 19 家投信。每家抽一檔，有 15 家首輪成功，其中含海外股票及債券。第一金和永豐補測成功，累計 17 家。國泰無已接入的讀取器，兆豐補測仍回 HTTP 503。這是當次連線抽樣，個別錯誤仍需重查，來源未返回有效資料時保留上一期。統一投信 00981A 的 12/10 揭露有 50 筆，實際供隔離 PostgreSQL 及瀏覽器測試。官方檔案由測試當次取得，未將持股資料另行散布至 GitHub。

整合測試請將同日官方樣本存成 UTF-8 JSON，結構為 `{"fund":"00981A","disclosure":...}`，`disclosure` 使用現有 `union_holdings()` 原始結果。設定樣本路徑 `STOCKBOT_ETF_SOURCE_SAMPLE`、隔離資料庫連線 `STOCKBOT_ETF_TEST_DSN`，執行 `python -m unittest discover -s tests -p test_active_etf_history.py`。測試涵蓋遷移預覽、重跑、修訂、五期窗口以外保存、錯誤回滾及重連驗證。

瀏覽器測試設定 `STOCKBOT_UI_ARTIFACTS` 為本機輸出目錄，以 repo 為 Python 匯入根，執行 `python tests/browser/prepare_etf_nav_fixture.py`。再執行 `node tests/browser/run_active_etf_nav.cjs webkit` 與 `node tests/browser/run_active_etf_nav.cjs chromium`。可選擇設定 `STOCKBOT_ETF_CAPTURE` 輸出 390 px 截圖。此環境提供桌面 WebKit 與裝置設定，iPhone Safari 真機、LINE webview 與正式環境負載尚未驗收。
