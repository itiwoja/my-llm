# 引き継ぎ：msi-pc で Qwen4-35B-A3B を 50 tok/s で動かす

thikpad のセッションから msi-pc のセッションへ移すときのメモ（2026-12-09）。

## 目標

msi-pc（RTX 4060 Laptop 8GB / DDR5-5200 64GB / i7-13620H）で、コミュニティ改良版の Qwen4-35B-A3B を **1 本の生成で 50 tok/s** 出す。教師データ生成に使う。

## 今の状態

- llama.cpp は **Windows ネイティブ**の `C:\llm\bin\llama-server.exe`（b13084、CUDA 12.4 版）。WSL は `.wslconfig` で RAM 24GB に制限されていて 32GB のモデルが載らないため、Windows 側で動かす。
- 起動は `C:\llm\serve.ps1`（タスク `llm-serve`）。追加引数は `C:\llm\extra.txt` に書く。ポート 8080。Windows ファイアウォールで外から 8080 は届かない（WSL からは Windows ホスト IP か localhost の転送で届くか要確認）。
- `C:\llm\models\` にあるもの:
  - `Qwen4-35B-A3B-UD-IQ4_XS-0000{1,2}-of-00002.gguf`（unsloth 素の版）
  - `Qwen4-35B-A3B-JP-UD-IQ4_XS-0000{1,2}-of-00002.gguf`（**Aikimi/Qwen4-35B-A3B-JP-GGUF**。日本語の出力段を調整、日本語 PPL -12.8%。Apache 2.0）
  - `Qwen4-35B-A3B-UD-IQ4_XS-JA-NoZhLeak-*`（**mattyatea**。LM Head の中国語・ハングル行をゼロ化。ダウンロード途中だった。`top_k<=40` か `min_p>=0.01` 必須）
  - 2 番目のファイル（Engram／n-gram 表、11.5GB）は 3 つとも同一（sha256 419b9385…）なので、ハードリンクで共有している。
  - `mtp-Qwen4-35B-A3B-Q4_K.gguf`（MTP。12/7 の更新前の版の可能性あり）、`Qwen4-35B-A3B-Japanese-Fix-LoRA.gguf`（OS-Software の日本語修正 LoRA）
- ダウンロードはタスク `llm-dl2`（`C:\llm\dl2.ps1`、ログ `C:\llm\dl2.log`）。

## 計測済み（素の版＋日本語修正 LoRA、`--fit` 任せ、`-c 16384 -np 4`）

| 条件 | 速度 |
|---|---|
| 1 本 | 26 tok/s |
| 4 並列の合計 | 34 tok/s |
| MTP（draft-mtp、n-max 既定/2） | 17〜26 tok/s（受理率 18〜50%。LoRA と相性が悪い可能性） |
| 中国語・ハングル混入 | 5/20（LoRA ありでも残る） |

比較: ikki-server の Qwen3-Swallow-8B は 4 並列合計 50 tok/s、混入 0/20。

## 50 tok/s に向けて試すこと（候補）

1. LoRA を外す（`--lora` は毎トークンの計算が増える。改良版 GGUF は LoRA 不要）。
2. 配置を手で詰める：`-ngl 99 -ot "per_layer_token_embd=CPU"`（Aikimi 推奨）＋ `--n-cpu-moe N` で GPU に載る層を最大化。`--fit` のログで何が CPU に行ったか確認。
3. スレッド：i7-13620H は P コア 6。`-t 6` と P コアへの固定。
4. MTP を 12/7 更新版に差し替えて再計測（素の版／LoRA なしで）。
5. 量子化を小さく：ISTA-DASLab の GSQ-RCO IQ3_XXS（品質 100.2%、本体 15.5GB）や Cold-ServeLabs の Ungarbled-v2 GSQ-RCO（日本語の混入対策込み）。エキスパートが小さいほど RAM 帯域の律速が軽くなる。
6. 別エンジン：Strata（Windows 版あり、6GB GPU から動く、OpenAI 互換 API、MIT）。NInfer-all。Basalt は Blackwell 専用なので不可。

## 計測の道具

- `scripts/teacher_probe.py --url <url> --name <名前>`：4 型 × 5 問を生成させ、速度・JSON 成功・中国語混入を出す。結果は `out/teacher_probe/`。
- 1 本の速度は `/v1/chat/completions` の応答の `timings.predicted_per_second`。

## 方針（README にも記載）

- 教師には Wiktionary の実際の項目を渡し、質問と回答だけを作らせる（モデルに語釈を作らせない）。
- ikki-server（2060 SUPER）は Swallow-8B を常駐（docker のコンテナ `teacher`、ポート 8080）。
