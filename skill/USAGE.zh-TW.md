# 使用指南（3.0：先讀完整份譜、一次問清目標、凍結計畫後產出）

先在工作資料夾放好 `job.json`（以 `assets/job_template.json` 為底，填 `pdf`、`pages`；照片來源加
`"source": {"kind": "photo"}`），並執行 `python3 scripts/doctor.py` 確認環境。以下指令都在工作資料夾執行，`S=` 指向
skill 的 `scripts/`。正式輸出請一律放在 `out/` 底下。

## 0. 兩階段流程

3.0 把工作分成兩段，中間只問使用者一次：

| 狀態 | 做什麼 | 指令 |
|---|---|---|
| READING | 讀完整份譜，寫來源清冊（每頁類別、每行小節範圍與聲部、歌詞、風險、可行性） | `inventory.py init / set / viewed / check / show` |
| GOAL_PENDING | 依清冊產生這份譜才有的問題，一次問完 | `plan.py questions` |
| GOAL_CONFIRMED | 使用者的回答凍結成產出計畫（含 hash） | `plan.py confirm job.json answers.json --by 使用者` |
| GENERATING_AND_REVIEWING | 辨識、修正、校閱、產出，只做計畫裡的東西 | `plan.py start`，各 exporter |
| DELIVERED | 計畫裡每一項都有「目前有效」的發布紀錄 | `plan.py status` |
| BLOCKED | 無法照計畫完成（例如某頁無法辨識）時停下來問 | `plan.py block --reason`、`plan.py resume`、`plan.py amend --reason` |

不在計畫內的正式輸出會被拒絕（E_PLAN_SCOPE）；`--draft` 草稿不需要計畫。確認後若來源清冊又被改動，正式輸出會停住
（E_PLAN_INVENTORY_CHANGED），要把變動告訴使用者並重新確認。

## 1. 第一階段：讀完整份譜

```bash
python3 $S/render.py job.json --dpi auto && python3 $S/staves.py job.json
python3 $S/inventory.py init job.json
#   逐頁看 work/overview/ov-*.png，把讀到的事實寫進 facts.json：
#   {"pages": {"3": {"class": "music", "systems": [{"bars": [1, 4], "parts": [{"name": "Soprano", "staves": 1, "lyrics": true}]}]}},
#    "parts": [{"name": "Soprano", "role": "voice", "staves": 1, "lyrics": true, "language": "en"}], "risks": [...]}
python3 $S/inventory.py set job.json facts.json
python3 $S/inventory.py viewed job.json 1-24     # 記錄看過哪些頁（綁定圖片 hash，圖片重生就要重看）
python3 $S/inventory.py check job.json           # 必須乾淨：每頁分類、看過、樂譜頁有每行小節範圍與聲部
python3 $S/plan.py questions job.json            # 印出要問使用者的問題
```
同聲部內分部（divisi，例如女高音分成 S1／S2）要逐系統放大看。概覽圖上的小和弦與二度很容易漏掉。每個聲部都要記下分部的小節與形式，寫進清冊的 risks，並把該聲部標成 `divisi: true`。形式分三種：同一符桿的和弦、上下符桿的兩個聲部、臨時加開的譜表。歌詞跟著哪一個聲部也要記下。`plan.py questions` 會問 `divisi`：`split` 表示每個分部聲部都拆成 1／2 部的練習檔，`split:S,A` 只拆指定聲部，`written` 表示不拆。細分規則如下（來源見 `references/divisi.md`）：
- 和弦：最高音給 1 部，最低音給最後一部。
- 上下符桿：依聲部分，不依音高；上符桿是 1 部，下符桿是 2 部。兩部交叉時仍各唱自己的符桿，`divisi.py` 會回報交叉處供對照原譜。
- 單音：兩部同唱（unison）。另一聲部完全沒印東西時也算同唱；印了休止符，該分部就休息。
- 二部分部卻出現三音和弦：原譜沒有說中間音由誰唱，要問使用者，或改用 `--divisi-n 3` 拆成三部。

作品資料（曲名、作曲者、版本）不知道就留 null，不要猜。清冊同時是「應有範圍」：之後漏掉的小節、某行沒讀到的聲部、
缺頁都會擋住正式輸出（E_SCOPE_MEASURES、E_SCOPE_PART_MISSING、E_SCOPE_SOURCE_MISSING）。

