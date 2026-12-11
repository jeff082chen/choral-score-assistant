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

`--lang` 是歌詞文字辨識用的 tesseract 語言（英文 `eng`，中文歌詞 `chi_tra`）。不加 `--pages` 時會處理整份 PDF 並自動分曲。

流程第一次會在「6b questions」停下並以結束碼 3 離開：`OUT/out/questions.md` 列出它讀到的聲部配置與不確定之處。把內容給使用者看，取得回答後用同一道指令加上 `--answer "使用者的原話"` 再跑一次（這一步會向橋接提一個問題，把回答轉成設定），最後加 `--go` 繼續。使用者沒有要更正時，直接加 `--go`。

## 四、回答流程提出的問題

流程在背景執行時，反覆做下面的事，直到 `run.log` 顯示流程結束：

```bash
python pipeline/bridge.py pending OUT/ask                  # 列出等待中的問題
# 讀 prompt.txt，用看圖工具打開每張 image-N.png，依 schema.json 的格式把答案寫成 JSON 檔
python pipeline/bridge.py answer OUT/ask <編號> answer.json  # 交回答案（會檢查必填欄位）
```

問題有四種：兩個讀譜引擎對某一小節讀法不同時哪一個符合譜面（看圖選 A、B 或 NEITHER）、某一行歌詞寫了什麼（看圖讀字）、歌詞的語言、翻譯與解析、以及使用者的回答是什麼意思。每個問題都有時限（仲裁 15 分鐘、歌詞導讀 30 分鐘，其餘 10 到 15 分鐘），超過時限流程會把那一步記為失敗，所以流程執行期間每隔半分鐘左右就要看一次有沒有新問題。

作答原則：只根據圖上看得到的內容回答；看不清楚就選 NEITHER 或在答案裡標示不確定，不要猜。問過的問題會留在資料夾裡，重跑時不會再問。

## 五、成果

`OUT/out/` 裡有各聲部的練習 MIDI 與 mp3、`report.md`（讀譜摘要與需要人工看的地方）、`review/`（證據不足的小節與截圖）、`lyrics_guide.md`（歌詞導讀草稿）以及印上音名的 PDF。交給使用者時，請一併說明 `report.md` 列出的不確定之處。

## 已知限制

- 雲端容器只有 CPU：十頁左右的樂譜，兩個讀譜引擎合計約 8 到 15 分鐘。
- 台語、客語的字典資料因授權不隨程式庫散布；沒有設定 `CSA_TWBLG`、`CSA_HAKKA` 時，拼音由回答問題的模型直接判斷，可靠度較低。
- 樂譜與由樂譜產生的檔案請留在工作階段內，不要提交到程式庫。
