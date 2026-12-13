# 影子基金雲端 Staging

這個分支提供 Render 專用入口 staging_shadow:app。它連到獨立測試資料庫，進入網站使用 HTTP Basic 的 staging 帳號。健康檢查可以在登入前確認資料庫是否可用，登入後可讀 /staging/acceptance 查看五個交易日結果。

原始功能與正式環境的 PR 仍是 #267。

- DATABASE_URL 使用獨立 Render Postgres 的 Internal Database URL。入口同時檢查 DB 主機及資料庫名稱。
- SHADOW_STAGING_ACCESS 是此服務專用的存取密碼，設在 Render 環境變數。
- SHADOW_STAGING_SOURCE_URL 是可唯讀 shadow_staging.snapshot_feed 和 shadow_staging.factor_feed 的來源連線。來源視圖定義在 scripts/shadow_staging_source_views.sql。內容僅包含市場報價、公開 ETF 持股與全市場五因子盤後快照。
- Staging 第一次啟動時匯入市場資料。GET /staging/readiness 顯示是否已匯入持股及五因子快照。
- 排程服務只需在各時段前喚醒 GET /health。Staging 依交易日曆在台灣時間 18:50、19:00、19:15、19:30 更新快照並排入帳本批次。POST /staging/sync 和 POST /staging/run 保留給已登入的驗收人員使用。
- 免費 DB 有 30 天期限。匯出需保留的驗收資料。免費 Web Service 在工作時間才喚醒，節省工作區的共用時數。
