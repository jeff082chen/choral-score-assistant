# 使用說明

## 一、需要的工具

| 工具 | 用途 | 備註 |
| --- | --- | --- |
| Python 3.11 以上 | 流程本身 | `pip install -r requirements.txt` |
| poppler（`pdftoppm`） | 把 PDF 轉成頁面影像 | |
| Audiveris 5.x | 第一個讀譜引擎 | 放進 PATH，macOS 也會找 `/Applications/Audiveris.app` |
| homr 0.7.x | 第二個讀譜引擎 | 需要 Python 3.11 或 3.12，建議裝在獨立的虛擬環境，以 `--homr` 或環境變數 `CSA_HOMR` 指定執行檔 |
| tesseract | 讀譜表名稱、速度記號、歌詞草稿 | 至少 `eng`；漢字歌詞另需 `chi_tra` |
| fluidsynth、ffmpeg、一個 GM soundfont | 產生 mp3 | 沒有時只輸出 MIDI；soundfont 會在常見位置尋找，也可用 `--soundfont` 指定 |
| Ollama 與 `qwen3.8:27b-q4_K_M` | 歌詞導讀、理解使用者的回答 | 沒有時加 `--no-model`，或改用雲端工作階段（見 `cloud-session.zh-TW.md`） |
| `openbmb/minicpm-v4.7:35b-a3b-q4_K_M`（選用） | 確認人聲譜表上的倚音（`--grace-model`） | 沒有安裝時這一步整個跳過，倚音回到原規則（兩個引擎都讀到才保留） |
| 教育部辭典資料（選用） | 台語、客語歌詞的拼音 | 見第五節 |

## 二、執行

```bash
python pipeline/run.py SCORE.pdf OUT_DIR                 # 整份 PDF，自動分曲
python pipeline/run.py SCORE.pdf OUT_DIR --pages 3-12    # 指定頁碼，當成一首
```

不給 `--pages` 時，沒有樂譜的頁面（封面、前言）會略過，曲目或樂章的起訖頁由版面找出，每一首輸出到 `OUT_DIR/NN-標題/`，`OUT_DIR/pieces.md` 列出切分結果。已經完成的步驟在重跑時會略過，所以中斷後用同一道指令接著跑即可。一個輸出資料夾只放一份譜：資料夾裡已有另一份 PDF 的結果時，流程會停下來列出兩份 PDF（比內容，不比檔名和時間），不會執行任何步驟。請換一個資料夾，或加 `--start-over`：原資料夾會整個改名成 `OUT_DIR-earlier-1`（不刪除），再從頭開始。同一台機器一次跑一份樂譜：兩個讀譜引擎已經會用滿處理器，同時跑兩份只會更慢。

**從舊版升級之後**：以前跑過的資料夾，第一次再跑時請讓本地模型在執行。舊版存的倚音答案在這一版用不上，所以每一處都要重新問。那一次連不到模型（或加了 `--no-model`）時，倚音全部列為沒有確認：兩個引擎都讀到的照樣奏，只有 homr 讀到的不放進音檔，報告會逐處列出。之後連上模型，用同一道指令再跑一次就會補回，讀譜的步驟不必重做。

常用選項：

| 選項 | 作用 |
| --- | --- |
| `--lang eng` | 歌詞與聲部名稱的 tesseract 語言（漢字歌詞用 `chi_tra`）。只影響聲部名稱與歌詞草稿，不影響讀譜 |
| `--names letter\|fixed\|movable\|jianpu\|none` | 印在譜上的音名樣式：字母、固定唱名、首調唱名、簡譜、不印 |
| `--tempo 96` | 不用譜上印的速度時指定每分鐘拍數 |
| `--romanise` | 沒有辭典時也在漢字歌詞下方加拼音（由模型判斷，可靠度較低） |
| `--programs T2=cello,S=52` | 個別聲部的音色 |
| `--unpitched T2,B2:1-8` | 沒有音高的聲部與小節（唸白、拍手）；叉形符頭通常會自動判定，不需要指定 |
| `--no-model` | 不使用模型：不確認倚音（報告列出有幾處沒有確認、各自怎麼處理），沒有歌詞導讀 |
| `--model`、`--host` | 模型名稱與 Ollama 的位址 |
| `--go`、`--answer "…"` | 見下一節 |
| `--start-over` | 把輸出資料夾原有的內容改名放到旁邊，從頭開始（見上） |

