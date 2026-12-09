"""教師モデル候補の比較用：評価セットの型ごとに問題を作らせ、速度と出力を記録する。

使い方: uv run scripts/teacher_probe.py --url http://ikki-server:8080 --name qwen3.5-9b
出力: out/teacher_probe/<name>.jsonl と、標準出力に速度の要約。
"""
# /// script
# dependencies = ["httpx"]
# ///
import argparse
import asyncio
import json
import re
import time
from pathlib import Path

import httpx

TYPES = {
    "意味": "日常会話で使うがやや難しい日本語の語を1つ選び、その意味を尋ねる口語の質問を作る。",
    "逆引き": "ある語を思い出せない人が、その語の意味や場面を口語であいまいに説明して語を尋ねる質問を作る。",
    "誤用・使い分け": "よく誤用される語、または紛らわしい2語の使い分けについて、口語で尋ねる質問を作る。",
    "言い換え・敬語": "職場や目上の人との会話で、ある言い回しが適切か・どう言い換えるべきかを口語で尋ねる質問を作る。",
}

PROMPT = """あなたは日本語の国語辞典アプリの評価データを作る担当です。
{task}
次の JSON だけを出力してください（説明文は不要）。
{{"question": "利用者の質問（口語・話し言葉）", "headword": "答えとなる見出し語", "evidence": "辞書の語釈として妥当な根拠文（2〜3文）", "answer": "根拠に基づく結論ファーストの回答（50〜80文字）"}}
例と重複しない語を選ぶこと。今回は {i} 件目なので、ありふれた語を避けて変化をつけること。"""


# 簡体字の代表例・中国語の機能語・ハングル（大雑把な検出）
LEAK = re.compile(r"[为这时们说发过实题么呢吗种让还个对进业经]|什么|而不是|而没有|不好的|受到的|就是说|[\uac00-\ud7af]")

SCHEMA = {
    "type": "object",
    "properties": {k: {"type": "string"} for k in ["question", "headword", "evidence", "answer"]},
    "required": ["question", "headword", "evidence", "answer"],
}


async def one(client, url, typ, task, i):
    body = {
        "messages": [{"role": "user", "content": PROMPT.format(task=task, i=i)}],
        "temperature": 0.9,
        "max_tokens": 512,
        "chat_template_kwargs": {"enable_thinking": False},
        "response_format": {"type": "json_schema", "json_schema": {"schema": SCHEMA}},
    }
    t = time.time()
    r = await client.post(f"{url}/v1/chat/completions", json=body, timeout=600)
    r.raise_for_status()
    j = r.json()
    return {
        "type": typ,
        "i": i,
        "sec": round(time.time() - t, 2),
        "completion_tokens": j["usage"]["completion_tokens"],
        "text": j["choices"][0]["message"]["content"],
    }


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://ikki-server:8080")
    ap.add_argument("--name", required=True)
    ap.add_argument("--per-type", type=int, default=5)
    a = ap.parse_args()
    out = Path("out/teacher_probe")
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    async with httpx.AsyncClient() as client:
        jobs = [one(client, a.url, typ, task, i) for typ, task in TYPES.items() for i in range(1, a.per_type + 1)]
        res = await asyncio.gather(*jobs)
    wall = time.time() - t0
    toks = sum(r["completion_tokens"] for r in res)
    ok = 0
    with open(out / f"{a.name}.jsonl", "w") as f:
        for r in res:
            try:
                s = r["text"].strip().removeprefix("```json").removesuffix("```").strip()
                r["parsed"] = json.loads(s)
                ok += 1
            except Exception:
                r["parsed"] = None
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    leak = sum(bool(LEAK.search(r["text"])) for r in res)
    print(
        f"{a.name}: {len(res)}件 {wall:.0f}秒 生成{toks}トークン 合計{toks / wall:.1f} tok/s "
        f"JSON成功 {ok}/{len(res)} 中国語・ハングル混入 {leak}/{len(res)}"
    )


asyncio.run(main())
