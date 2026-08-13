# 架構全貌與術語表(Domain Model & Terminology)

> 狀態:v1.0 · 2026-08-12 · 內容取自 `docs/process/plane-qa-guideline.md` B0(v1.3,2026-08-05)獨立整理而成
> 對象:任何需要理解「專案管理 → 測試」四軸如何串接,或查一個名詞定義的人
> **本文件是架構全貌與術語定義的唯一權威來源。** 怎麼設定、怎麼判斷、覆蓋率怎麼算等行為規則仍在 `plane-qa-guideline.md` 各節,本文件只連結、不重抄——避免同一件事兩個地方各寫一份而彼此漂移。

## 這份文件回答什麼

- 專案管理到測試之間,到底有幾條軸、各自代表什麼、由哪個欄位承載
- 這些軸在哪四個位置相接,以及為什�麼那四個位置才是真正決定系統行為的地方
- 每一層(Initiative / Epic / Feature / Story / Task / Cycle / Release)各自看什麼數字、做什麼決策
- 系統裡出現的每一個名詞(Epic、Story、Cycle、TestCaseVersion、ReleaseEvidence…)分別是什麼

**不回答**:現在做到哪了、哪個缺口還沒修完、覆蓋率門檻怎麼算(這些會隨 backlog 變動,留在 `plane-qa-guideline.md` 對應章節,不進這份文件以免跟著過期)。

---

## 1 · 四個正交的軸

**這不是一棵樹,是四個正交的軸。** 企業敏捷框架(SAFe 尤其明顯)習慣畫一座金字塔 Portfolio → Program → Team,由上而下拆到底;本系統刻意不是那樣,因為壓成一棵樹會遺失資訊。

| 軸         | 回答                     | 載體                                           | 形狀              |
| ---------- | ------------------------ | ---------------------------------------------- | ----------------- |
| ① **拆解** | 工作怎麼切、誰負責       | `Issue.parent` + `IssueType.level`             | 樹,可任意深度     |
| ② **排程** | 什麼時候做、屬於哪個能力 | `CycleIssue`、`ModuleIssue`、`Issue.milestone` | **切面,不是階層** |
| ③ **驗證** | 憑什麼算完成             | `TestCase` → `TestCaseVersion` → `TestStep`    | 版本鏈            |
| ④ **證據** | 實際驗了什麼、結果如何   | `TestRun` → `TestRunCase` → `TestResult`       | 僅追加的流水      |

**② 最常被誤讀成階層。** Cycle 與 Module 是 M:N join table,一個 Story 可以同時在 Sprint 12、屬於「查詢能力」模組、掛在 v2.0 里程碑下。它們是同一批 work item 的三種切法,誰也不包含誰。把 Module 當成 Epic 的下層會立刻矛盾——一個 Epic 的 story 往往散在多個 module 裡。

## 2 · 完整關係圖

```mermaid
flowchart TB
  WS[Workspace]
  INIT["Initiative<br/>跨專案的策略成果"]
  PROJ[Project]

  WS --> PROJ
  WS --> INIT
  INIT -. "InitiativeProject (M:N)" .-> PROJ

  subgraph AXIS1["① 拆解軸 — Issue.parent + IssueType.level（樹）"]
    direction TB
    EPIC["Epic — level 0"]
    FEAT["Feature — level 1"]
    STORY["Story — level 2 ★唯一直接量測點"]
    BUG["Bug — level 2"]
    TASK["Task — level 3"]
    EPIC --> FEAT --> STORY --> TASK
  end

  subgraph AXIS2["② 排程軸 — 切面，不是階層"]
    direction TB
    CYCLE[Cycle 時間箱]
    MODULE[Module 能力分組]
    MILE[Milestone 交付檢查點]
  end

  PROJ --> EPIC
  PROJ --> CYCLE

  CYCLE -. "CycleIssue (M:N)" .-> STORY
  MODULE -. "ModuleIssue (M:N)" .-> STORY
  MILE -. "Issue.milestone (FK)" .-> STORY

  subgraph AXIS3["③ 驗證軸 — 版本鏈"]
    direction TB
    TC[TestCase]
    TCV["TestCaseVersion（不可變）"]
    TS[TestStep]
    TC --> TCV --> TS
  end

  STORY == "接合點 A：TestCaseWorkItemLink (M:N)" ==> TC

  subgraph AXIS4["④ 證據軸 — 僅追加流水"]
    direction TB
    TR[TestRun]
    TRC[TestRunCase]
    TRES["TestResult（append-only）"]
    TR --> TRC --> TRES
  end

  TCV == "接合點 B：TestRunCase.test_case_version（釘版本）" ==> TRC
  CYCLE -. "接合點 D：TestRun.cycle" .-> TR
  MODULE -. "接合點 D：TestRun.module" .-> TR

  DEFECT["Defect = Issue"]
  TRES == "接合點 C：TestResultIssueLink" ==> DEFECT
  DEFECT -. "回到拆解軸，閉環" .-> EPIC
```

