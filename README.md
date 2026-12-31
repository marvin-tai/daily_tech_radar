# Daily Tech Radar｜每日個資・資安・AI 台灣與全球媒體社群雷達

`daily_tech_radar` 是一套以 **Python + GitHub Actions + 零外部 CDN 靜態儀表板** 打造的自動化每日情報雷達，持續追蹤台灣在地媒體／論壇與國際權威媒體／技術社群在 **個資（Privacy）**、**資安（Security）**、**AI（人工智慧）** 三大領域的最新動態。

## 核心架構與管線順序

1. **防呆抓取與縮圖 URL 擷取（`sources.py` & `collector.py`）**：
   - 統一帶瀏覽器 `User-Agent`、`timeout=20`、`allow_redirects=True`，中文與特殊查詢參數統一以 `urllib.parse.quote_plus` 進行 URL Encoding。
   - 依序從 RSS 的 `media_thumbnail` → `media_content` → `enclosures (image/*)` → `summary/description` HTML 首個 `<img>` 擷取合法 `http(s)` 縮圖網址寫入 `image_url`（**絕不下載圖片至本機或 Repo，也不抓全文**），摘要移除 HTML 並截斷於 **200 字內**。
   - 偵測 Cloudflare／假 HTTP 200 驗證頁並區分 `ok`、`ok_empty`（正常無新文）與 `fail`。
2. **雙語關鍵字初篩與時間窗口（`processor.py`）**：
   - 翻譯前即以完整中英文規則進行多標籤分類（英文短關鍵字 `AI`、`LLM`、`XSS`、`CVE`、`DDoS` 等採用 ASCII `\b` 單字邊界，絕不誤中 `mail` / `said` / `main`），僅保留過去 24～48 小時（UTC+8）內發布的文章。
3. **跨來源去重（`processor.py`）**：
   - 移除 `utm_*`、`fbclid`、`gclid` 等追蹤參數後依原文 URL 與相似原文標題歸戶合併，累計 `mention_count`。
4. **雙軌 AI 處理 — 可切換卡片翻譯 + 單次每日重點摘要（`translator.py` & `summarizer.py`）**：
   - **`ENABLE_CARD_TRANSLATION=false`（預設，省額度模式）**：跳過逐篇批次翻譯，外文卡片直接保留原文；每日僅呼叫 **1 次** Gemini API 彙整三大分類 Top 10 為台灣正體中文「今日重點摘要（`daily_highlights`）」。
   - **`ENABLE_CARD_TRANSLATION=true`（完整翻譯模式）**：繁中來源跳過翻譯，非中文文章每批 15～20 篇呼叫 Gemini REST API 翻譯為台灣正體中文並寫入 **7 天本地快取（`data/translation_cache.json`）**，同時產出三大分類每日重點摘要。
   - 未設定 `GEMINI_API_KEY` 或任何 API 異常時皆優雅降級（卡片保留原文、摘要降級為各分類熱度 Top 3 標題），絕不中斷排程。
5. **正規化熱度與靜態產出（`processor.py` & `build_dashboard.py`）**：
   - 原生熱度（Hacker News `points + num_comments * 2`、PTT `爆=100` / `X=0`）與跨站報導數＋新鮮度正規化至 `0～100` 區間。
   - 輸出 `data/YYYY-MM-DD.json`、`data/latest.json`、`reports/latest_report.md` 與零外部 CDN 的 `docs/index.html`（含 `safeStorageGet/Set`、`loading="lazy"`、`referrerpolicy="no-referrer"` 與 `onerror` 破圖隱藏）。
- **零 `tzdata` 依賴**：所有時間統一使用 Python 內建 `datetime.timezone(datetime.timedelta(hours=8))`（UTC+8）。

## 資料來源清單與備援說明

