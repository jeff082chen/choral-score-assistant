# 使用指南（2.3：兩種發布層級、逐小節校閱證據、歌詞音標翻譯與練習音檔）

先在工作資料夾放好 `job.json`（以 `assets/job_template.json` 為底，填 `pdf`、`pages`），並執行
`python3 scripts/doctor.py` 確認環境。以下指令都在 skill 目錄外的工作資料夾執行，`S=` 指向 skill 的 `scripts/`。

## 0. 先決定發布層級（2.3）

兩種層級都要求：範圍完整（沒有漏頁、漏譜表）、`validate.py` 沒有 error、必要的頁面檢查已在目前的內容版本上跑過且
沒有未處理的旗標（音符連到譜面符頭框時才適用）。差別只在「哪些小節有人拿原譜逐一比對過」：

| 層級 | 需要附證據校閱的小節 | 檔名 | 適合 |
|---|---|---|---|
| final（預設） | 每一個交付的小節 | `NAME.pdf`、`NAME.mid` | 正式演出準備、要以「已校對」名義分享的檔案 |
| checked | 所有風險小節＋其餘小節的隨機抽樣，直到未校閱小節錯誤率的 95% 上界不超過目標（預設 15%） | `NAME.CHECKED.pdf`（每頁頂端印出抽樣數據）、`NAME.CHECKED.mid` | 單一聲部的快速練習譜、初期排練、很長的譜 |

風險小節＝validator 有 error／warning／risk（多音和弦、多個臨時記號、二度、連音、跨小節線 tie、多聲部、辨識低分）
或頁面檢查有 must-resolve 旗標（不論是否已處理）的小節。抽樣由 `check.py sample` 依內容版本決定種子，重抽會得到
相同的小節；抽到的小節在抽樣後被修改，就算抽樣發現一個錯誤，上界會升高並要求加抽（0 錯：19 小節；1 錯：30 小節）。
細節與假設見 `references/review.md` §6。都達不到時只能用 `--draft` 產生蓋章的 `*.DRAFT.*`。

## 1. 只標單一聲部音名（輕量 CV 路徑，不需 OMR）

```bash
python3 $S/render.py job.json --dpi auto && python3 $S/staves.py job.json   # 看 work/overview/ 決定 staff 編號
# job.json → parts: {"Bass": {"targets": [{"page": 3, "staff": 3, "clef": "bass", "key": 0}, ...]}}
python3 $S/detect.py job.json && python3 $S/review.py notes job.json          # 校閱圖：每個符頭有 id
python3 $S/apply.py job.json                                                  # work/corrections_cv.json（以 id 修正）
python3 $S/overlay.py job.json "譜 Bass (音名).pdf" --notes notes_final.json
```
CV 路徑以「一行譜表」為校閱單位：在 `corrections_cv.json` 對該行寫
`"reviewed": {"evidence": {"kind": "image", "ref": "work/review_cv/r000.png"}, "reviewer": "..."}`，沒有證據的行不算校閱，
輸出只會是 DRAFT。CV 路徑沒有 checked 層級。

## 2. 複音、鋼琴、多聲部（OMR 路徑）

```bash
python3 $S/omr.py run job.json --retries 2 && python3 $S/omr.py import job.json --parts "S,A,T,B,Pno:2"
python3 $S/omr.py fill-layout job.json                                        # 引擎漏掉的譜表
python3 $S/validate.py work/score.json --report work/validation.json          # 先看錯誤：漏附點、漏休止、treble8
python3 $S/review.py score job.json --parts Pno --risk-only                   # 依 review/queue.md 由高風險開始
python3 $S/score.py apply work/score.json work/corrections.json --reviewer 你的名字   # 以事件／音符 id 修正
```
修正與檢查的循環見第 6 節；音名輸出見第 5 節。和弦標籤以一欄由高到低排列；放不下的標籤不會蓋住譜面，而是列在
`--report` 的 conflicts 中。

## 3. IPA 與歌詞翻譯

```bash
python3 $S/lyrics.py detect job.json --score work/score.json --parts B --voice 1 --lang chi_tra
python3 $S/lyrics.py set job.json "P4|3|s0" "天 佮 地 中 間 到 底 是 離 佫 遠 _" --by-notes   # _ = 同一音節延續
python3 $S/lyrics.py set job.json "P4|3|s0" "thinn kah tē tiong-kan tàu-té sī lî luā hn̄g" --field roman
python3 $S/phonetics.py job.json --romanization tailo        # 英德法義拉丁等：--dict words.json（研究後的發音）
python3 $S/lyrics.py sheets job.json --lyrics lyrics_final.json
python3 $S/lyrics.py text job.json --lyrics lyrics_final.json --target zh-TW  # → translation.json，再填譯文與表情提示
python3 $S/overlay.py job.json "譜_音標翻譯_B.pdf" --score work/score.json --parts B --no-labels \
        --lyrics lyrics_final.json --translation translation.json --glosses fit --report work/text_B.json
python3 $S/guide.py job.json translation.json "IPA_translation_B.pdf" --append-to "譜_音標翻譯_B.pdf"
```
音標翻譯譜不檢查音高校閱（只要求範圍完整、IPA 沒有 pending、歌詞不是未確認的 OCR），因此沒有 checked 層級的差別。

