#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_split.py -- step 4: PROVE THE SPLIT IS LOSSLESS.

The rule of the whole pipeline is "move lines, never rewrite logic".  This script
checks exactly that: every code line of the original monolith must still exist in
one of the generated modules.

    python verify_split.py --config buckets.vosk_gui.json

What is compared: the multiset of non-blank, non-comment lines of every file,
after stripping the file header (shebang, encoding, docstring, imports).

Three transformations are declared intentional and therefore NOT reported as a
difference:
  1. imports are re-derived per module (they are not logic);
  2. `class Foo:` becomes `class Foo(MixinA, MixinB):`, and each mixin gets its own
     `class MixinA:` header (composition only -- every method body is untouched);
  3. the old `if __name__ == "__main__":` guard becomes `def main(argv)` + `return 0`,
     and the entrypoint's glue lines (`raise SystemExit(main())`, the docstring that
     lists the mixins) are not counted as logic.

Anything else that disappears or appears is a real bug and exits with code 1.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
from collections import Counter


def strip_header(text: str) -> list[str]:
    """Drop the per-module preamble: shebang, encoding, docstring, __future__, imports.
    Multi-line parenthesized imports are skipped as a whole."""
    lines = text.splitlines()
    i = 0
    depth = 0
    while i < len(lines):
        s = lines[i].strip()
        if not s or s.startswith("#") or s.startswith('"""') or s.startswith("'''"):
            i += 1
            continue
        if depth > 0:                      # inside a `from x import (` block
            depth += s.count("(") - s.count(")")
            i += 1
            continue
        if s.startswith("import ") or s.startswith("from "):
            depth = s.count("(") - s.count(")")
            i += 1
            continue
        break
    return lines[i:]


def normalize(line: str, mixin_suffix: str) -> str:
    s = line.strip()
    if not s or s.startswith("#"):
        return ""
    # class composition is a declared, single-line change
    m = re.match(r"class ([A-Za-z_][A-Za-z0-9_]*)\((.*)\):$", s)
    if m:
        s = f"class {m.group(1)}:"
    # a mixin header is glue created by the generator; the original class name survives
    if re.match(r"class [A-Za-z_][A-Za-z0-9_]*" + re.escape(mixin_suffix) + r":$", s):
        return ""
    # entrypoint glue
    if s.startswith('"""Composed from') or s == "raise SystemExit(main())" \
            or re.match(r"from [A-Za-z_][A-Za-z0-9_]*_cli import main$", s):
        return ""
    if s == 'if __name__ == "__main__":':
        s = "def main(argv: list[str] | None = None) -> int:"
    return s


def code_lines(text: str, mixin_suffix: str) -> Counter:
    return Counter(n for n in (normalize(l, mixin_suffix) for l in strip_header(text)) if n)


ALLOWED = Counter({"def main(argv: list[str] | None = None) -> int:": 1, "return 0": 1})


def main() -> int:
    ap = argparse.ArgumentParser(description="check that the split lost nothing")
    ap.add_argument("--config", required=True)
    args = ap.parse_args()

    cfg = json.load(open(args.config, encoding="utf-8"))
    out_dir = cfg.get("out_dir", ".")
    mixin_suffix = cfg.get("mixin_suffix", "Mixin")

    original = code_lines(open(cfg["source"], encoding="utf-8").read(), mixin_suffix)

    modules = sorted(glob.glob(os.path.join(out_dir, "*.py")))
    produced: Counter = Counter()
    for path in modules:
        produced.update(code_lines(open(path, encoding="utf-8").read(), mixin_suffix))

    missing = original - produced
    extra = (produced - original) - ALLOWED

    print(f"code lines in the monolith: {sum(original.values())}")
    print(f"modules checked:            {len(modules)}")
    for path in modules:
        print(f"  {os.path.basename(path)}")

    if not missing and not extra:
        print("\nOK -- every code line of the monolith is present, nothing was invented")
        return 0
    if missing:
        print("\nLOST lines:")
        for line, n in missing.items():
            print(f"  x{n}  {line}")
    if extra:
        print("\nNEW lines (introduced by the split):")
        for line, n in extra.items():
            print(f"  x{n}  {line}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