圖例:實線 = 拆解軸的父子樹;細虛線 = M:N / FK 的橫向掛載;粗雙線 = 四個接合點(承重結構,見下節)。

## 3 · 接合點才是承重結構

**四個軸本身好懂,真正決定系統行為的是它們相接的四個位置。**

| 接合點                                | 連接        | 為什麼關鍵                                                                 |
| ------------------------------------- | ----------- | -------------------------------------------------------------------------- |
| **A** `TestCaseWorkItemLink`          | 拆解 ↔ 驗證 | 契約掛在**哪一層**決定覆蓋率怎麼算。掛 Story 是刻意的                      |
| **B** `TestRunCase.test_case_version` | 驗證 ↔ 證據 | 釘住版本。契約之後改版不影響已完成的驗證,「當時測的是哪一版」永遠可答      |
| **C** `TestResultIssueLink`           | 證據 ↔ 拆解 | 缺陷是**真的 work item**,不是測試系統的內部物件,回到拆解軸走一般流程       |
| **D** `TestRun.cycle` / `.module`     | 排程 ↔ 證據 | 「這個 sprint 驗了什麼」。run builder 兩個下拉都送出(`run-builder.tsx:94`) |

**接合點 C 是整套架構的價值所在:證據軸的產出回流成拆解軸的輸入,迴圈閉合。** 這也是為什麼缺陷必須從 failed / blocked 結果原子建立——那筆交易同時創造了迴流的起點與它的來源憑證。

## 4 · 每一層做什麼決策、讀什麼數字

**全系統只有 Story 層在真正量測。** Epic 與 Feature 的每一個數字都是沿 `Issue.parent` roll-up 出來的,沒有獨立來源。

| 層         | 決策                | 數字來源                           |
| ---------- | ------------------- | ---------------------------------- |
| Initiative | 要不要投資          | 跨專案彙總                         |
| Epic       | 能力投入是否見效    | **roll-up** 覆蓋率                 |
| Feature    | 價值交付到什麼程度  | **roll-up** 覆蓋率 + 最差狀態      |
| **Story**  | **驗收(DoR / DoD)** | **契約 pass / fail —— 直接量測**   |
| Task       | 分工                | —                                  |
| Cycle      | 這個時間箱交付什麼  | run scorecard                      |
| Release    | 能不能出貨          | gate 五類 blocker(見 guideline B5) |

> `Epic` 的進度永遠由後代 roll-up 算出,不讀它自己的 `state`。Epic 的 state 是人手動設的、estimate 通常是空的,拿它回答「這條線做得如何」等於問錯對象。

## 5 · 在 Work Items 讀拆解軸的實際規則

Work Items 的 list 與 spreadsheet 都能 group by Story(顯示篩選的「Story」選項),把 task 依所屬 Story 分堆,每組標題帶該組筆數。等同 sprint 執行板;與 `leaf_only` 併用就只剩可執行的工作。

| 行為               | 實際規則                                                                            |
| ------------------ | ----------------------------------------------------------------------------------- |
| 哪些項目成為分組欄 | `type__level == 2`,不是「所有有子項的項目」                                         |
| 為什麼限定 level 2 | 分頁器每個分組值開一個 window partition,「任意 parent」的數量隨 backlog 無上限成長  |
| Bug 也會出現       | Bug 與 Story 同為 level 2。用名字排除會在 workspace 改名時失效;空欄由顯示空群組控制 |
| 掛錯層的 task      | parent 是 Feature 的 task 落進 **None** 組——階層跳級了,這裡刻意不掩蓋               |
| 每組筆數來源       | grouped response 既有的 `total_results`,不是前端另外算的                            |
| 拖拉換組           | **停用**。拖到另一個標題等於改寫 `parent_id`,那是在拆解樹裡搬家,需要循環引用檢查    |

> 分組欄的名稱由 `work-item-group-options/parent/` 提供,與分頁器共用 `story_grouping_queryset` 一份定義——兩份定義會漂移成「有標題沒群組」或「有群組沒標題」。

## 6 · 與 SAFe 詞彙對照

