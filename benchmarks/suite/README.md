# 統一的模型比較

同一份題目、同一組提示、同一套評分，比較不同本地模型在受限任務上的表現。對應 [`docs/architecture-constraints.zh-TW.md`](../../docs/architecture-constraints.zh-TW.md) 第八節。

```
python benchmarks/suite/build_from_job.py JOB_DIR REFERENCE.musicxml SUITE --name m5 --map "S=Soprano,A=Alto,..."
python benchmarks/suite/run_suite.py SUITE --models qwen3.8:27b-q4_K_M,openbmb/minicpm-v4.7:35b-a3b-q4_K_M --think false,low
python benchmarks/suite/summary.py SUITE > summary.md
```

## 任務

| 任務 | 題目 | 正確的定義 | 題目來源 |
|---|---|---|---|
| arbitrate（OMR 仲裁） | 一個小節的圖與兩份讀數，選 A、B 或 NEITHER | 與參考譜相符的選項 | `build_from_job.py`：流程中兩套引擎不一致的每個單聲部小節，裁切方式與流程實際呼叫模型時相同 |
| structure（聲部配置辨認） | 一個系統的圖，由上到下列出每行譜表的譜號與種類 | 種類全對且人聲譜表的譜號全對 | `../omr_compare/build_structure_items.py` |
| transcribe（局部轉錄） | 一個小節的圖，寫出所有事件 | 整個小節每個事件都對 | `build_from_job.py` 抽樣的小節 |
| verify（錯誤檢測） | 一個小節的圖與一份讀數，一半是參考譜、一半植入一個錯誤 | 判定與實際相符 | 同上 |

| lyrics（歌詞讀取） | 一行人聲譜表與其下方文字的圖，依序寫出所唱的音節 | 整行音節序列全對；另有逐音節的讀對比例 | `build_from_job.py`，參考譜有歌詞時才產生。`baseline_lyrics.py` 把規則式讀法（文字帶加 tesseract）當成另一個「模型」寫進結果，用同一套定義評分 |

音樂語意理解（速度術語、表情、反覆結構）目前沒有題組：手上的參考譜沒有標這些資訊，沒有可評分的答案。需要先有人工標註的資料。

## 記錄的指標

準確率、不確定回報（NEITHER、UNSURE 的使用率，以及該回報時是否回報）、結構化輸出合規率（回答是否為符合 schema 的 JSON）、失敗數、每題時間、輸出 token 數，以及模型載入後的記憶體用量（由 Ollama `/api/ps` 讀取）。

每一題是一次無狀態的請求，沒有歷史內容。題目與結果含樂譜內容，不放進 repo。

## 限制

- 參考譜是複核過的轉錄，不是獨立的標準答案。
- 題目來自少數幾份樂譜，小題組的百分比每一題就差好幾個百分點，要連同計數一起看。
- 仲裁題只涵蓋兩套引擎不一致的小節，結果不能推論到兩套一致的小節。
