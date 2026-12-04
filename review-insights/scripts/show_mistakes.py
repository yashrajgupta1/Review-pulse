"""List reviews where my labels disagree with data/labels.csv (to pick the 'cases it gets wrong').

    python3 scripts/show_mistakes.py my_labels.csv
Theme names are matched the same way check_labels.py does it (by shared reviews).
"""
import csv
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load(path):
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def main():
    mine, gold = load(sys.argv[1]), load(ROOT / "data" / "labels.csv")
    texts = {r["review_id"]: r["review_text"] for r in load(ROOT / "data" / "reviews.csv")}

    def by_theme(rows):
        out = defaultdict(set)
        for r in rows:
            out[r["theme"]].add(r["review_id"])
        return out

    g_themes, m_themes = by_theme(gold), by_theme(mine)

    def f1(a, b):
        return 2 * len(a & b) / (len(a) + len(b)) if a & b else 0

    mapping = {t: max(g_themes, key=lambda g: f1(ids, g_themes[g])) for t, ids in m_themes.items()}
    g = defaultdict(set)
    for r in gold:
        g[r["review_id"]].add((r["theme"], r["sentiment"]))
    m = defaultdict(set)
    for r in mine:
        m[r["review_id"]].add((mapping[r["theme"]], r["sentiment"]))

    wrong = [rid for rid in sorted(g) if g[rid] != m[rid]]
    print(f"{len(wrong)} of {len(g)} reviews differ\n")
    for rid in wrong[: int(sys.argv[2]) if len(sys.argv) > 2 else 15]:
        print(f"{rid}: {texts.get(rid, '')}")
        print(f"   ours : {sorted(g[rid])}")
        print(f"   mine : {sorted(m[rid])}\n")


if __name__ == "__main__":
    main()
