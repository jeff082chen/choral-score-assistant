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

題目由 `build_items.py` 從一個已完成 OMR 匯入的 job 與一份校對過的 MusicXML 產生：

```bash
python3 benchmarks/reading_probe/build_items.py JOB/job.json REFERENCE.musicxml OUT_DIR \
    --map "P1=S,P2=A,P3=T,P4=Bar,P5=B" --n 500
```

job 的 `score.json` 只提供譜表位置與小節邊界，音符內容不會被用來當答案。小節以索引對應，所以 job 必須從第一小節起連續匯入。同一譜表上有多個 voice 的小節，以及含有不支援時值（例如 64 分音符）的小節會被略過；裝飾音不列入答案。`--pages 3-8` 可以只取連續匯入的頁面，`--notes-only` 會略過整小節休止。程式結束時會印出逐頁的對齊檢查：OMR 讀到的音名字母與參考答案相同的小節比例，某一頁接近 0 就表示小節沒有對上。

題目目錄含有樂譜裁圖與轉錄內容，受原譜著作權限制，不要提交到這個 repository（`.gitignore` 已排除 `items*/` 與 `results*.jsonl`）。

`build_items.py` 的 `--scale 2 --vmargin 3.5 --max-side 2800` 會產生放大的小節圖，用來檢查影像解析度對結果的影響。

單一音符的題目由 `build_note_items.py` 產生，參數相同。它只取 OMR 讀法與參考答案完全一致的小節，因為只有這樣才能確定 OMR 的符頭框對應到哪一個參考音；和弦不取。對這種題目，`run_probe.py` 會自動改跑 `position` 任務。

`--num-predict 1500` 為每個請求設輸出上限。關閉 thinking 時建議加上，實測曾有一題進入重複輸出的迴圈，耗時 13 分鐘。

## 解讀結果時的限制

- 參考答案是校對過的轉錄，不是獨立驗證的真值。模型與參考答案不同時，多數情況是模型錯，但不保證。
- `transcribe` 的音高與節奏以小節內的位置逐一比對，多讀或漏讀一個事件會連帶影響後面的事件，所以事件數正確率要一起看。
- 題目只含單一 voice 的小節。同一譜表上的兩個 voice、鋼琴大譜表都還沒有測。
- 埋入的錯誤是人工合成的，分布與 OMR 的真實錯誤不同。真實 OMR 錯誤集中在和弦、臨時記號與連結線。
- 單次執行、temperature 0；沒有重複執行，所以沒有變異度的估計。