### 結束碼

| 結束碼 | 意思 |
|---|---|
| 0 | 全部完成 |
| 1 | 有步驟失敗（訊息說明是哪個程式、哪一頁）。指令本身不能照做、什麼都沒有執行時也是 1，例如對好幾首的整份 PDF 加 `--answer`：訊息以 `--answer was not used and no piece was run` 開頭，並列出每一首該用的指令 |
| 3 | 判讀已顯示，等你回覆（見下一節）。整份 PDF 時，只要有一首在等就是 3；有哪一首失敗則是 1 |
| 4 | 都寫好了，只有要求的音檔沒做出來：缺 fluidsynth、ffmpeg 或音色庫，或其中有檔案失敗。原因寫在 `out/report.md` 和 `run.log` |
| 5 | 都寫好了，但 tesseract 沒有 `--lang` 要的語言包，所以沒有讀出任何文字：聲部名、速度記號、打擊樂譜表名、曲目標題，以及沒有文字層的頁面上的歌詞。缺哪個語言包寫在 `out/report.md` 和 `run.log`；裝好之後再跑一次，讀文字的步驟會重跑 |
| 6 | 4 和 5 同時發生 |

## 三、流程中的提問

讀完譜、找出聲部之後，流程會把它的判讀寫在 `out/questions.md`（附圖）：有哪些聲部、每個系統的譜表各是誰、哪些地方不確定，以及目前的設定值。接著流程停下，結束碼是 3（不是錯誤，代表在等你）。此時有三種做法：

