# choral-score-assistant

從 PDF、掃描或拍照的合唱譜產生排練用素材：在原譜上標音名或唱名、歌詞下方的拼讀或 IPA、歌詞翻譯與表情提示，以及各聲部的練習 MIDI 與音檔。

這個 repository 的目標，是讓上述功能可以由本機的開源模型完成（目前以 Ollama 上的 `qwen3.8:27b-q4_K_M` 為對象），而不必依賴高能力的雲端模型。

## 現況

| 部分 | 狀態 |
| --- | --- |
| `skill/` | choral-score-annotator 3.0.1 的原始內容。一組由 LLM agent 逐一呼叫的 Python CLI 工具，在高能力雲端模型上可完成交付。 |
| 本地模型執行 | 尚未實作。以 agent 方式直接讓本地模型操作 `skill/` 的兩次嘗試都沒有完成交付，分析見 `docs/`。 |
| 重構 | 規劃中。方向是由程式控制流程，模型只負責局部的讀譜與語意判斷，見 `docs/refactor-requirements.zh-TW.md`。 |

## 目錄

- `skill/`：3.0.1 skill（`SKILL.md`、`scripts/`、`references/`、`tests/`）。歷史版本以 tag `skill-v2.3.0` 到 `skill-v3.0.1` 保存。
- `docs/refactor-requirements.zh-TW.md`：3.0.1 的問題、根因與重構方向。
- `docs/field-reports/`：不同模型實際執行 3.0.1 的報告。
- `requirements.txt`：`skill/scripts` 的 Python 依賴。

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
