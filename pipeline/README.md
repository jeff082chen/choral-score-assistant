# pipeline

本地流程的程式。入口是 `run.py`，每個步驟對應的檔案列在它的開頭。

- 怎麼用：[`docs/usage.zh-TW.md`](../docs/usage.zh-TW.md)
- 每個步驟怎麼做、有哪些規則與限制：[`docs/features.zh-TW.md`](../docs/features.zh-TW.md)

| 檔案 | 作用 |
| --- | --- |
| `run.py` | 入口：依序執行各步驟，已完成的步驟會略過 |
| `segment.py` | 整份 PDF 切成各首曲子 |
| `readings.py`、`mxl.py` | 把兩個引擎的輸出放回影像上的譜表與小節 |
| `fuse.py` | 逐小節決定採用哪一個讀法 |
| `reread.py` | 有音超出小節的系統，裁下來讓 homr 單獨再讀一次；只用來補那一小節的音長 |
| `corrections.py` | 決定之後的修正：連結線、延長記號、8va、跨系統的聲部線 |
| `page_image.py` | 直接從頁面影像找記號（8va、延長記號、換行的連結線、叉形符頭） |
| `rules.py` | 所有規則的名稱與一句話說明，可逐條關閉 |
| `voices.py`、`percussion.py` | 找出並命名聲部；單線打擊譜 |
| `questions.py`、`answer.py`、`said.py` | 向使用者提問；把使用者的回答轉成設定，並核對轉出來的頁、系統、小節、聲部是不是使用者說的 |
| `was_is.py` | 一則回答改了哪些地方，每一處列出原本是什麼、改成什麼 |
| `grace_check.py` | 本地模型看圖確認 homr 讀到的倚音 |
| `export.py`、`gm.py` | MIDI 與音檔 |
| `review.py` | 列出證據不足的小節與截圖 |
| `lyrics.py`、`guide.py`、`lexicon.py`、`roman.py` | 歌詞、導讀（翻譯與解析）、辭典查音、拼音標注 |
| `annotate.py` | 把音名印在原譜上 |
| `bridge.py` | 沒有本地模型時，把模型的問題交給 Claude 工作階段回答 |
| `evaluate.py`、`evaluate_lyrics.py` | 與複核過的參考譜比較（只輸出計數） |