把問題與清冊摘要一次問完，回答寫成 `answers.json`，例如
`{"deliverables": ["names", "text", "midi", "audio"], "parts": "all", "naming": "movable-do", "release": "final",
"text": {"ipa": true, "translation": "zh-TW"}}`，再 `plan.py confirm`。首調唱名的調性對照必須由使用者確認；
調號不等於調性。

## 2. 發布規則（每個輸出都一樣）

正式輸出只經過 `release.py` 這一條路：計畫要包含它；閘門檢查來源範圍、validator、綁定內容與證據的校閱、依「來源種類」
（pdf／photo 全部頁面檢查都要跑；MusicXML／手動輸入不需要）要求的頁面檢查且涵蓋每一個應檢查項目、綁定 fingerprint 的
resolution、歌詞／IPA／翻譯完整性，以及衍生輸出的來源品質。候選檔先寫進 staging、回讀驗證，再搬到正式檔名，最後在
`out/releases/index.json` 寫一筆紀錄；這筆紀錄才是「正式」的依據，沒有紀錄的檔案一律不算。

| 層級 | 需要附證據校閱的小節 | 檔名 |
|---|---|---|
| final（預設） | 每一個交付的小節 | `NAME.pdf`、`NAME.mid` |
| checked | 所有風險小節＋固定抽樣（有限母體、超幾何精確上界，見 `references/sampling.md`） | `NAME.CHECKED.pdf`、`NAME.CHECKED.mid` |

輸入改變後，舊輸出在下一次執行任何 exporter 時、或 `release.py sweep` 時改名為 `NAME.STALE.ext`；
`release.py status job.json` 隨時列出每個輸出是 CURRENT、STALE（附原因）或 UNCOMMITTED。

## 3. 辨識、修正、校閱

```bash
python3 $S/plan.py start job.json
python3 $S/omr.py run job.json --retries 2 && python3 $S/omr.py import job.json --parts "Soprano,Alto,Tenor,Bass,Pno:2"
python3 $S/omr.py fill-layout job.json
python3 $S/validate.py work/score.json --report work/validation.json
python3 $S/score.py apply work/score.json work/corrections.json --reviewer 你的名字
python3 $S/check.py boxes job.json --apply
python3 $S/check.py run job.json --checks verify,accrules,tiecheck,hollowcheck,seconds,align,extraheads,lyricpos
python3 $S/check.py tiles job.json accrules /tmp/a.png
python3 $S/check.py resolve job.json seconds --items KEY --as false-positive --reason "..." --reviewer 你的名字
python3 $S/check.py sweep job.json
python3 $S/score.py apply work/score.json marks.json
python3 $S/check.py status job.json --for names [--release checked]
```
聲部名稱要和清冊一致。mark 引用的 sweep 圖必須「一張圖」就涵蓋所標的聲部與小節；證據檔會被 hash，之後被換掉校閱就失效。
使用者口頭確認當證據時要寫 `{"kind": "user", "ref": "確認了什麼", "user_ref": "使用者原話或訊息編號"}`。
resolution 綁定該旗標的 fingerprint（觀察值、期望值、框、相關音符內容、頁面圖），任何一項改變就失效；檢查沒能看到的項目
（SKIPPED 等）要以 `--as checked-by-hand --evidence 圖檔` 處理。移調與打擊樂的發聲方式要以 `confirm_playback` 從譜面確認，
否則 MIDI／MusicXML 會被擋（E_REVIEW_PLAYBACK）。

checked 層級：處理完旗標、校閱完風險小節後才抽樣，而且只抽一次：
```bash
python3 $S/check.py sample job.json --parts Soprano --plan
python3 $S/check.py sample-result job.json "P1|12" correct --evidence work/sweep/004_p3_s1_b12-13.png --reviewer 你的名字
```
抽到錯誤通常會讓計畫被拒（沒有加抽），這時改為整個聲部逐小節校閱（final）。

## 4. 產出

