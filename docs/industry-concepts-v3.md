# V3 題材名單整合

`data/industry_concepts_v3.csv` 是從使用者提供的 `V3.0_internet_reverse_search_checkpoint_20261202_round8.zip` 中的 `audit.sqlite` 匯出的執行用名單。來源壓縮檔 SHA-256 為 `67b003822c039736e5fd5c406aa6128bc2ecbd125c49dc123a1349b4883d5cdb`。依資料包 README 的規則，以 SQLite 為準。資料包中的 CSV 少了 15 筆關聯，其中 6 筆有排名資格。

資料包仍有 1 項待查任務。聯發科（2454）截圖底部有兩個標籤被導覽列遮住，資料庫未指定其題材 ID。本次匯入只使用資料庫已記錄的題材關聯。

從 `memberships` 依 `theme_id` 連接 `themes`、依 `stock_id` 連接 `stocks`，從 `evidence` 補充來源連結與判定理由。匯出後仍以「題材 ID＋股票代號」為唯一關聯。排名資格須同時符合 `memberships.rank_eligible = 1`、`memberships.grade_final IN ('A','B')` 及 `themes.include_in_strength_final = 1`。行情不足時依各頁既有規則排除。

## 顯示與統計規則

- 152 個有成分關聯的題材、492 檔股票，共 1,024 筆關聯。相比 Round 3 增加 8 個題材、30 筆股票與題材關聯。
- 246 筆明確排除的關聯保留於來源名單。其餘 778 筆可在產業地圖與持股題材標籤查詢，其中 402 筆符合排名資格。
- `verified_in_scope` 且有 HTTPS 來源的項目依來源查核標為已驗證。有排名資格但來源只有 HTTP 的項目，以及 `promote_candidate` 項目，標為初步分類。其他非排除項目標為待驗證。
- 與既有題材同名時沿用原題材 ID，以本版清單更新成分。其他題材由來源題材 ID 產生穩定內部 ID。僅出現在題材名冊的股票不編入官方產業分類。

「已驗證」沿用來源資料包的查核判定。程式記錄的日期為資料匯入日 2026-12-02。
