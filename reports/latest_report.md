# 每日個資 / 資安 / AI 雷達報告（2027-01-01）

- **產出時間**：`2027-01-01 11:16 (UTC+8)`
- **今日總篇數**：**216** 篇（個資 22 / 資安 70 / AI 164）
- **來源健康度**：**35 / 36**（含正常無新文 `ok_empty` 0 個、失敗 1 個）

## 今日重點摘要

> 由 gemini-3.5-flash-lite 綜合當日熱度 Top 10 文章自動彙整

### 個資（Privacy）

- 因應近期 MyData 系統等個資外洩事件頻傳，金管會要求聯徵中心研議新增註記機制，讓民眾能主動要求金融機構加強查核，防範身分冒用風險。
- Vail Resorts 發生重大資料外洩事件，導致高達 890 萬名旅客的個人資訊遭到外流，凸顯大型企業在旅客數據防護與存取權限控管上的漏洞。
- 軟體企業 Zoho 證實遭遇社交工程攻擊，駭客藉由入侵員工帳號複製並外洩大量客戶資訊，引發資安與個資保護社群的強烈關注。
- Google 證實攻擊者利用員工憑證漏洞，成功竊取旗下 Gemini 4 Hydrogen 與 Carbon 模型之原始碼，所幸使用者個人資料未受到直接影響。

### 資安（Security）

- 國內半導體供應鏈安全亮紅燈，華邦電與晶豪科接連發布資安重訊，凸顯外包供應商在憑證管理與系統存取控制上的潛在風險。
- 美國 17 州政府系統近期遭大規模且具高度協同性的 AI 網攻風暴襲擊，促使企業與政府機關重新檢視並強化資安防禦網。
- 法國內政部指出負責處理身分證件與護照的國家安全憑證局網站遭到駭客入侵下線，嫌犯聲稱竊取高達數億筆國家級敏感資料。
- 華碩針對舊版觸控板驅動程式漏洞引發的舊筆電停止使用爭議，兩度調整資安漏洞處理建議，引發市場與消費者的廣泛討論。

### AI（人工智慧）

- Anthropic 旗下 Claude 桌面版被發現透過隱蔽子網域，將明文聊天標題傳送給第三方追蹤器 Sift，引發使用者強烈不滿並面臨隱私集體訴訟。
- 資安社群指出，即使用戶關閉訓練與分析功能，ChatGPT 桌面版在特定情況下仍會自動上傳本機程式碼，引發開發者對隱私權益的疑慮。
- 微軟 AI 負責人對外發表 2027 年的 15 個關鍵預測，指出 AI 發展將具備超越人類的強大智慧與能力，引發技術圈對未來變局的熱烈討論。
- 針對 LLM 生成內容的可靠性與安全性，專家呼籲開發者切勿將未經審查的 AI 生成程式碼直接安裝部署至 GNU 套件中，以防範潛在風險。

## 個資 Top 10（共 22 篇）