## 4. 分聲部練習 MIDI

```bash
python3 $S/midi.py build work/score.json "all.mid" --job job.json --keep S,A,T,B,Pno --tempo 112 --count-in 4 \
        --each out/midi --others-volume 40 [--measures 10-24] [--release checked]
python3 $S/midi.py audio "out/midi/B focus.mid" "out/audio/B focus.mp3"
```
閘門沒過時不輸出；`--draft` 只產生 `*.DRAFT.mid`（舊參數 `--allow-invalid` 仍可用）。每個輸出都會重新讀回，並和獨立
計算的期望值逐音比對。請一律帶 `--job`：必要的頁面檢查、`playback.order` 與 swing 都從 job 讀取。

## 4b. 鋼琴與其他伴奏樂器（2.3）

伴奏部分和人聲走同一條路（OMR → 修正 → 檢查 → 校閱 → 發布），差別在幾個譜面規則：
- **多譜表**：鋼琴 `Pno:2`、管風琴 `Org:3`（第 3 行是踏板）、豎琴 `Hp:2`。最下面一行的音名預設標在譜表下方
  （不必再給 `--below Pno:2`；要放上方用 `--above Pno:2`）。
- **8va／8vb**：score.json 存「實際音高」並在事件上記 `ottava`；OMR 常漏掉這條線或它的結束點，在 sweep 圖上會看到
  整段差八度 → `{"op":"set_ottava","part":"P6","staff":1,"measure":12,"onset":"2","to_measure":14,"shift":1}`。
- **移調樂器**（降 B 調單簧管、F 調法國號、低音提琴、吉他…）：存「譜面記譜音高」，MIDI 依 `transpose` 轉成實際音高。
  移調只從 MusicXML 的 `<transpose>` 或 `set_transpose` 來；名稱看起來是移調樂器但沒有設定時會出現
  `E_TRANSPOSE_UNSET`，擋住 MIDI。音名預設標記譜音（照譜上的符頭），`job.json → naming.transposing: "sounding"`
  改標實際音高。
- **打擊樂**：無音高的音符不標音名，MIDI 在鼓組頻道依 GM 鼓號播放（`set_unpitched`、`set_part perc_key`）。
- **checked 層級**：伴奏部分的三音和弦與多聲部不算風險小節（那是織體本身），五音以上和弦、二度、臨時記號仍算。
  這是判斷，尚未在真實鋼琴譜上量過，請跑 `mutation_test.py --parts Pno` 並在交付時說明。

```bash
python3 $S/overlay.py job.json "譜_音名_Pno.pdf" --score work/score.json --parts Pno --report work/layout_Pno.json
python3 $S/midi.py build work/score.json all.mid --job job.json --keep "S,A,T,B,Pno" --each out/midi --each-minus out/minus
```
`--each-minus` 為每個人聲各產生一個「去掉自己」的混音（自己的聲部音量 0，其他聲部與伴奏全開），適合跟伴奏練唱。

## 5. 預設輸出：每個聲部各自一份

除非使用者另外指定，音名與音標／翻譯不放在同一份譜上，而且每個聲部各一份：

```bash
for P in S A T B Pno; do python3 $S/overlay.py job.json "譜_音名_$P.pdf" --score work/score.json --parts $P \
     [--below Pno:2] [--release checked] --report work/layout_$P.json; done
```
放不下時先縮小、稍微左右移，最後才移到附近空白處並以細引線連回原音符；引線與文字都不可壓到譜面墨跡。
仍放不下的項目列在報告的 conflicts；使用者同意略過的才可列入 `--accept`，否則不會產生正式檔。

## 6. 逐音比對與校閱（每輪修正後都跑）

```bash
python3 $S/check.py boxes job.json --parts "S,A,T,B" --apply     # 補上新增音符、倚音的符頭框
python3 $S/check.py run job.json --checks verify,accrules,tiecheck,hollowcheck,seconds,align,extraheads --parts "S,A,T,B"
python3 $S/check.py tiles job.json accrules /tmp/a.png           # 任一檢查的旗標拼圖，逐張看
python3 $S/check.py resolve job.json seconds --items KEY --as false-positive --reason "..." --reviewer 你的名字
python3 $S/check.py sweep job.json --parts "S,A,T,B"             # 每兩小節一張比對圖（綁定目前內容版本）
python3 $S/score.py apply work/score.json marks.json             # mark 必須引用目前版本的 sweep 圖
python3 $S/mutation_test.py job.json --parts "S,A,T,B"           # 量這份譜上檢查抓錯的比例
python3 $S/check.py status job.json --for names --parts "S,A,T,B" [--release checked]   # RELEASABLE 才能出正式檔
```
各檢查：verify（音高位置、空心／實心、附點、臨時記號墨跡）、accrules（臨時記號依垂直高度配對與種類）、
seconds（二度擠到符桿另一側）、hollowcheck（二分／全音符環形模板）、tiecheck（連結線弧線 vs. 資料中的 tie）、
align（同拍垂直對齊）、extraheads（未被認領的符頭狀墨跡）。這些是線索不是判決；`sweep` 圖的目視比對才是正式校閱
紀錄。mark 的格式：
`{"op":"mark","part":"P4","measures":[0,1],"aspects":["pitch","rhythm"],"evidence":{"kind":"sweep","ref":"work/sweep/000_p3_s0_b1-2.png"}}`。
checked 層級：先處理完旗標，再 `check.py sample`，只需比對風險小節與抽到的小節（見第 0 節）。
拍照的譜：OMR 請在拉直後的頁面（work/rect）上跑，系統被切開時切成上下兩半再合併（references/omr.md §5）。