1. 判讀沒問題：同一道指令加 `--go`。
2. 要更正或更改設定：同一道指令加 `--answer "用自己的話寫"`，例如 `--answer "第二行是男高音不是女低音，歌詞是客語，用海陸腔，速度 80"`。模型會把這段話轉成設定並說明它理解成什麼；之後譜會依新的聲部重新融合，再顯示一次判讀。確認無誤後加 `--go`。聲部配置也可以照 `questions.md` 列出的版面編號直接寫，例如 `--answer "L3: Solo, S, A, T, B, piano, piano"`、`--answer "L2 p8 s3: T, B"`（只改第 8 頁第 3 個系統）；一行兩個聲部寫 `S+A`，不是音樂的行寫 `skip`，樂器寫樂器名。聲部在系統中途換行時寫 `--answer "bar 29: S, A, T, B, piano, piano"`（第 29 小節起到該系統結束；小節編號以 `questions.md` 列的為準；標成 B 的行會自動進 B1、B2 的練習檔，不需要另外寫；小節中間切換寫 `bar 29 note 3: …`（第 3 個音起），divisi 交叉寫 `bar 51 swap B` 或 `bar 51 note 2 swap B`）。這種寫法逐字套用，不經過模型。套用不上的回答會列在「NOT APPLIED」。若回答本身表示「這樣就對了」，流程會直接往下做，不需要再加 `--go`。
   辨識沒讀到的音（例如沒讀出來的 divisi）可以直接寫進 `--answer`，音名用實際音高（C4 是中央 C，可寫 F#3、Bb3）：
   - `bar 12 note 3 A add E4`（第 12 小節女低音那一行的第 3 個音，再加一個 E4，該聲部因此分成上下線）
   - `bar 12 note 3 A set G4 E4`（把那個音改成這兩個音）、`bar 12 note 3 A drop`（刪掉那個音）
   - `bar 12 beat 2.5 A insert E4 len 0.5`（那一拍原本沒有音，插入半拍的 E4）
   - 上下線分反了：`bar 12 swap A`。中文寫法「第 12 小節 第 3 個音 A 加 E4」也可以。

   不照印的順序演奏的地方，和一個記號代表好幾小節休止的地方，也直接寫進 `--answer`：
   - `repeat 113-120 x3`（第 113 到 120 小節總共奏 3 次）。中文：「第 113-120 小節奏 3 次」。
   - `after bar 72 go back to bar 10, stop at bar 49`（D.S. 或 D.C. al Fine）。中文：「第 72 小節後回到第 10 小節，停在第 49 小節」。
   - `after bar 40 go back to bar 1, after bar 20 go to bar 41`（al Coda）。中文：「第 40 小節後回到第 1 小節，第 20 小節後跳到第 41 小節」。
   - 跳回去之後，反覆不再做、直接走最後一次的結尾，這是慣例。要照反覆就在後面加 `with repeats`（「照反覆」）。取消跳躍寫 `after bar 72 no jump`（「第 72 小節後不跳」）。
   - `bars 36-45 are the first ending`（第 36 到 45 小節是第一結尾，最後一次不奏）。中文：「第 36-45 小節是第一結尾」。那個反覆沒有第一結尾時寫 `bars 36-45 are no first ending`（「不是第一結尾」）。那裡必須有反覆結尾；沒讀到的話，同一次回答再寫 `repeat 1-45 x2`。
   - `before bar 20 rest 16 bars`（在第 20 小節前補 16 小節休止）。曲尾用 `after bar 20 rest 16 bars`；那個記號本身已經被算成第 20 小節時，寫 `bar 20 is 16 bars of rest`。中文：「第 20 小節前休 16 小節」「第 20 小節是 16 小節休止」。寫 0 就取消。
   - 也可以用自己的話寫，例如「最後那段反覆總共唱三次」「開頭要空十一小節」。模型只負責把句子改寫成上面的寫法，改寫的結果會列出來。句子裡和提問裡都沒有的小節編號不會採用；看不懂的列在 `NOT understood`，提問維持不變。「第三次女高音才唱」這類只在某幾次唱的，目前不能設定。
   - 小節可以寫編號，也可以寫 `page 2 system 3 bar 1`（「第 2 頁第 3 系統第 1 小節」）。編號是本程式數的，可能和譜上印的不同。
   - 補了休止之後，後面的小節會重新編號。同一次回答裡的編號，一律指回答當時 `questions.md` 列的編號；要指到補進去的小節，等下一次回答再寫。
3. 直接編輯 `OUT_DIR/answers.json`（格式寫在 `pipeline/questions.py` 開頭），把 `confirmed` 設為 `true`。

整份 PDF 有好幾首時，回答是對其中一首說的，所以要給那一首：資料夾用 `OUT_DIR/NN-標題`，並加上那一首的 `--pages`。流程結束時會列出在等的每一首和它的指令。對整份 PDF 加 `--answer` 會停下來列出各首的指令，不會執行任何一首；只有一首時照常接受。都確認之後，對整份 PDF 加 `--go`。

可以在回答裡更改的設定：歌詞語言、客語腔調（預設四縣，可改海陸、大埔、饒平、詔安、南四縣）、是否加拼音、音名樣式、速度。譜上已經印了拼音的歌詞一律照譜，不另外加。

## 四、輸出

每一首的 `out/` 內：

| 檔案 | 內容 |
| --- | --- |
| `midi/`、`audio/` | `all`（全體）、`<聲部>`（單獨）、`<聲部>_guide`（該聲部大聲、其他小聲）；同一行有 divisi 的聲部另有 `-upper`、`-lower`；有伴奏時有 `piano`、`instrument`、`all_with_accompaniment` |
| `report.md` | 讀譜摘要：每種決定方式的小節數、用了什麼速度、需要確認的地方 |
| `review/` | 證據不足的小節，每筆附原因、兩個引擎各自的讀法與該小節的截圖（`review.html` 給人看，`review.json` 給程式） |
| `lyrics_guide.md` | 歌詞導讀草稿：歌詞原文、拼讀、翻譯與解析 |
| `<聲部>` 的音名 PDF | 在原譜上印該聲部的音名，導讀附在最後；有辭典或要求時，漢字歌詞下方印拼音 |
| `questions.md` | 流程對聲部的判讀與提問 |