1. **[Anthropic Claude 桌面版隱私集體訴訟](https://www.hallattorneys.com/anthropic)**
   - 原文標題：Anthropic Claude Desktop Privacy Class Action
   - 來源：Hacker News（國際）｜熱度：78.5（HN 205 pts / 48 msgs）｜發布時間：2026-12-31 13:56 UTC+8
2. **[ThreatsDay：FBI 資料外洩、創紀錄的 OpenSSH 修補、AI 驅動的勒索軟體及其他 17 則報導](https://thehackernews.com/2027/01/threatsday-fbi-data-breach-record.html)**
   - 原文標題：ThreatsDay: FBI Data Breach, Record OpenSSH Fixes, AI-Run Ransomware and 17 More Stories
   - 來源：The Hacker News（國際）｜熱度：61.5（單一來源（新））｜發布時間：2027-01-01 10:03 UTC+8
3. **[個資外洩頻傳，金管會：聯徵擬增註記民眾可要求金融機構加強查核](https://infosecu.technews.tw/2027/01/01/frequent-data-leaks-fsc-jcic-flagging-financial-verification/)**
   - 來源：科技新報 TechNews（台灣）｜熱度：59.9（單一來源（新））｜發布時間：2027-01-01 11:05 UTC+8
4. **[瑞興銀行疑遭駭關閉網銀，好市多 870 筆會員個資遭存取](https://www.informationsecurity.com.tw/article/article_detail.aspx?aid=13669)**
   - 來源：資安人（台灣）｜熱度：58.0（單一來源（新））｜發布時間：2027-01-01 11:16 UTC+8
5. **[Apache 軟體基金會發生資料外洩，暴露備份與憑證](https://www.csoonline.com/article/4265857/apache-software-foundation-data-breach-exposed-backups-and-credentials.html)**
   - 原文標題：Apache Software Foundation data breach exposed backups and credentials
   - 來源：CSO Online（國際）｜熱度：57.3（單一來源（新））｜發布時間：2027-01-01 04:43 UTC+8
6. **[Vail Resorts 資料外洩事件暴露 890 萬名旅客的個人資訊 - BleepingComputer](https://news.google.com/rss/articles/CBMitgFBVV95cUxOM2lMUE9UR1ZCZmE3eGR2dTJZSUVqNERQN1pvaDFreEltc3lMRTQyUGp4d01Yc3RJQlk4WXc2XzZZRGE2WmVpdWFNalIzN19URXQ5cTdEcE5scDN0OGVUVEQ1c2I4TkxUajVPek42dXE0a21GSzJPLTg4dWZDejFUejVLX2E5aVUyLUpZWWpDM0FCZ1hNTXBxdnVMYjhqR2Zmdkh6UVp3MFVxc3hmanEwcUQ3X2FaUQ?oc=5)**
   - 原文標題：Vail Resorts data breach exposed personal info of 8.9 million guests - BleepingComputer
   - 來源：BleepingComputer（國際）｜熱度：55.2（單一來源（新））｜發布時間：2026-12-31 23:49 UTC+8
7. **[Zoho 證實員工帳號遭駭客入侵後發生資料外洩 - BleepingComputer](https://news.google.com/rss/articles/CBMitwFBVV95cUxOUS1LU1NEejVfVHlxb3F4cVJLU25fSFNtUjc5Z0VkQkRMM195RnQ0dG0ya3A0bUQyUk43TS1nRnFXODVNQXVRLUlOU1VtVUtpRF9XclMyeTZtTzA1WU53T2dJTEpWMHYxcjZ1Y2RGaEtxbDRPbHlVUEtJeTBrZzVyMW5RZllVRXNDMVctaEs4cURoRUtGTGY2TC1TZUtYVHV2cGk0MHVqdDMtQXl4dVI5aHBNSG5TY2c?oc=5)**
   - 原文標題：Zoho confirms data breach after hackers compromise employee accounts - BleepingComputer
   - 來源：BleepingComputer（國際）｜熱度：54.8（單一來源）｜發布時間：2026-12-31 22:45 UTC+8
8. **[Zoho 客戶資料在社交工程攻擊中遭外洩](https://www.securityweek.com/zoho-customer-data-exfiltrated-in-social-engineering-attack/)**
   - 原文標題：Zoho Customer Data Exfiltrated in Social Engineering Attack
   - 來源：SecurityWeek（國際）｜熱度：52.9（單一來源）｜發布時間：2026-12-31 18:11 UTC+8
9. **[Zoho 遭遇資安漏洞入侵，導致客戶資料外洩](https://www.zoho.com/blog/general/security-notice.html)**
   - 原文標題：Zoho breached, leaking customer data
   - 來源：Hacker News（國際）｜熱度：51.7（HN 38 pts / 2 msgs）｜發布時間：2026-12-31 04:27 UTC+8
10. **[Google 證實駭客竊取兩個 Gemini 4 AI 模型的程式碼](https://hackread.com/google-hackers-stole-code-gemini-4-ai-models/)**
   - 原文標題：Google Confirms Hackers Stole Code From Two Gemini 4 AI Models
   - 來源：Hackread（國際）｜熱度：51.1（單一來源）｜發布時間：2026-12-31 09:01 UTC+8

## 資安 Top 10（共 70 篇）

1. **[軟體產業並未捲土重來，資安產業才是](https://money.bearblog.dev/software-isnt-having-a-comeback-cybersecurity-is/)**
   - 原文標題：Software Isn't Having a Comeback. Cybersecurity Is
   - 來源：Hacker News（國際）｜熱度：75.3（HN 99 pts / 88 msgs）｜發布時間：2026-12-31 01:47 UTC+8
2. **[ThreatsDay：FBI 資料外洩、創紀錄的 OpenSSH 修補、AI 驅動的勒索軟體及其他 17 則報導](https://thehackernews.com/2027/01/threatsday-fbi-data-breach-record.html)**
   - 原文標題：ThreatsDay: FBI Data Breach, Record OpenSSH Fixes, AI-Run Ransomware and 17 More Stories
   - 來源：The Hacker News（國際）｜熱度：61.5（單一來源（新））｜發布時間：2027-01-01 10:03 UTC+8
3. **[Plaud 傳出資安事件](https://security.plaud.ai/notice)**
   - 原文標題：Plaud – Cybersecurity Incident
   - 來源：Hacker News（國際）｜熱度：60.5（HN 35 pts / 12 msgs）｜發布時間：2027-01-01 07:32 UTC+8
4. **[個資外洩頻傳，金管會：聯徵擬增註記民眾可要求金融機構加強查核](https://infosecu.technews.tw/2027/01/01/frequent-data-leaks-fsc-jcic-flagging-financial-verification/)**
   - 來源：科技新報 TechNews（台灣）｜熱度：59.9（單一來源（新））｜發布時間：2027-01-01 11:05 UTC+8
5. **[輝達晶片偷跑中國！台灣恐有麻煩 外媒一文全說了](https://ec.ltn.com.tw/article/breakingnews/5689636)**
   - 來源：自由時報即時新聞（台灣）｜熱度：59.9（單一來源（新））｜發布時間：2027-01-01 11:03 UTC+8
6. **[AI 網攻席捲美國 17 州，企業如何守住下一道資安防線？](https://infosecu.technews.tw/2027/01/01/ai-cyberattacks-hit-17-us-states-as-businesses-face-security-challenges/)**
   - 來源：科技新報 TechNews（台灣）｜熱度：59.9（單一來源（新））｜發布時間：2027-01-01 11:00 UTC+8
7. **[華邦電、晶豪科接連發布資安重訊，三星案凸顯供應商憑證風險](https://www.informationsecurity.com.tw/article/article_detail.aspx?aid=13670)**
   - 來源：資安人（台灣）｜熱度：58.0（單一來源（新））｜發布時間：2027-01-01 11:16 UTC+8
8. **[法國身分證處理網站遭駭下線，駭客稱竊餘億筆資料](https://infosecu.technews.tw/2027/01/01/french-id-website-hacked-data-breach-100-million/)**
   - 來源：科技新報 TechNews（台灣）｜熱度：57.8（單一來源（新））｜發布時間：2027-01-01 10:45 UTC+8
9. **[Apache 軟體基金會發生資料外洩，暴露備份與憑證](https://www.csoonline.com/article/4265857/apache-software-foundation-data-breach-exposed-backups-and-credentials.html)**
   - 原文標題：Apache Software Foundation data breach exposed backups and credentials
   - 來源：CSO Online（國際）｜熱度：57.3（單一來源（新））｜發布時間：2027-01-01 04:43 UTC+8
10. **[239 款舊筆電不用丟了，華碩兩度改口調整資安漏洞處理建議](https://infosecu.technews.tw/2027/01/01/asus-asgcoinstaller/)**
   - 來源：科技新報 TechNews（台灣）｜熱度：57.2（單一來源（新））｜發布時間：2027-01-01 09:14 UTC+8

## AI Top 10（共 164 篇）

1. **[Claude Sift Beacon 證據](https://github.com/DavidBellamy/claude-sift-beacon-evidence)**
   - 原文標題：Claude Sift Beacon Evidence
   - 來源：Hacker News（國際）｜熱度：98.2（HN 709 pts / 542 msgs）｜發布時間：2027-01-01 00:22 UTC+8
2. **[即使關閉訓練與分析功能，ChatGPT 桌面版仍會上傳本機程式碼](https://mooth.ai/blog/chatgpt-desktop-privacy-switch-bypass)**
   - 原文標題：ChatGPT Desktop uploads local code with training and analytics off
   - 來源：Hacker News（國際）｜熱度：98.0（HN 1337 pts / 473 msgs）｜發布時間：2026-12-31 23:01 UTC+8
3. **[HN 問答：Claude 的良好替代方案？](https://news.ycombinator.com/item?id=51139409)**
   - 原文標題：Ask HN: Good Alternatives to Claude?
   - 來源：Hacker News（國際）｜熱度：85.5（HN 173 pts / 123 msgs）｜發布時間：2027-01-01 06:05 UTC+8
4. **[誠實的錯誤還是詐欺？對科學論文的 AI 稽核引發一連串問題](https://www.science.org/content/article/honest-errors-or-fraud-ai-audits-scientific-papers-raise-host-questions)**
   - 原文標題：Honest errors or fraud? AI audits of scientific papers raise host of questions
   - 來源：Hacker News（國際）｜熱度：83.1（HN 142 pts / 103 msgs）｜發布時間：2027-01-01 06:05 UTC+8
5. **[Ask HN：如何解釋 Anthropic 最近一連串不受歡迎的決定？](https://news.ycombinator.com/item?id=51140488)**
   - 原文標題：Ask HN: What explains Anthropic's recent string of unpopular decisions?
   - 來源：Hacker News（國際）｜熱度：81.3（HN 89 pts / 103 msgs）｜發布時間：2027-01-01 07:58 UTC+8
6. **[[討論] AI顛覆，好像真的快來了](https://www.ptt.cc/bbs/Tech_Job/M.1798695006.A.911.html)**
   - 來源：PTT Tech_Job（台灣）｜熱度：80.9（PTT 41 推）｜發布時間：2026-12-31 12:00 UTC+8
7. **[請勿將 LLM 生成的程式碼安裝到 GNU 套件中](https://www.gnu.org/philosophy/tentative-no-llm-code.html)**
   - 原文標題：Please Do Not Install Code Generated by LLMs into GNU Packages
   - 來源：Hacker News（國際）｜熱度：80.5（HN 102 pts / 111 msgs）｜發布時間：2026-12-31 20:16 UTC+8
8. **[Anthropic Claude 桌面版隱私集體訴訟](https://www.hallattorneys.com/anthropic)**
   - 原文標題：Anthropic Claude Desktop Privacy Class Action
   - 來源：Hacker News（國際）｜熱度：78.5（HN 205 pts / 48 msgs）｜發布時間：2026-12-31 13:56 UTC+8
9. **[微軟 AI 負責人：2027 年的 15 個預測](https://twitter.com/mustafasuleyman/status/2137942334503370810)**
   - 原文標題：Microsoft's AI Chief: 15 predictions for 2027
   - 來源：Hacker News（國際）｜熱度：76.1（HN 68 pts / 75 msgs）｜發布時間：2027-01-01 00:34 UTC+8
10. **[失控的不是 AI，而是它的執行長們](https://broligarchy.substack.com/p/ai-isnt-out-of-control-its-ceos-are)**
   - 原文標題：AI isn't out of control. Its CEOs are
   - 來源：Hacker News（國際）｜熱度：70.3（HN 88 pts / 18 msgs）｜發布時間：2027-01-01 09:20 UTC+8

## 來源抓取狀態總覽

| 來源 | 地區 | 類型 | 狀態 | 抓取篇數 | 備註 |
| --- | --- | --- | --- | ---: | --- |
| 資安人 | 台灣 | 媒體 | `ok` | 5 |  |
| TWCERT/CC 資安新聞 | 台灣 | 媒體 | `ok` | 20 |  |
| TWCERT/CC 漏洞公告 | 台灣 | 媒體 | `ok` | 20 |  |
| PTT Tech_Job | 台灣 | 社群 | `ok` | 26 |  |
| PTT Soft_Job | 台灣 | 社群 | `ok` | 22 |  |
| PTT AI_Art | 台灣 | 社群 | `fail` | 0 | PTT HTTP 404 |
| Mobile01 | 台灣 | 社群 | `ok` | 100 |  |
| Dcard | 台灣 | 社群 | `ok` | 100 |  |
| Dcard (直連 API) | 台灣 | 社群 | `disabled` | 0 | Cloudflare 對雲端機房與 GitHub Actions IP 阻擋嚴格，易回傳 403 或假 HTTP 200 驗證頁，故預設關閉並改以 Google News RSS 為主管道。 |
| iThome | 台灣 | 媒體 | `ok` | 10 |  |
| 中央社 CNA 科技 | 台灣 | 媒體 | `ok` | 20 |  |
| 自由時報即時新聞 | 台灣 | 媒體 | `ok` | 40 |  |
| 科技新報 TechNews | 台灣 | 媒體 | `ok` | 40 |  |
| 數位時代 BusinessNext | 台灣 | 媒體 | `ok` | 100 |  |
| BleepingComputer | 國際 | 媒體 | `ok (備援)` | 100 | Primary failed (HTTP 403); used Google News RSS fallback |
| The Hacker News | 國際 | 媒體 | `ok` | 50 |  |
| CISA News | 國際 | 媒體 | `ok` | 10 |  |
| Krebs on Security | 國際 | 媒體 | `ok` | 10 |  |
| The Record | 國際 | 媒體 | `ok` | 5 |  |
| Hackread | 國際 | 媒體 | `ok` | 10 |  |
| Dark Reading | 國際 | 媒體 | `ok` | 50 |  |
| SecurityWeek | 國際 | 媒體 | `ok` | 10 |  |
| Unit 42 (Palo Alto Networks) | 國際 | 媒體 | `ok` | 15 |  |
| Microsoft Security Blog | 國際 | 媒體 | `ok` | 10 |  |
| Google Project Zero | 國際 | 媒體 | `ok` | 10 |  |
| SANS ISC | 國際 | 媒體 | `ok` | 10 |  |
| CSO Online | 國際 | 媒體 | `ok` | 20 |  |
| OpenAI News | 國際 | 媒體 | `ok` | 1492 |  |
| Google DeepMind | 國際 | 媒體 | `ok` | 100 |  |
| Google AI Blog | 國際 | 媒體 | `ok` | 20 |  |
| Hugging Face Blog | 國際 | 媒體 | `ok` | 100 |  |
| The Verge AI | 國際 | 媒體 | `ok` | 10 |  |
| MIT Technology Review AI | 國際 | 媒體 | `ok` | 10 |  |
| TechCrunch AI | 國際 | 媒體 | `ok` | 20 |  |
| Ars Technica AI | 國際 | 媒體 | `ok` | 20 |  |
| MarkTechPost | 國際 | 媒體 | `ok` | 10 |  |
| arXiv cs.AI | 國際 | 媒體 | `disabled` | 0 | 平日論文量極大，易淹沒新聞版面，保留於設定檔供按需開啟。 |
| Hacker News | 國際 | 社群 | `ok` | 146 |  |
