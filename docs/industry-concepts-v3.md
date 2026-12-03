# V3 題材名單整合

2026-12-03 整合版取代 2026-12-02 正式名單。CSV（SHA-256 `019dbbd61bd3c21ffc8a6d986e73196e051db102d63f6b5ebb7e9cd0a1775f44`）包含 103 個題材、358 檔股票、535 筆關聯，其中 412 筆可納入排行。`data/industry_concept_consolidation.json` 保留合併名稱、舊 ID 及合併理由，讓舊名稱可搜尋、舊連結可開啟整合後的題材。概念強弱排行與通知台採用這份 V3 名單。

自 2026-12-02 起，正式執行名單採用使用者提供的 `industry_concepts_v3_verified_only_20261202.csv`，原檔 SHA-256 為 `a1cc43a2ddb290c13db797afe9a14dfc68ea50cf0ec47caa05482924e02c27ef`。檔案涵蓋 358 檔股票和 633 筆關聯，當中 478 筆有排行資格。同名的 5 組來源 ID 在頁面合成單一題材，因此 148 個來源 ID 顯示為 143 個題材。純 HTTP 的來源仍依原有規則保留為初步分類。

## 之前的資料來源（Round 8）

`data/industry_concepts_v3.csv` 是從使用者提供的 `V3.0_internet_reverse_search_checkpoint_20261202_round8.zip` 中的 `audit.sqlite` 匯出的執行用名單。來源壓縮檔 SHA-256 為 `67b003822c039736e5fd5c406aa6128bc2ecbd125c49dc123a1349b4883d5cdb`。依資料包 README 的規則，以 SQLite 為準。資料包中的 CSV 少了 15 筆關聯，其中 6 筆有排名資格。

資料包仍有 1 項待查任務。聯發科（2454）截圖底部有兩個標籤被導覽列遮住，資料庫未指定其題材 ID。本次匯入只使用資料庫已記錄的題材關聯。

從 `memberships` 依 `theme_id` 連接 `themes`、依 `stock_id` 連接 `stocks`，從 `evidence` 補充來源連結與判定理由。匯出後仍以「題材 ID＋股票代號」為唯一關聯。排名資格須同時符合 `memberships.rank_eligible = 1`、`memberships.grade_final IN ('A','B')` 及 `themes.include_in_strength_final = 1`。行情不足時依各頁既有規則排除。

## 顯示與統計規則

- 152 個有成分關聯的題材、492 檔股票，共 1,024 筆關聯。相比 Round 3 增加 8 個題材、30 筆股票與題材關聯。
- 246 筆明確排除的關聯保留於來源名單。其餘 778 筆可在產業地圖與持股題材標籤查詢，其中 402 筆符合排名資格。
- `verified_in_scope` 且有 HTTPS 來源的項目依來源查核標為已驗證。有排名資格但來源只有 HTTP 的項目，以及 `promote_candidate` 項目，標為初步分類。其他非排除項目標為待驗證。
- 與既有題材同名時沿用原題材 ID，以本版清單更新成分。其他題材由來源題材 ID 產生穩定內部 ID。僅出現在題材名冊的股票不編入官方產業分類。

「已驗證」沿用來源資料包的查核判定。程式記錄的日期為資料匯入日 2026-12-02。