| SAFe / 企業敏捷                  | 本系統                                 | 承載方式                                |
| -------------------------------- | -------------------------------------- | --------------------------------------- |
| Strategic Theme / Portfolio Epic | **Initiative**                         | workspace 層,`InitiativeProject` 跨專案 |
| Program Epic / Capability        | **Epic**                               | `IssueType` level 0 + `is_epic`         |
| Feature                          | **Feature**                            | level 1                                 |
| Story                            | **Story**                              | level 2 ← 契約掛這裡                    |
| Enabler / NFR                    | **Story + `requirement_kind=quality`** | 不是獨立型別,見 guideline B2            |
| PI / Release                     | **Milestone**                          | project 層檢查點,`Issue.milestone`      |
| Iteration / Sprint               | **Cycle**                              | `start_date` / `end_date`               |
| Value Stream / ART               | **Module**                             | 依產品能力切                            |
| Team                             | **Project**                            | 無獨立層                                |

## 7 · 五個刻意的設計取捨

要挑戰這個架構之前先讀這五條——每一條都是已經權衡過的取捨,不是尚未想到的缺口:

1. **沒有獨立的 Team / ART 層** —— Project 兼任。多團隊靠多專案加 Initiative 串,不是靠加一層
2. **FR / AC / BDD / TestCase 壓成一個物件** —— test case 就是驗收條件。省掉一整層追蹤,代價是沒有 `FR-XXX-001` 這種獨立識別碼
3. **NFR 與 Story 同階,不另開子層** —— NFR 橫跨所有層級,做成子層會逼它選一個歸屬,而「Feature 層的效能要求」就無處可放
4. **排程軸刻意不是階層** —— 保留一個 work item 同時屬於多個切面的能力
5. **量測只在 Story 層發生** —— 上層一律 roll-up,不允許獨立填報,避免各層數字互相矛盾

## 8 · 術語總表(Glossary)

一句話定義;完整行為規則見對應章節連結(`docs/process/plane-qa-guideline.md`,以下簡稱 guideline)。

### ① 拆解軸

| 名詞                         | 定義                                                                                     | 詳細規則             |
| ---------------------------- | ---------------------------------------------------------------------------------------- | -------------------- |
| `Workspace`                  | 最外層容器,所有 Initiative / Project 的邊界                                              | —                    |
| `Initiative`                 | 跨專案的策略成果;透過 `InitiativeProject`(M:N)關聯專案                                   | 本文件 §1、§6        |
| `Project`                    | 拆解軸與排程軸交會的基本容器;等同 SAFe 的 Team,系統無獨立 Team 層                        | 本文件 §6            |
| `Issue.parent`               | 拆解軸的鏈結欄位,樹狀、可任意深度                                                        | 本文件 §1            |
| `IssueType.level`            | 決定 work item 在拆解軸的層級:0 Epic / 1 Feature / 2 Story,Bug / 3 Task                  | guideline B1         |
| `IssueType.is_epic`          | 標記 level 0 型別是否為 Epic,驅動 `/epics` 頁面的 `type__is_epic` 篩選                   | guideline B1         |
| `IssueType.needs_acceptance` | 決定該型別是否進覆蓋率報表;預設 `true`,Task / Bug 須手動關閉                             | guideline B1、B5     |
| Epic                         | level 0,跨數個 Feature 的商業能力                                                        | guideline B1         |
| Feature                      | level 1,一組連貫的系統能力                                                               | guideline B1、B2     |
| Story                        | level 2,一次迭代交付的使用者價值;**契約掛這裡,唯一直接量測點**                           | guideline B1、B4、B5 |
| Bug                          | level 2,缺陷,走一般交付流程,`needs_acceptance=false`                                     | guideline B1         |
| Task                         | level 3,Story 底下的實作或維運工作,`needs_acceptance=false`                              | guideline B1         |
| `Issue.requirement_kind`     | 需求性質橫切標籤:`functional` / `quality` / `none`;`none` 表示「不是需求本身」(Task/Bug) | guideline B2         |

### ② 排程軸

| 名詞          | 定義                                                                        | 詳細規則     |
| ------------- | --------------------------------------------------------------------------- | ------------ |
| `Cycle`       | 時間箱(對應 Sprint / Iteration),`start_date` / `end_date`                   | 本文件 §6    |
| `Module`      | 依產品能力分組,不是依團隊或技術層                                           | guideline B1 |
| `Milestone`   | project 層的交付檢查點(對應 SAFe PI / Release),經 `Issue.milestone`(FK)關聯 | 本文件 §6    |
| `CycleIssue`  | Cycle ↔ Issue 的 M:N join table                                             | 本文件 §1    |
| `ModuleIssue` | Module ↔ Issue 的 M:N join table                                            | 本文件 §1    |

### ③ 驗證軸

