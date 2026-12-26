#!/usr/bin/env python3
"""Check a Traditional Chinese CV (03_cv_zh.md) against its English source (03_cv.md): a translation adds no facts.

    python3 zh_cv_check.py --dir <abs $D>     exit 0 = OK, exit 1 = problems listed

Per line: same line count, same links, same numbers (months count as numbers, so "Jan 2022" matches "2022/01"), same
contact line. Numbers are compared as written, except that "N 億" counts as N/10 billion, so "NT$275B" may read
"新台幣 2,750 億元".
It cannot judge the wording: a person still reads the result.
"""
import argparse
import re
import sys
from collections import Counter
from pathlib import Path

MONTHS = {m: str(i + 1) for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
LINK = re.compile(r"\]\((https?://[^)\s]+)\)")


def numbers(line):
    text = LINK.sub("]", line)
    text = re.sub(r"(\d[\d,]*(?:\.\d+)?)\s*億", lambda m: f"{float(m.group(1).replace(',', '')) / 10:g}B", text)
    text = re.sub(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(?=\d{4})",  # only "Jan 2022", not "decide"
                  lambda m: " " + MONTHS[m.group(1).lower()] + " ", text, flags=re.I)
    return Counter(n.lstrip("0") or "0" for n in re.findall(r"\d+(?:\.\d+)?", text))


def check(en_text, zh_text, name_zh=None):
    en, zh = en_text.splitlines(), zh_text.splitlines()
    if len(en) != len(zh):
        return [f"line count differs: English {len(en)}, Chinese {len(zh)}"]
    problems = []
    for i, (a, b) in enumerate(zip(en, zh), 1):
        if numbers(a) != numbers(b):
            problems.append(f"L{i} numbers differ: {sorted(numbers(a).elements())} vs {sorted(numbers(b).elements())}\n  {b[:120]}")
        if LINK.findall(a) != LINK.findall(b):
            problems.append(f"L{i} links differ\n  {b[:120]}")
    if len(en) > 2 and en[2] != zh[2]:
        problems.append("L3 contact line must stay identical to the English CV")
    if name_zh and zh and name_zh not in zh[0]:
        problems.append(f"L1 must carry the Chinese name {name_zh}: {zh[0][:60]}")
    if not re.search(r"[一-鿿]", zh_text):
        problems.append("no Chinese text found")
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", required=True, type=Path)
    a = ap.parse_args(argv)
    name_file = Path(__file__).resolve().parents[4] / "cv" / "profile" / "name_zh.txt"
    name_zh = name_file.read_text(encoding="utf-8").strip() if name_file.exists() else None
    problems = check((a.dir / "03_cv.md").read_text(encoding="utf-8"), (a.dir / "03_cv_zh.md").read_text(encoding="utf-8"), name_zh)
    for p in problems:
        print(p)
    print("zh_cv_check:", "FAIL" if problems else "OK")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
