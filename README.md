# choral-score-assistant

從 PDF、掃描或拍照的合唱譜產生排練用素材：各聲部的練習 MIDI 與音檔（含鋼琴與其他樂器）、印在原譜上的音名或唱名、漢字歌詞下方的拼音，以及附在最後的歌詞翻譯與解析。

整條流程在自己的電腦上以開源工具執行。讀譜由兩個 OMR 引擎（Audiveris 與 homr）各讀一次，再由程式依樂理與版面規則逐小節融合；規則決定不了的小節才交給本地的視覺模型（Ollama 上的 `qwen3.8:27b-q4_K_M`）看圖二選一。沒有本地模型時，也可以在 Claude Code 的雲端工作階段執行，由該工作階段的 Claude 頂替模型作答。

```bash
python pipeline/run.py SCORE.pdf OUT_DIR
```

## 文件

| 文件 | 內容 |
| --- | --- |
| [`docs/usage.zh-TW.md`](docs/usage.zh-TW.md) | 安裝、指令、流程中的提問與回答、設定、輸出檔案 |
| [`docs/features.zh-TW.md`](docs/features.zh-TW.md) | 各項功能的做法、融合規則一覽、已知限制 |
| [`docs/cloud-session.zh-TW.md`](docs/cloud-session.zh-TW.md) | 在 Claude 雲端工作階段執行（由 Claude 頂替本地模型） |
| [`docs/development-log.zh-TW.md`](docs/development-log.zh-TW.md) | 開發紀錄：驗收結果、消融實驗、移除的規則、不同模型的實測 |
| [`docs/definition-of-done.zh-TW.md`](docs/definition-of-done.zh-TW.md) | 完成的定義與 2026-12-11 的階段性標準 |
| [`docs/architecture-constraints.zh-TW.md`](docs/architecture-constraints.zh-TW.md) | 專案擁有者訂的長期架構限制 |
| `docs/history/` | 已被取代的文件：3.0.1 skill 的問題分析、各模型執行 3.0.1 的報告、2026-12-10 的舊驗證結果 |

## 現況（2026-12-11）

以六首樂譜（英文與漢字歌詞，無伴奏與含鋼琴伴奏）由 Opus 對照譜面逐系統檢視，單位是單一譜表的一個小節，音高、時值、連結線、延長記號任一有錯就算錯：

| 範圍 | 錯誤率 | 說明 |
| --- | --- | --- |
| 人聲 | 約 1%（13/1370） | 大約一百個小節錯一個 |
| 鋼琴 | 2.7% 以上（15/558） | 是下限：鋼琴小節的檢視不如人聲完整 |

這組數字是在同一批樂譜上邊修邊量的，不是未見過樂譜上的估計；量法與限制見開發紀錄。仍未解決的項目：裝飾音多半讀不到、小節內漏讀的連結線、換行處弧度很小的連結線、力度與演奏記號、漸變速度、D.S.、D.C.、Coda 等跳躍。

## 目錄

- `pipeline/`：本地流程。`run.py` 是入口，步驟列在它的開頭。
- `skill/`：前身 choral-score-annotator 3.0.1（由 Claude 逐步操作的 skill）。`pipeline/` 沿用其中 `scripts/` 的頁面影像、五線譜定位與 OMR 呼叫；歷史版本以 tag `skill-v2.3.0` 到 `skill-v3.0.1` 保存。
- `tests/`：流程的關鍵行為測試（全部使用程式產生的小節與圖形，不含任何樂譜）。
- `dev/`：開發工具。`ablate.py` 量每條規則的作用，`regress.py` 比對修改前後在自己樂譜上的讀法，`cloud_setup.sh` 準備雲端環境。
- `benchmarks/`：評估本地模型讀譜能力與比較 OMR 引擎時用的工具（題目與結果含樂譜內容，不在 repo 內）。

## 測試

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q tests            # 流程的關鍵行為，數秒
python -m pytest -q skill/tests      # 沿用的 skill 腳本，需要 poppler
```

修改融合規則後，先跑 `tests`，再用 `dev/regress.py` 看自己手上的樂譜有哪些小節的讀法變了（見使用說明）。

## 樂譜與著作權

不要把樂譜 PDF、頁面影像，或由受著作權保護的樂譜衍生的 MusicXML、MIDI、音檔、標註 PDF 與比對基準提交到這個 repository。`.gitignore` 已排除 `work/`、`out/`、`scores/` 與常見的輸出格式。台語與客語的教育部辭典資料採「姓名標示─禁止改作」授權，不隨本專案散布。

## 授權

尚未選定授權條款。在加入 LICENSE 之前，本 repository 的內容保留所有權利。
