#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""split_gui.py -- step 1 of the decomposition pipeline: FIND THE ATOMS.

Every big GUI file is made of "atoms": a constant block, a module-level def, a
class, or a method.  This script does NOT write any module -- it only reports
where the atoms are, so you can decide (in buckets.<name>.json) which atom goes
into which feature module.

    python split_gui.py vosk_gui.py
    python split_gui.py gui_dpy.py --show-missing

Pipeline:
    split_gui.py      -> report of atoms and coverage
    buckets.<name>.json -> you assign atoms to buckets
    gen_modules.py    -> writes gui_dpy_<bucket>.py / vosk_gui_<bucket>.py
    finalize.py       -> writes the thin entrypoint (+ the CLI tail)
    verify_split.py   -> proves no code line was lost or rewritten
"""

from __future__ import annotations

import argparse
import re
import sys

DEF_OR_CLASS = re.compile(r"^\s*(def |class |@)")


def find_tail(lines: list[str]) -> int | None:
    """1-based line of the `if __name__ == "__main__":` block, if there is one."""
    for i, line in enumerate(lines):
        if line.startswith('if __name__ == "__main__":'):
            return i + 1
    return None


def is_top_statement(line: str) -> bool:
    """A statement written at column 0 (not inside an atom's body)."""
    return bool(line.strip()) and line[0] not in " \t#"


def atom_name(line: str) -> str:
    """Name of the atom: the def/class/decorator name, or the first assigned name."""
    m = re.match(r"\s*(?:def |class |@)([A-Za-z_][A-Za-z0-9_]*)", line)
    if m:
        return m.group(1)
    m = re.match(r"\s*([A-Za-z_][A-Za-z0-9_]*)", line)
    return m.group(1) if m else "<unknown>"


def find_header_end(lines: list[str]) -> int:
    """Index (0-based) of the first line that is real code, i.e. after the
    shebang / docstring / import block.  Everything before it stays in the
    entrypoint as the module header."""
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        if not s or s.startswith("#"):
            i += 1
            continue
        if s.startswith(("import ", "from ")):
            # a parenthesized import spans several lines
            depth = s.count("(") - s.count(")")
            while depth > 0 and i + 1 < len(lines):
                i += 1
                depth += lines[i].count("(") - lines[i].count(")")
            i += 1
            continue
        if s.startswith('"""') or s.startswith("'''"):
            quote = s[:3]
            while not s.endswith(quote) and i + 1 < len(lines):
                i += 1
                s = lines[i].strip()
            i += 1
            continue
        break
    return i


def find_atoms(lines: list[str], start: int, end: int) -> list[tuple[str, str, int, int]]:
    """Atoms in [start, end): (kind, name, first_line, last_line_exclusive).

    kind is 'code' for def/class/decorator blocks and 'const' for constant blocks.
    """
    atoms: list[tuple[str, str, int, int]] = []
    i = start
    while i < end:
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if line[0] in " \t#":
            # a stray indented/comment line outside any atom: skip it
            i += 1
            continue
        kind = "code" if line.startswith(("def ", "class ", "@")) else "const"
        j = i + 1
        while j < end and (not lines[j].strip() or lines[j][0] in " \t#"):
            j += 1
        atoms.append((kind, atom_name(line), i, j))
        i = j
    return atoms


def split_methods(lines: list[str], cls_start: int, cls_end: int, indent: int = 4) -> list[tuple[str, int, int]]:
    """Methods of a class: (method_name, first_line, last_line_exclusive).

    Only defs written at exactly `indent` columns count as methods -- a nested def
    (inside a method body) stays part of its parent atom.  Decorators belong to the
    method.  The class "header" (docstring, class-level constants) is what sits
    between cls_start and the first method.
    """
    methods = []
    i = cls_start + 1
    while i < cls_end:
        line = lines[i]
        if (line.startswith(" " * indent) and line[indent] not in " \t"
                and line[indent:].startswith(("def ", "@"))):
            j = i + 1
            while j < cls_end:
                s = lines[j]
                if not s.strip():
                    j += 1
                    continue
                if not s.startswith(" " * indent):
                    break
                if s[indent] not in " \t" and s[indent:].startswith(("def ", "@")):
                    break
                j += 1
            methods.append((atom_name(line), i, j))
            i = j
        else:
            i += 1
    return methods


def report(path: str, show_missing: bool = False) -> int:
    text = open(path, encoding="utf-8").read()
    lines = text.split("\n")
    header_end = find_header_end(lines)
    tail = find_tail(lines)

    print(f"source:        {path}")
    print(f"total lines:   {len(lines)}")
    print(f"header ends at line (1-based): {header_end + 1}")

    atoms = find_atoms(lines, header_end, (tail - 1) if tail else len(lines))
    classes = [(name, s, e) for kind, name, s, e in atoms if kind == "code" and lines[s].startswith("class ")]

    print(f"atoms:         {len(atoms)}")
    print(f"__main__ guard line (tail_start): {tail or 'none'}")
    print("\nmodule-level atoms  (ranges are [first, last_exclusive), 1-based)")
    for kind, name, s, e in atoms:
        if lines[s].startswith("class "):
            continue
        print(f"  {name:<28} {kind:<6} lines {s + 1}..{e}")

    for name, s, e in classes:
        methods = split_methods(lines, s, e)
        print(f"\nclass {name}  lines {s + 1}..{e}  ({len(methods)} methods)")
        for mname, ms, me in methods:
            print(f"  {mname:<28} lines {ms + 1}..{me}")

    covered = set()
    for _kind, _name, s, e in atoms:
        covered.update(range(s, e))
    missing = [i for i in range(header_end, (tail - 1) if tail else len(lines)) if i not in covered]
    print(f"\nlines not covered by any atom: {len(missing)}")
    if missing and show_missing:
        for i in missing[:40]:
            print(f"  {i + 1}: {lines[i][:70]}")

    # Suggested buckets: group method names by the first word of their body topic.
    print("\nnext step: put these names into buckets.<your_module>.json")
    print('  {"buckets": {"<bucket>": ["NAME", ...]}, "default_bucket": "settings"}')
    return 0 if not missing else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="find atoms of a monolithic module")
    ap.add_argument("source", help="the big file to split")
    ap.add_argument("--show-missing", action="store_true", help="print uncovered lines")
    args = ap.parse_args()
    return report(args.source, args.show_missing)


if __name__ == "__main__":
    raise SystemExit(main())