```bash
python3 $S/overlay.py job.json out/names_Soprano.pdf --score work/score.json --parts Soprano --report work/layout_S.json
python3 $S/lyrics.py detect job.json --score work/score.json --parts Soprano --lang eng
python3 $S/lyrics.py set job.json "P1|3|s0" "Hap- py birth- day _" --by-notes --lyrics lyrics_final.json
python3 $S/lyrics.py mark job.json "P1|3|s0" --evidence work/lyrics_review/P1_3_s0.png --reviewer 你的名字
python3 $S/phonetics.py job.json --lyrics lyrics_final.json --out lyrics_final.json --dict words.json --lang en-GB
python3 $S/lyrics.py text job.json --lyrics lyrics_final.json --target zh-TW
python3 $S/overlay.py job.json out/text_Soprano.pdf --score work/score.json --parts Soprano --no-labels \
        --lyrics lyrics_final.json --translation translation.json --glosses fit
python3 $S/guide.py job.json translation.json out/IPA_translation_Soprano.pdf --append-to out/text_Soprano.pdf --parts Soprano
python3 $S/midi.py build work/score.json out/midi/all.mid --job job.json --keep "Soprano,Alto,Tenor,Bass,Pno" \
        --tempo 112 --count-in 4 --each out/midi --each-minus out/minus
python3 $S/divisi.py report work/score.json --parts Soprano,Alto,Tenor,Bass   # 各聲部分部小節、交叉、三音和弦
#   分部聲部：--divisi "Soprano,Alto,Tenor,Bass" 讓 MIDI 拆成 Soprano 1／Soprano 2 等獨立聲軌與 focus 檔
#   音色：人聲預設以鋼琴音色播放（3.0.1）；要合唱音色用 --program "Soprano=choir" 或 job.json playback.programs
python3 $S/midi.py audio "out/midi/Soprano focus.mid" "out/audio/Soprano focus.mp3" --job job.json
python3 $S/score.py export work/score.json out/score.musicxml --formal --job job.json
python3 $S/release.py status job.json && python3 $S/plan.py status job.json
python3 $S/pdfreview.py check job.json out/names_Soprano.pdf          # 讀回交付的 PDF：音名、IPA、譯文、版面
python3 $S/pdfreview.py tiles job.json out/names_Soprano.pdf --images work/pdfreview/S   # 每張圖都要親眼看
python3 $S/pdfreview.py visual job.json out/names_Soprano.pdf --pages 3-12 --images work/pdfreview/S --reviewer 你的名字
python3 $S/pdfreview.py status job.json out/names_Soprano.pdf         # 程式檢查與目視紀錄都通過才回 0
python3 $S/mxlcheck.py check work/score.json out/score.musicxml       # 不經 music21 的 MusicXML 獨立讀回
```
交付前每份音名／歌詞 PDF 都要 `pdfreview.py status` 通過（程式讀回加上一次有紀錄的目視）；PDF 內容沒變時重新發布會保留目視紀錄。導覽 PDF 會逐一讀回標題、每行歌詞與譯文，缺一行就不能發布。音檔與 MIDI 的同步只看聽得到的音（靜音聲部與音量為 0 的不算），以起始延遲加上分段延遲計算漂移，兩者都必須在 30 ms 內。
歌詞：來源清冊標示有歌詞的每一行都必須存在、照譜打字、`lyrics.py mark` 校閱、對齊目前的音符；IPA 必須有出處或鎖定；
發音行（3.0.0）：預設印在歌詞下的是給不讀 IPA 的團員看的「英式拼讀」（由校對過的 IPA 推得，例如 thinn kah tē → tee(n) gkah' dtay；bp/dt/gk 表示不送氣的 p/t/k，(n) 為鼻化，' 為短促入聲，聲調不標）；指揮要 IPA 時用 `phonetics.py --pron ipa`。譜上或使用者提供的拼音（台羅、拼音等）一律照原樣保留，不主動更改，看起來像錯字的只回報、不改（除非使用者指示）。頁尾放不下的讀音標「Pron. m.N」。英文歌詞與大寫襯詞（Woo、Doo Wah、Ah）不加拼讀。
同一聲部分部且歌詞不同（例如男低音 2 唱 Woo、男低音 1 唱歌詞）：下聲部另立 `PART|頁|sN|v2` 一行；兩部唱同一行字時以 `lyrics.py mark ... --shared-voices 2` 註記。某系統中只有休止的譜表不要求歌詞行。
翻譯片語必須涵蓋每一行且來自目前的歌詞。歌詞對齊採用 MuseScore 的版面規則：一般音節置中於符頭，跨多個音的 melisma
音節靠左對齊符頭（`references/musescore-research.md`）。音檔只能由已發布且有效的 MIDI 產生，層級不會高於該 MIDI；
不加 `--formal` 的 MusicXML 只是 `work/` 底下的內部工作檔。