## 狀態與回報

交付時依各檔 manifest 說明層級（FINAL／CHECKED／DRAFT）；CHECKED 檔要說明每個聲部的風險小節數、抽樣數、抽樣錯誤數
與錯誤率上界，以及「未校閱小節仍可能有錯」。也要說明哪些標籤因版面衝突未畫、哪些頁面 OMR 失敗、哪些是判斷（divisi、
編者臨時記號、譜面無法辨識處）。

## 完整流程（2.2 以 Rutter〈It was a lover and his lass〉實際跑過的步驟為例，final 層級）

**0. job.json**：`"pages": "3-12"`（輸出只含這幾頁）、`source_layout`（每頁幾行、每行幾小節，用來擋掉漏小節的辨識結果）、
`playback`（`swing: "dotted8"` 與出處、反覆記號時的 `order`）。

**1. 辨識與補洞**
```bash
python3 $S/omr.py run job.json --pages 3-12 --retries 2
python3 $S/omr.py import job.json --parts "S,A,T,Bar,B,Pno:2,Db" --page-parts 10=S,A,T,Bar,B,Pno:2
python3 $S/omr.py fill-layout job.json          # 引擎漏掉的譜表：用 staves.py 補版面
```
引擎漏掉整行譜表時會自己塞全休止符；2.2 會把它記成 part_gap，擋住所有輸出，直到你照譜補上並以
`resolve_scope_gap` 附證據關閉。

**2. 修正、檢查、逐小節校閱**
```bash
python3 $S/score.py apply work/score.json corr.json --reviewer 你的名字     # 一個檔案全成功或全不套用
python3 $S/check.py boxes job.json --parts "S,A,T,Bar,B" --apply
python3 $S/check.py run job.json --checks verify,accrules,tiecheck,hollowcheck,seconds,align,extraheads --parts "S,A,T,Bar,B"
python3 $S/check.py tiles job.json accrules /tmp/a.png                     # 看每一個旗標，改資料或改偵測器
python3 $S/check.py sweep job.json --parts "S,A,T,Bar,B"                   # 每兩小節一張比對圖
python3 $S/score.py apply work/score.json marks.json                       # mark 必須引用目前版本的 sweep 圖
python3 $S/mutation_test.py job.json --parts "S,A,T,Bar,B"                 # 量這份譜上檢查抓錯的比例
python3 $S/check.py status job.json --for names --parts "S,A,T,Bar,B"      # RELEASABLE 才能出正式檔
```

**3. 音名譜**：每個聲部一份 `overlay.py ... --parts 聲部`；有空間衝突就不會產生正式檔。

**4. 歌詞、音標、翻譯**
- `lyrics.py detect` 的 OCR 只是草稿。每一行用 `lyrics.py set SID "文字" --by-notes` 照譜打：一個音一個 token，
  `_` 是同一音節延長（melisma）；被連結線連過來的音會自動跳過；打的字蓋不滿該行的音會直接報錯。
- 音標：先研究演唱規範（英式合唱：不捲舌、GOAT 唱 [oʊ]、the 在母音前 [ðɪ]），寫成單字表（每個單字用 `.` 切成譜上
  的音節）並附出處，再跑 `phonetics.py --dict 單字表 --lang en-GB`。
- `lyrics.py text` 產生 translation.json，填入短譯文、段落對照、詞彙說明與表情提示（標小節）。
- `overlay.py --no-labels --lyrics ... --translation ... --glosses fit`，再用 `guide.py ... --append-to` 接上附錄。
  譜面放不下的音標會進該頁頁尾（例：m.8 S and [ænd]），放不下的譯文留在附錄，兩者都列在報告裡。

**5. MIDI 與音檔**
```bash
python3 $S/midi.py build work/score.json all.mid --job job.json --keep "S,A,T,Bar,B" --tempo 112 --count-in 4 --each out/midi
python3 $S/midi.py audio "out/midi/Bass focus.mid" "out/audio/Bass focus.mp3"
```
倚音會發聲（落在拍上，每個 1/8 拍），印出的搖擺規則會套用；每個檔案都回讀並和獨立計算的期望值逐音比對；
音檔統一響度（−18 LUFS）。譜上的速度記號不會被辨識，請用 `--tempo` 照譜輸入。