`report.md` 與 `review/` 列出的地方是流程自己知道沒有把握的小節，使用前請看過。兩個引擎一致但都讀錯的小節，流程無法發現。

## 五、歌詞的語言與拼音

漢字歌詞而譜上沒有印拼音時，流程可以在每個字下方印拼音。台語與客語用教育部辭典逐詞查讀音，多音字由模型在辭典列出的讀音中挑選並標為不確定。辭典資料需自行下載，以環境變數指定：

- 台語：`CSA_TWBLG=/path/to/dict-twblg.json`（[g0v/moedict-data-twblg](https://github.com/g0v/moedict-data-twblg)），拼音為臺羅。
- 客語：`CSA_HAKKA=/path/to/dict-hakka.json`（[g0v/moedict-data-hakka](https://github.com/g0v/moedict-data-hakka)），拼音為客語拼音加調值。

台語與客語由歌詞用到的辭典詞彙分辨。沒有辭典時，要加 `--romanise` 或在回答中要求才會加拼音，此時讀音完全由模型判斷。

## 六、修改程式之後的回測

```bash
python -m pytest -q tests                                   # 關鍵行為，數秒
python dev/regress.py BASELINES JOB.json ... --update        # 修改前：記下目前的讀法（BASELINES 是 repo 之外的資料夾）
python dev/regress.py BASELINES JOB.json ...                 # 修改後：列出讀法改變的小節
python dev/ablate.py OUTDIR JOB.json ...                     # 逐條關閉規則，數每條規則改變幾個小節
CSA_SKIP_RULES=doubling,undot python pipeline/fuse.py JOB.json --out /tmp/without.json
```

`tests/` 檢查的是在程式畫出來的小節上必須成立的行為；`regress.py` 回答「這次修改在真實樂譜上改了哪些小節」，改變的小節仍要對照譜面看是變對還是變錯。`JOB.json` 是 `run.py` 留在輸出資料夾裡的 `job.json`，只要 `work/` 還在，重新融合一首約一到兩分鐘，不需要重跑讀譜引擎。

## 重整期間的比對工具

重整（把程式搬到新結構而不改變讀譜結果）以三個工具判定「結果有沒有變」。三者都不寫入樂譜的工作資料夾。

| 工具 | 用途 |
|---|---|
| `dev/snapshot.py make 基準資料夾 JOB.json ...` | 在每份樂譜的副本上重跑讀譜引擎之後的所有步驟（融合、打擊、聲部、提問、匯出、待檢視清單、歌詞），把寫出的每一個檔案存成可比對的形式（MIDI 展開成逐訊息的資料） |
| `dev/snapshot.py compare 舊 新` | 逐份、逐檔列出差異；融合結果另外報出有幾個譜表小節不同。完全相同時結束碼為 0 |
| `dev/model_tape.py record 帶子資料夾` | 架在流程與 Ollama 之間（流程加上 `--host http://127.0.0.1:11500`），把每一次問模型的完整請求與回答存下來 |
| `dev/model_tape.py replay 帶子資料夾` | 不需要模型，只從帶子回答；帶子上沒有的請求會被拒絕並記入 `misses.jsonl`，代表問題的文字、圖片或選項變了 |
| `dev/assign_cases.py 基準資料夾 OUT.json` | 從基準產生 `tests/data/assign_cases.json`：聲部判定的輸入（去掉音高與歌詞，只留數量與譜表名稱）與它的答案 |

規則：純結構性的修改必須讓 `snapshot.py compare` 對全部樂譜回報相同；有意改變讀譜結果的修改，以它列出的差異逐項對照譜面。兩份基準必須在同一台機器上產生，因為文字辨識的結果隨 tesseract 版本而異。基準與帶子含有樂譜衍生的內容，放在儲存庫之外。`snapshot.py` 目前不重跑需要模型的步驟（倚音確認、歌詞導讀、羅馬拼音、回答解讀）；這些步驟以帶子重放後再納入。