- **台灣在地來源**：資安人（官方 RSS/網頁 + Google News 備援）、TWCERT/CC（資安新聞 + TVN 漏洞公告 RSS）、PTT（`Tech_Job`、`Soft_Job`、`AI_Art`，含 `over18=1` 與跨年日期推算）、Mobile01（Google News RSS）、Dcard（Google News RSS 為主，直連 API 保留於 `sources.py` 並設為 `enabled=False`）、iThome、中央社 CNA 科技、自由時報即時新聞、科技新報 TechNews（RSS + Google News 備援）、數位時代 BusinessNext（Google News RSS）。
- **國際資安權威 RSS（預設全啟用）**：BleepingComputer（含 Google News 備援）、The Hacker News、CISA News、Krebs on Security、The Record、Hackread、Dark Reading、SecurityWeek、Unit 42 (Palo Alto Networks)、Microsoft Security Blog、Google Project Zero、SANS ISC、CSO Online。
- **國際 AI 與科技媒體 RSS（預設啟用）**：OpenAI News、Google DeepMind、Google AI Blog、Hugging Face Blog、The Verge AI、MIT Technology Review AI、TechCrunch AI、Ars Technica AI、MarkTechPost。
- **國際保留來源（預設 `enabled=False`）**：arXiv cs.AI（每日論文量大，避免稀釋新聞列表，可於 `sources.py` 按需開啟）。
- **全球技術社群**：Hacker News Algolia API（HTTPS `search_by_date`，帶 `tags=story`、`hitsPerPage=50`、`numericFilters=created_at_i>...`）。
- **歷史聲量紀錄與零 CDN SVG 趨勢圖**：每日以冪等模式更新 `data/trend_history.csv`（僅覆寫當日 UTC+8 列，不清除歷史紀錄），並於 `docs/index.html` 以原生 JS + 內嵌 SVG 繪製「三大議題聲量趨勢圖」（支援近 7 天／近 30 天／全部、圖例點擊切換與 hover tooltip）。

### 為什麼 Dcard 與 Mobile01 採用 Google News RSS 備援？

- **Dcard**：Cloudflare 對雲端機房與 GitHub Actions runner IP 阻擋嚴格，直連 API 極易回傳 `HTTP 403` 或假 HTTP 200 驗證頁（`Just a moment` / `Sorry, you have been blocked`），故預設將 `dcard_direct` 設為 `enabled=False`，主管道改走 Google News RSS（`site:dcard.tw (資安 OR 個資 OR AI)`）。
- **Mobile01**：對雲端爬蟲具 WAF 頻率與來源封鎖，改透過 Google News RSS（`site:mobile01.com (資安 OR 個資 OR AI)`）可穩定收錄焦點討論串。

## 設定 `GEMINI_API_KEY` 與切換 `ENABLE_CARD_TRANSLATION`

未設定金鑰時系統仍可正常執行（優雅降級保留原文，摘要自動切換為各分類熱度 Top 3 標題）。若要啟用 Gemini 每日重點摘要或卡片翻譯：

1. 前往 [Google AI Studio](https://aistudio.google.com/apikey) 建立 Gemini API Key。
2. 於 GitHub Repository 進入 **Settings → Secrets and variables → Actions**：
   - 在 **Secrets** 分頁點擊 **New repository secret**：
     - **Name**：`GEMINI_API_KEY`
     - **Secret**：貼上你的 Gemini API Key
   - 在 **Variables** 分頁可依需求設定（皆為選用）：
     - **`GEMINI_MODEL`**：預設 `gemini-2.5-flash`
     - **`ENABLE_CARD_TRANSLATION`**：預設 `false`（省額度模式，每日僅呼叫 **1 次** Gemini 產生三大分類重點摘要）；若希望同時將所有外文卡片批次翻譯為正體中文並寫入 7 天快取，將此變數設為 `true` 即可。
3. 前往 **Settings → Pages**，設定從 `main` 分支的 `/docs` 目錄發布靜態儀表板。

## 本機開發與測試

```bash
# 安裝依賴
/home/antigravity/.venv/bin/pip install -r requirements.txt

# 執行完整單元與整合測試
/home/antigravity/.venv/bin/pytest -v

# 執行完整雷達管線（預設 ENABLE_CARD_TRANSLATION=false）
/home/antigravity/.venv/bin/python run_radar.py

# 本機啟用逐篇卡片翻譯測試
ENABLE_CARD_TRANSLATION=true GEMINI_API_KEY=your_key /home/antigravity/.venv/bin/python run_radar.py
```