| 名詞                                   | 定義                                                                                    | 詳細規則     |
| -------------------------------------- | --------------------------------------------------------------------------------------- | ------------ |
| `TestFolder`                           | 契約的階層式收納,`parent` 有階層(UI 目前渲染成扁平清單)                                 | guideline A3 |
| `TestCase`                             | 驗收契約的容器,擁有多個版本                                                             | guideline B4 |
| `TestCaseVersion`                      | 不可變版本鏈的節點;編輯即發新版本                                                       | guideline B4 |
| `TestCaseVersion.case_type`            | 這個契約**用什麼方式驗**:functional / performance / security / reliability / compliance | guideline A3 |
| `threshold_metric/operator/value/unit` | 門檻四欄位;metric / operator / value 三者同時給或同時不給                               | guideline B4 |
| `TestStep`                             | 版本下的有序步驟,對應 BDD 的 When/Then(`action`、`expected_result`)                     | guideline B4 |

> **一個必須記住的區分:** work item 的 `requirement_kind`(這條需求本身是功能還是品質要求)≠ test case 的 `case_type`(這個驗收契約用什麼方式驗)。一條功能需求的驗收條件完全可能包含一個效能門檻——不要用同一個欄位表達兩件事。

### ④ 證據軸

| 名詞              | 定義                                                                                                       | 詳細規則               |
| ----------------- | ---------------------------------------------------------------------------------------------------------- | ---------------------- |
| `TestRun`         | 一輪驗證,綁定 `cycle` / `module`(接合點 D)                                                                 | 本文件 §3              |
| `TestRunCase`     | Run 內單一執行項,釘住 `test_case_version`(接合點 B)                                                        | 本文件 §3              |
| `TestResult`      | 僅追加的執行結果,狀態機 `open -> passed\|failed\|blocked\|skipped`;不帶量測值                              | guideline 共同基礎、B5 |
| `ReleaseEvidence` | 承接測試產不出來的證據(`kind` = slo/scan/review/other,`status` = passing/failing/pending),`key` 專案內唯一 | guideline B3           |

### 接合點

| 名詞                                      | 連接        | 詳細規則  |
| ----------------------------------------- | ----------- | --------- |
| `TestCaseWorkItemLink`(接合點 A)          | 拆解 ↔ 驗證 | 本文件 §3 |
| `TestRunCase.test_case_version`(接合點 B) | 驗證 ↔ 證據 | 本文件 §3 |
| `TestResultIssueLink`(接合點 C)           | 證據 ↔ 拆解 | 本文件 §3 |
| `TestRun.cycle` / `.module`(接合點 D)     | 排程 ↔ 證據 | 本文件 §3 |

### 覆蓋率 / 出貨閘門欄位

| 名詞                            | 定義                                                           | 詳細規則     |
| ------------------------------- | -------------------------------------------------------------- | ------------ |
| `library.linked_percent`        | 已連結需求的 case 佔全部 case;契約庫整齊度                     | guideline B5 |
| `requirements.coverage_percent` | 已被覆蓋的需求佔應有契約需求的比例;**出貨決策看這個**          | guideline B5 |
| `counts_toward_coverage`        | 是否計入覆蓋率分母,避免 roll-up 重複計票                       | guideline B5 |
| `release_gate.ready`            | 五類 blocker 皆空且存在至少一輪 run 才為 `true`;必要非充分條件 | guideline B5 |

### 自動化整合

| 名詞              | 定義                                                                | 詳細規則                          |
| ----------------- | ------------------------------------------------------------------- | --------------------------------- |
| `external_id`     | 自動化契約的穩定外部識別碼,讓每次執行掛回同一個 case(例:k6 → JUnit) | guideline B3                      |
| `idempotency_key` | 每次自動化上傳的去重鍵,避免重試造成重複 run / result                | testing-platform-workflow.md §5.2 |

**唯一寫入路徑是 `plane.testing.services`。** 上述任何實體的建立與狀態轉換都只能經過這一層;直接 ORM、SQL、fixture 寫入不受不變量保護。

---

## 相關文件

- 完整行為規則、設定步驟、覆蓋率與出貨閘門判斷:[`docs/process/plane-qa-guideline.md`](../process/plane-qa-guideline.md)(B0–B6)
- 系統技術架構(C4 model、ADR、部署拓樸):[`testing-platform-workflow.md`](testing-platform-workflow.md)
- 個別架構決策紀錄:[`decisions/`](decisions/)
- 目前哪些缺口還沒完成:guideline B0 的「四個接合點的現況」小節,或 `docs/planning/testing-product-definition.md` 的 backlog
