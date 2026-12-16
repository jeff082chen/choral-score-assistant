# 讀譜能力探測（reading probe）

量測一個本地視覺模型讀「單一聲部、單一小節」的準確率與耗時。它回答的問題是：在重構後的系統裡，模型能承擔多少校對工作、任務該切多細。

每個請求都是全新的 context，只包含一張小節裁圖、程式已知的譜號、調號、拍號，以及固定的回答格式（JSON schema）。這就是重構後打算交給模型的任務形狀。

## 三種任務

| 任務 | 輸入 | 輸出 | 對應的系統用途 |
| --- | --- | --- | --- |
| `transcribe` | 小節圖 | 該小節所有音符與休止符（音高、時值、附點、三連音、連結線） | 由模型重建小節內容 |
| `position` | 單一符頭的放大圖，目標以紅色箭頭標示 | 符頭位於第幾線或第幾間（由最下線起算的階數） | 純視覺定位，音名由程式依譜號換算 |
| `verify` | 小節圖加一份候選讀法 | MATCH、MISMATCH 或 UNSURE，以及錯誤位置與類型 | 由模型判斷 OMR 結果對不對 |

`verify` 的候選有一半是參考答案本身，另一半是在參考答案上埋入一個錯誤（音高差一階、臨時記號、時值、少一個音、連結線）。每一題埋不埋、埋什麼，由題目 ID 決定，所以不同模型與不同設定看到的是同一組題目。全部回答 MATCH 的得分是 50%。

## 執行

需要 Ollama 在本機執行。`run_probe.py` 與 `report.py` 只用 Python 標準函式庫。

```bash
python3 benchmarks/reading_probe/run_probe.py PATH/TO/items_m1 \
    --model qwen3.8:27b-q4_K_M --tasks transcribe,verify --think false,low --limit 40
python3 benchmarks/reading_probe/report.py PATH/TO/items_m1/results.jsonl > report.md
```

- `--limit 40` 會跑 40 題 × 2 種任務 × 2 個 thinking 等級，共 160 個請求。
- 結果逐筆寫入 `results.jsonl`。中斷後重跑同一個指令會跳過已完成的請求。
- `--think` 接受 `false`、`low`、`medium`、`xhigh`（依模型而定）或 `default`（不送這個參數）。
- 第一個請求如果連線失敗或被 Ollama 拒絕，程式會直接停止並印出原因。

## 建立題目

題目原由 `build_items.py`（整小節）與 `build_note_items.py`（單一音符，對應 `position` 任務）從舊 skill 匯入 OMR 的 job 與一份校對過的 MusicXML 產生。兩者需要舊 skill 的 job 格式，已隨舊 skill 移除（2026-12-16）；題目早已建好，程式見 git 歷史。新的題目由 `../suite/build_from_job.py` 從本地流程的輸出產生。

題目目錄含有樂譜裁圖與轉錄內容，受原譜著作權限制，不要提交到這個 repository（`.gitignore` 已排除 `items*/` 與 `results*.jsonl`）。

`--num-predict 1500` 為每個請求設輸出上限。關閉 thinking 時建議加上，實測曾有一題進入重複輸出的迴圈，耗時 13 分鐘。

## 解讀結果時的限制

- 參考答案是校對過的轉錄，不是獨立驗證的真值。模型與參考答案不同時，多數情況是模型錯，但不保證。
- `transcribe` 的音高與節奏以小節內的位置逐一比對，多讀或漏讀一個事件會連帶影響後面的事件，所以事件數正確率要一起看。
- 題目只含單一 voice 的小節。同一譜表上的兩個 voice、鋼琴大譜表都還沒有測。
- 埋入的錯誤是人工合成的，分布與 OMR 的真實錯誤不同。真實 OMR 錯誤集中在和弦、臨時記號與連結線。
- 單次執行、temperature 0；沒有重複執行，所以沒有變異度的估計。
