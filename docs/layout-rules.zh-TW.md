# 決定或改變「這一行是什麼、誰唱」的規則（pipeline/voices.py）

照執行的次序。每一條都在 `pipeline/rules.py` 註冊，改了什麼記在 `work/decisions.json`（每次融合各一份）和 `voices.json` 的 `decisions`，step 是 voices。
欄位：`kind` 鍵盤或單行；`role` 人聲、鍵盤、樂器、不奏；`voices` 這一行的聲部；`piece_voices` 在這一行認定的全曲聲部。`before` 是空的，代表第一次分配。
使用者的回答在這些之後才套用，不在這張表裡。
「開發組」：2026-12-26 用 174 首已存的讀數重算，有作用的首數，原 121（137 首）／加 28（37 首）。都是「有改變或第一次分配」的首數，不是改對的首數。

| 規則 | 做什麼 | 欄位 | 以前有註冊 | 開發組 |
|---|---|---|---|---|
| keyboard-braced | 頁面上有大括號的兩行是鍵盤 | kind | 有 | 見該規則的紀錄 |
| keyboard-same-clefs | 譜號排列相同的系統已認出鍵盤，這裡照著認 | kind | 沒有 | 7／5 |
| keyboard-same-count | 這一頁文字讀得差時，照同行數的系統認鍵盤 | kind | 沒有 | 8／4 |
| keyboard-wordless | 最下兩行整首幾乎沒有歌詞，是鍵盤 | kind | 沒有 | 0／0 |
| illustration-aside | 又小又窄又沒有歌詞的系統是示例，不奏 | role | 沒有 | 見下 |
| one-staff-aside | 單獨一行的窄系統先不奏，並提問 | role | 沒有 | 見下 |
| roles-carried | 沒認到鍵盤時，照上一個同行數的系統 | role | 沒有 | 0／3 |
| percussion-clef | 打擊譜號是樂器 | role | 沒有 | 3／1 |
| role-by-place | 其餘照位置和歌詞第一次分人聲、樂器 | role | 沒有 | 137／37 |
| solo-told-apart | 幾個 Solo 是誰的；沒印字的行沿用上一個 Solo | voices | 沒有 | 3／1 |
| solo-numbered | 同一系統還有同名的獨唱，加號碼 | voices | 沒有 | 0／0 |
| instrument-named | 印著樂器名的行不是人聲 | role | 沒有 | 0／0 |
| stacked-names | 譜邊上下印兩個名稱（S／A），一列一列讀；每一列都是聲部名才用，而且多數系統的名稱不能蓋掉它 | voices | 新規則 | 6／3（讀到兩列的），改變名稱的見開發紀錄 |
| number-alone | 單獨出現的號碼拿掉（B1 變 B） | voices | 沒有 | 4／1 |
| name-by-layout | 照同行數系統的多數，補上或改掉譜邊的字 | voices | 沒有 | 79／27 |
| name-not-credible | 同名兩次或譜號不合的字不用 | voices | 沒有 | 13／3 |
| names-completed | 名稱最全的系統裡沒印名稱的行，補上名稱 | piece_voices | 沒有 | 25／8 |
| names-by-clef | 全曲沒印名稱，照譜號和位置命名；兩行合唱分成 S+A、T+B | piece_voices | 沒有 | 18／7 |
| name-without-number | 全曲有編號時，沒編號的名字不用 | voices | 沒有 | 2／0 |
| names-of-the-piece | 行數和全曲名單相同，照名單 | voices | 沒有 | 46／15 |
| names-in-order | 一部分行有名字，其餘照次序接 | voices | 沒有 | 8／0 |
| names-spread | 行數和名單不同，照譜號分配 | voices | 沒有 | 17／13 |

- illustration-aside、one-staff-aside：整個系統判為不奏時，融合就把它留在曲子之外（`fused.json` 的 `set_aside`）；它的紀錄在 `decisions.json` 各次融合裡，不在 `voices.json`。
- 同一系統每一行都印了名稱時，照印的用，沒有改變，所以沒有紀錄。
- 開發組 174 首沒有作用的三條（keyboard-wordless、solo-numbered、instrument-named）只在合成的例子裡測過；要不要刪，等保留組也量過再定。