鋼琴與其他伴奏：多譜表 `Pno:2`、`Org:3`；8va 存實際音高並記 `ottava`；移調樂器存記譜音高、MIDI 轉實際音高，移調只從
`<transpose>` 或 `set_transpose` 來；打擊樂不標音名、在鼓組頻道播放。3.0 起伴奏的和弦與多聲部也算風險小節（2.3 的豁免
沒有資料支持，已撤回）。

## 5. 交付時要說明

計畫內容與實際交付的對照；每個檔案的層級（CHECKED 要列每個聲部的風險小節數、N、n、抽樣錯誤數與上界，並說明未校閱
小節仍可能有錯）；校閱方式；`mutation_test.py job.json --parts ... --n 10 --seed S` 量到的檢查抓錯率（先檢查未改動的副本當基準，每個譜表小節最多一個突變，只有在突變位置新出現的必須處理旗標才算抓到；依突變種類列出偵測率、未突變小節的誤報數，以及 rc4 起的「發布閘門阻擋率」：突變所在小節出現任何新的必須處理旗標、使閘門擋下發布的比例）；草稿、頁尾音標、留在附錄的譯文；判斷（divisi、
編者臨時記號、無法辨識處）；沒有交付的項目與原因。沒跑過的檢查不可宣稱跑過。

## 6. 三種使用情境（第一階段都相同：讀完整份譜 → 一次提問 → 凍結計畫）

**A. 只要男低音的音名譜（單聲部）。** 清冊讀完後只問這份譜真正不確定的事：唱名系統、發布層級（若使用者已說「每小節
都要對過」就不再問）。計畫：`{"deliverables": [{"kind": "names", "parts": ["Bass"]}], "naming": "letter"}`。第二階段
OMR（或單一聲部的 CV 路徑）→ 修正 → 頁面檢查 → 每張 sweep 圖校閱 → `overlay.py ... --parts Bass`。只會產出一份
`out/names_Bass.pdf`；計畫外的其他聲部或 MIDI 都不會產生。

**B. 女高音的 IPA 與中文翻譯。** 清冊記下哪些行有歌詞、幾段歌詞、語言；問題包括發音規範（例如英式合唱 vs. 美式）、
翻譯語言。計畫：`{"deliverables": [{"kind": "text", "parts": ["Soprano"], "options": {"ipa": true, "translation": true}},
{"kind": "guide", "parts": ["Soprano"]}]}`。第二階段：照譜打每一行歌詞並 `lyrics.py mark`、研究後的單字表產生 IPA、
`lyrics.py text` 後填譯文、`overlay.py --no-labels --lyrics --translation`、`guide.py --append-to`。清冊上有歌詞但沒打字
的行、未鎖定的 IPA、根據舊歌詞寫的譯文都會擋住正式檔。

**C. 含鋼琴伴奏的分聲部練習檔。** 清冊記下鋼琴兩行、移調或打擊樂器、反覆記號；問題包括要哪些聲部的 focus／minus-one、
速度、是否要音檔、D.C./D.S. 的演奏順序。計畫：`{"deliverables": ["midi", "audio"], "parts": "all"}`。第二階段：
鋼琴同樣要校閱（3.0 起和弦也是風險小節），移調樂器以 `confirm_playback` 確認，`midi.py build --each --each-minus`，
再以 `midi.py audio --job` 從已發布的 MIDI 產生音檔。MIDI 過期時音檔一起變成 STALE。

這三個情境的工具鏈與擋關行為有自動化測試（tests/test_v30_p0*.py 的 workflow 與 P0-08 測試）；真實樂譜的端到端執行
紀錄見 tests/REPORT.md 與 tests/ACCEPTANCE.md。
