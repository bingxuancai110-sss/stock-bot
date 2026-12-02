# V3 題材名單整合

`data/industry_concepts_v3.csv` 是從使用者提供的 `V3.0_full_search_checkpoint_20261202_round3.zip` 中的 `audit.sqlite` 匯出的執行用名單。來源壓縮檔 SHA-256 為 `8e7ac143fdcca3567a312694d856a8453289ad7ab403e8097ff13f7e33980580`。依資料包 README 的規則，以 SQLite 為準。資料包中的 CSV 少了 15 筆關聯，其中 6 筆有排名資格。

從 `memberships` 依 `theme_id` 連接 `themes`、依 `stock_id` 連接 `stocks`，從 `evidence` 補充來源連結與判定理由。匯出後仍以「題材 ID＋股票代號」為唯一關聯。排名資格須同時符合 `memberships.rank_eligible = 1`、`memberships.grade_final IN ('A','B')` 及 `themes.include_in_strength_final = 1`。行情不足時依各頁既有規則排除。

## 顯示與統計規則

- 144 個有成分關聯的題材、490 檔股票，共 994 筆關聯。相比前版增加 6 個題材、40 筆股票與題材關聯。
- 247 筆明確排除的關聯保留於來源名單。其餘 747 筆可在產業地圖與持股題材標籤查詢，其中 384 筆符合排名資格。
- `verified_in_scope` 且有 HTTPS 來源的項目依來源查核標為已驗證。有排名資格但來源只有 HTTP 的項目，以及 `promote_candidate` 項目，標為初步分類。其他非排除項目標為待驗證。
- 與既有題材同名時沿用原題材 ID，以本版清單更新成分。其他題材由來源題材 ID 產生穩定內部 ID。僅出現在題材名冊的股票不編入官方產業分類。

「已驗證」沿用來源資料包的查核判定。程式記錄的日期為資料匯入日 2026-12-02。
