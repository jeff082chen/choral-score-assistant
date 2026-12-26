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
| name-printed | 照印的名稱，沒有規則改過；只記錄來源和原文 | voices | 新紀錄 | 見下 |
| names-of-the-piece | 行數和全曲名單相同，照名單 | voices | 沒有 | 46／15 |
| names-in-order | 一部分行有名字，其餘照次序接 | voices | 沒有 | 8／0 |
| names-spread | 行數和名單不同，照譜號分配 | voices | 沒有 | 17／13 |

- illustration-aside、one-staff-aside：整個系統判為不奏時，融合就把它留在曲子之外（`fused.json` 的 `set_aside`）；它的紀錄在 `decisions.json` 各次融合裡，不在 `voices.json`。
- 名稱照印的用、沒有任何規則改過時，記一筆 name-printed，`read` 是讀到的原文。所以每一行人聲至少有一筆紀錄說明名稱從哪裡來。
- keyboard-wordless、instrument-named、solo-numbered、name-without-number 四條，兩組 232 首沒有作用，或被後面的規則蓋住，未經真譜驗證。關掉之後更糟，而且沒有提示，所以留著；真的由它決定時會出一題，寫明做了什麼、為什麼，不回答就照做（voices.untried）。關掉後的行為（合成的例子，tests/test_rules_never_tried.py）：
  - keyboard-wordless：鋼琴的兩行變成多出來的兩個聲部（A、B'）。
  - instrument-named：長笛的行變成人聲，分到 A。
  - solo-numbered：兩行獨唱同名，聲部名單少一個。
  - name-without-number：S1、S2 之外多出一個 S，那個系統的 S1、S2 都沒有音。
- 一行人聲最後的名稱由哪一條給（開發組 174 首已存的讀數，沒有使用者回答時，共 12,220 行，每一行都有紀錄）：name-printed 5,912 行（147 份）、name-by-layout 3,446（103）、names-of-the-piece 1,867（58）、names-spread 826（31）、stacked-names 90（6）、names-in-order 42（8）、solo-told-apart 29（4）、number-alone 8（2）。
- 紀錄記的是第一條成立的規則。同一行可能還有別條也成立，所以關掉紀錄寫的那一條，不保證結果改變：033 第 2 頁第 1 個系統兩條都成立，關掉 illustration-aside，改由 one-staff-aside 留在曲外，並記自己的名字。

## 把規則各關一次的結果（2026-12-26，開發組 174 首的已存讀數）

單位是行，括號是份。「有作用」是規則改了值的行；「關掉後改變」是關掉它以後聲部或角色不同的行。

| 規則 | 有作用 | 關掉後改變 | 其中原本作用的 | 其他行，和經由哪裡 |
|---|---|---|---|---|
| name-by-layout | 3621（106） | 174（13） | 128 | 46：全曲名單取自名稱最多的系統，那個系統的名稱變了 |
| name-not-credible | 249（16） | 306（15） | 194 | 112：同上，182 為主 |
| percussion-clef | 52（4） | 75（4） | 52 | 23：打擊樂行變人聲，名單多一個聲部，同名的加號碼 |
| keyboard-same-count | 48（12） | 12（6） | 12 | 0 |
| keyboard-same-clefs | 44（12） | 74（2） | 4 | 70（142、207）：多出沒有名字的人聲，名單變長，整首跟著改 |
| number-alone | 31（5） | 87（3） | 22 | 65：讀錯的號碼留著，名單變成有號碼的 |
| solo-told-apart | 29（4） | 30（4） | 29 | 1：合用一行的跟著改 |
| roles-carried | 12（3） | 7（3） | 7 | 0 |
| name-without-number | 11（2） | 0 | 0 | 0：names-of-the-piece 給了相同的名字 |
| keyboard-wordless | 0 | 0 | – | – |

- 每一條都一樣：它沒有作用過的份，關掉都不變。
- 有作用而關掉沒差的行，是後面的規則給了同樣的結果。
- illustration-aside、one-staff-aside 另外整首重跑（033、058、111、124）：關掉紀錄寫的那一條，系統回到曲子裡，或由另一條也成立的規則接手。keyboard-braced 在讀譜的階段，不在這張表。
- 這是開發組的數字，只說明規則管到多少，不說明管得對不對。

## name-not-credible 擋掉的名稱，頁面上是什麼（2026-12-26，開發組 140 個系統、15 份）

單位是系統，括號是份。頁面先抄再比。

| 判不可信的理由 | 原 121 | 加 28 |
|---|---|---|
| 同一個聲部在一個系統出現兩次 | 70（6） | 2（1） |
| 那個譜號不寫這個聲部 | 65（8） | 3（2） |

出現兩次的 72 個系統：

| 頁面上 | 系統（份） |
|---|---|
| 真的印了兩次 | 10（2）：011 印「S S A T B」8 個，182 是雙合唱 2 個；各只有第一個系統印了名稱 |
| 印的有號碼，號碼沒讀到 | 12（2）：039、051 |
| 讀錯，或那裡沒印名稱 | 50（3）：009、031、047 |

- 出現兩次的這 72 個系統，最後給錯聲部的只有 182（雙合唱的兩組名稱都不用，給了 H1、H2 這種）。規則不動；雙合唱另外處理。
