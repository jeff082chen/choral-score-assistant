# 兩套 OMR 的交叉比對

比較 Audiveris 與 [homr](https://github.com/liebharc/homr) 兩套引擎的讀數，以及以兩者不同作為讀錯旗標的效果。

逐小節比對 Audiveris（取自舊 skill 匯入的 job）與 homr 的 `compare_omr.py`，以及據此出題的 `build_arbitration_items.py`，需要舊 skill 的 job 格式，已隨舊 skill 移除（2026-12-16）；題目早已建好，結果見開發紀錄，程式見 git 歷史（tag `skill-v3.0.1` 與移除前的提交）。

## homr

```
# homr 需要 Python 3.11 或 3.12，建議裝在獨立的虛擬環境
uv venv -p 3.12 homr-venv && uv pip install -p homr-venv/bin/python 'homr[cpu]'
homr-venv/bin/homr --no-title work/pages/p-003.png        # 產生 p-003.musicxml，每頁一次
```

## 限制

- 只比較單聲部的人聲小節，而且只涵蓋 Audiveris 匯入成功的頁面，也就是版面規則的頁面。
- 參考答案是由 Audiveris 的讀數經 Claude Opus 複核而來，對 Audiveris 有利；homr 與參考不同的小節可能有一部分是參考答案的錯。
- 輸出只有計數。頁面影像與各引擎的 MusicXML 含樂譜內容，不放進 repo。
- homr 的程式碼是 AGPL-3.0，本專案只把它當外部指令執行。

## 其他腳本

- `eval_homr_pages.py`：只評估 homr，譜表與小節取自 homr 自己的輸出（原本用於匯入被拒絕的頁面）。
- `build_structure_items.py`：以系統為單位裁圖，題目是列出該系統由上到下的每一行譜表（譜號與種類），對應 `structure` 任務。
