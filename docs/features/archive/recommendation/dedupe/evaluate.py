"""用人工標註（labels.csv）評分去重規則。在專案根目錄執行：uv run python docs/features/archive/recommendation/dedupe/evaluate.py

依抽樣比例加權，範圍只限 pairs.json 的 954 組疑似重複；「不確定」不計分。
第 1 輪用來訂第 1 版規則、第 2 輪用來訂第 2 版，所以只有「第 1 版 × 第 2 輪」和「第 2 版 × 第 3 輪」是沒看過題目的成績。
"""

import csv, sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE)]
import rules_v1
import rules_v2


def score(rows, same):
    size = Counter(r["分層"] for r in rows)
    got = {"對": [], "誤": [], "漏": []}
    for r in rows:
        if r["定案答案"] == "不確定":
            continue
        guess, answer = same(RECIPES[r["編號1"]], RECIPES[r["編號2"]]), r["定案答案"] == "同一道"
        kind = "對" if guess and answer else "誤" if guess else "漏" if answer else None
        if kind:
            got[kind].append((int(r["題號"]), int(r["該層總數"]) / size[r["分層"]]))
    w = {k: sum(x for _, x in v) for k, v in got.items()}
    ratio = lambda a, b: f"{a / (a + b):.0%}" if a + b else "無"
    n = {k: [i for i, _ in v] for k, v in got.items()}
    return f"抓對 {ratio(w['對'], w['誤'])}　找到 {ratio(w['對'], w['漏'])}（對 {len(n['對'])}、誤 {n['誤']}、漏 {n['漏']}）"


RECIPES = {r["external_id"]: r for r in rules_v2.o.load() + rules_v2.o.existing_files()}
if __name__ == "__main__":
    with open(HERE / "labels.csv", encoding="utf-8-sig") as f:
        labels = list(csv.DictReader(f))
    methods = {f"第1版-{k}": (lambda a, b, m=m: bool(m(rules_v1.feats(a, b)))) for k, m in rules_v1.METHODS.items()}
    methods["第2版"] = rules_v2.same_dish
    for turn in "123":
        rows = [r for r in labels if r["輪次"] == turn]
        print(f"\n第 {turn} 輪（{len(rows)} 題，{dict(Counter(r['定案答案'] for r in rows))}）")
        for name, same in methods.items():
            print(f"  {name}：{score(rows, same)}")
