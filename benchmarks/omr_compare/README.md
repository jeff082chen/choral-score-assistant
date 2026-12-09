# 兩套 OMR 的交叉比對

`compare_omr.py` 以逐小節方式，把 Audiveris（已匯入 choral-score-annotator job 的讀數）與 [homr](https://github.com/liebharc/homr) 的讀數各自和一份複核過的參考 MusicXML 比較，並計算「兩套引擎讀數不同」作為「Audiveris 讀錯」旗標的召回率與精確率。

## 執行

```
# homr 需要 Python 3.11 或 3.12，建議裝在獨立的虛擬環境
uv venv -p 3.12 homr-venv && uv pip install -p homr-venv/bin/python 'homr[cpu]'
homr-venv/bin/homr --no-title work/pages/p-003.png        # 產生 p-003.musicxml，每頁一次

python compare_omr.py JOB.json REFERENCE.musicxml HOMR_DIR --map "P1=S,P2=A,P3=T,P4=Bar,P5=B" --pages 3-8
```

homr 在每個音符旁寫入影像座標，程式用這個座標把音符放進 job 的譜表與小節，所以不依賴 homr 自己的小節編號。小節與參考答案以索引對應，`--pages` 必須停在第一個未匯入的頁面之前。高八度或低八度譜號在各引擎的讀法不同，程式對每個（引擎，聲部）選一個八度位移。

## 限制

- 只比較單聲部的人聲小節，而且只涵蓋 Audiveris 匯入成功的頁面，也就是版面規則的頁面。
- 參考答案是由 Audiveris 的讀數經 Claude Opus 複核而來，對 Audiveris 有利；homr 與參考不同的小節可能有一部分是參考答案的錯。
- 輸出只有計數。頁面影像與各引擎的 MusicXML 含樂譜內容，不放進 repo。
- homr 的程式碼是 AGPL-3.0，本專案只把它當外部指令執行。

## 其他腳本

- `eval_homr_pages.py`：沒有 job 幾何資料的頁面（例如匯入被拒絕的頁面）只評估 homr，譜表與小節取自 homr 自己的輸出。
- `build_arbitration_items.py`：把兩套引擎讀數不同的小節做成二選一題目，交給 `../reading_probe/run_probe.py` 的 `arbitrate` 任務。
- `build_structure_items.py`：以系統為單位裁圖，題目是列出該系統由上到下的每一行譜表（譜號與種類），對應 `structure` 任務。
