# 在 Claude 的雲端工作階段執行（沒有本地模型時）

本地流程原本在自己的電腦上跑，需要判斷的步驟交給本地模型（Ollama 上的 Qwen）。在 Claude Code 的雲端工作階段裡沒有本地模型，這份文件說明如何讓「操作這個工作階段的 Claude」頂替它：讀譜、融合、匯出照常在容器裡執行，模型該回答的問題改寫進資料夾，由 Claude 看圖作答。

這份文件同時是給 Claude 的操作說明，照著做即可。

## 一、準備環境（每個新容器一次）

```bash
bash dev/cloud_setup.sh        # 安裝 Audiveris 5.11、homr 0.7.1 與流程需要的套件
source ~/csa-tools/env.sh      # 把 Audiveris 放進 PATH，並設定 CSA_HOMR
```

可以把第一行放進雲端環境的 setup script，之後每個新工作階段都會自動備好。需要的對外網路只有 GitHub 的 release 下載與 PyPI。第一次執行 homr 時它會自行下載模型檔。

## 二、啟動問答橋接

```bash
python pipeline/bridge.py serve OUT/ask --port 11434 &
```

流程向 `http://127.0.0.1:11434` 提出的每個問題，都會寫成 `OUT/ask/<編號>/`：`prompt.txt`（問題）、`schema.json`（答案格式）、`image-N.png`（要看的圖）。答案寫回去之前，流程會停在那一步等。

## 三、執行流程

```bash
python pipeline/run.py SCORE.pdf OUT --pages 3-12 --lang eng \
    --host http://127.0.0.1:11434 --model session > OUT/run.log 2>&1 &
```

`--lang` 是讀聲部名稱與歌詞草稿用的 tesseract 語言（英文 `eng`，漢字歌詞 `chi_tra`），不影響讀譜。不加 `--pages` 時會處理整份 PDF 並自動分曲。一次只跑一份樂譜：讀譜引擎已經用滿處理器，同時跑兩份會慢好幾倍。

流程會停兩種地方，要分清楚：

- **等橋接的答案**：`run.log` 停在某一步不動，`bridge.py pending` 有待答的問題。照第四節作答，流程自己會往下走。
- **等使用者確認**：`run.log` 印出「6b questions」與 `questions.md` 的內容後，流程以結束碼 3 離開。這不是錯誤。把 `OUT/out/questions.md`（聲部配置、不確定之處、設定值）給使用者看：
  - 使用者沒有要更正：同一道指令加 `--go` 再執行。
  - 使用者有更正或要改設定：同一道指令加 `--answer "使用者的原話"` 再執行。這一步會向橋接提一個問題（把回答轉成設定），然後依新的聲部重新融合，約一到兩分鐘，再顯示一次判讀並以結束碼 3 離開；確認後加 `--go`。如果使用者的話本身就是確認（例如「這樣沒錯」），設定裡會記下已確認，流程直接往下做，不必再加 `--go`。

結束碼 0 是全部完成，其他非零值才是失敗（`run.log` 最後一行會寫是哪一步）。

## 四、回答流程提出的問題

流程在背景執行時，反覆做下面的事，直到 `run.log` 顯示流程結束：

```bash
python pipeline/bridge.py pending OUT/ask                  # 列出等待中的問題
# 讀 prompt.txt，用看圖工具打開每張 image-N.png，依 schema.json 的格式把答案寫成 JSON 檔
python pipeline/bridge.py answer OUT/ask <編號> answer.json  # 交回答案（會檢查必填欄位）
```

問題有四種：兩個讀譜引擎對某一小節讀法不同時哪一個符合譜面（看圖選 A、B 或 NEITHER）、某一行歌詞寫了什麼（看圖讀字）、歌詞的語言、翻譯與解析、以及使用者的回答是什麼意思。每個問題都有時限（仲裁 15 分鐘、歌詞導讀 30 分鐘，其餘 10 到 15 分鐘），超過時限流程會把那一步記為失敗，所以流程執行期間每隔半分鐘左右就要看一次有沒有新問題。

作答原則：只根據圖上看得到的內容回答；看不清楚就選 NEITHER 或在答案裡標示不確定，不要猜。問過的問題會留在資料夾裡，重跑時不會再問。

讀歌詞行時：襯字（Woo、Ah、La）照印的寫；一行譜表下方印了漢字與拼音時，分別寫在 `lyrics` 與 `romanisation`；印了兩段歌詞時都寫在 `lyrics`，第一段在前；只有表情術語或沒有文字的行就回答沒有歌詞。這些答案用於歌詞導讀（`lyrics_guide.md`），目前不會回寫到逐音節的歌詞資料。

## 五、成果

`OUT/out/` 裡有各聲部的練習 MIDI 與 mp3、`report.md`（讀譜摘要與需要人工看的地方）、`review/`（證據不足的小節與截圖）、`lyrics_guide.md`（歌詞導讀草稿）以及印上音名的 PDF。交給使用者時，請一併說明 `report.md` 列出的不確定之處。

## 已知限制

- 雲端容器只有 CPU：十頁左右的樂譜，兩個讀譜引擎合計約 8 到 15 分鐘，融合約一到兩分鐘。
- 實測紀錄（Sonnet 與 Haiku 各跑一首九頁的樂譜）見 `development-log.zh-TW.md` 第五節。
- 台語、客語的字典資料因授權不隨程式庫散布；沒有設定 `CSA_TWBLG`、`CSA_HAKKA` 時，拼音由回答問題的模型直接判斷，可靠度較低。
- 樂譜與由樂譜產生的檔案請留在工作階段內，不要提交到程式庫。
