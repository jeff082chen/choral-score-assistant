# choral-score-assistant

從 PDF、掃描或拍照的合唱譜產生排練用素材：在原譜上標音名或唱名、歌詞下方的拼讀或 IPA、歌詞翻譯與表情提示，以及各聲部的練習 MIDI 與音檔。

這個 repository 的目標，是讓上述功能可以由本機的開源模型完成（目前以 Ollama 上的 `qwen3.8:27b-q4_K_M` 為對象），而不必依賴高能力的雲端模型。

## 現況

| 部分 | 狀態 |
| --- | --- |
| `pipeline/` | 由程式控制的本地流程：`python pipeline/run.py SCORE.pdf OUT_DIR` 從 PDF 做到各聲部的練習 MIDI、音檔、標了音名的 PDF 與歌詞導讀。讀譜用 Audiveris 與 homr 兩個引擎，逐小節依規則融合；規則決定不了的小節才交給本地模型（Ollama 上的 `qwen3.8:27b-q4_K_M`），沒有好證據的小節列在 `out/review`。步驟說明在 `pipeline/run.py` 開頭。 |
| `skill/` | choral-score-annotator 3.0.1 的原始內容。`pipeline/` 沿用其中的 `scripts/`（頁面影像、五線譜定位、OMR 呼叫）。 |
| 正確率 | 尚未達到完成定義（`docs/definition-of-done.zh-TW.md`）。已知缺口：8va 記號、裝飾音、力度、小節內換譜號、部分延長記號。量測紀錄見 `docs/results-2026-12-10.zh-TW.md`。 |

### 歌詞的語言與拼音

漢字歌詞而譜上沒有印拼音時，流程可以在每個字下方印上拼音。台語與客語用教育部辭典逐詞查讀音，多音字交給本地模型在辭典列出的讀音中挑選，並標為不確定。辭典資料採「姓名標示─禁止改作」授權，不隨本專案散布，需自行下載並以環境變數指定：

- 台語：`CSA_TWBLG=/path/to/dict-twblg.json`（[g0v/moedict-data-twblg](https://github.com/g0v/moedict-data-twblg)），拼音為臺羅。
- 客語：`CSA_HAKKA=/path/to/dict-hakka.json`（[g0v/moedict-data-hakka](https://github.com/g0v/moedict-data-hakka)），拼音為客語拼音加調值，預設四縣腔，可改海陸、大埔、饒平、詔安、南四縣。

台語與客語由歌詞用到的辭典詞彙判斷（本地模型常把客語認成台語）。譜上印了拼音的行一律照譜，不另外加。語言、客語腔調、是否加拼音、音名樣式與速度，都列在流程一開始的 `out/questions.md`，可以在 `--answer "歌詞是客語，用海陸腔"` 這樣的回答裡直接更改，或寫在 `answers.json` 的 `settings`。

流程在預設情況下會先顯示它對聲部與樂器的判讀（`out/questions.md`）並停下，以 `--answer "…"` 用自己的話回答或加 `--go` 後繼續。叉形符頭（唸白、拍手、打擊）的小節由影像判定，自動以打擊音色輸出，不需要另外指定。

## 目錄

- `pipeline/`：本地流程（`run.py` 為入口，`fuse.py` 融合兩個引擎的讀譜，`voices.py` 找出聲部，`export.py` 輸出 MIDI 與音檔）。
- `skill/`：3.0.1 skill（`SKILL.md`、`scripts/`、`references/`、`tests/`）。歷史版本以 tag `skill-v2.3.0` 到 `skill-v3.0.1` 保存。
- `docs/definition-of-done.zh-TW.md`：完成定義。`docs/roadmap.zh-TW.md`：進度。
- `docs/refactor-requirements.zh-TW.md`：3.0.1 的問題、根因與重構方向。
- `docs/field-reports/`：不同模型實際執行 3.0.1 的報告。
- `requirements.txt`：Python 依賴。

## 執行測試

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q skill/tests
```

需要系統套件 poppler（`pdftoppm`）。2026-12-09 在 Python 3.13 上的結果是 348 passed、5 skipped；被略過的 5 項需要 MuseScore 4。OMR 需要另外安裝 Audiveris，音檔需要 fluidsynth 與 ffmpeg，可用 `python skill/scripts/doctor.py` 檢查。

## 樂譜與著作權

不要把樂譜 PDF、頁面影像，或由受著作權保護的樂譜衍生的 MusicXML、MIDI、音檔與標註 PDF 提交到這個 repository。`.gitignore` 已排除 `work/`、`out/`、`scores/` 與常見的輸出格式；測試只使用 `skill/assets/fixtures` 與 `skill/tests/fixtures` 內的合成樂譜。

## 授權

尚未選定授權條款。在加入 LICENSE 之前，本 repository 的內容保留所有權利。
