#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""finalize.py -- step 3 of the pipeline: WRITE THE THIN ENTRYPOINT.

gen_modules.py moved the code into feature modules.  This script writes the small
file that keeps the public API working:

    vosk_gui.py          <- the entrypoint: docstring, re-exports, composed class
    vosk_gui_cli.py      <- the old `if __name__ == "__main__":` block, now main()

It reads the manifest written by gen_modules.py (split_manifest.json), so it never
re-parses the source and never duplicates code.

Responsibilities:
    load_manifest()      reads split_manifest.json
    reexports_for()      the `from gui_dpy_x import (...)` block that keeps
                         `gui_dpy.public_name` importable after the split
    compose_class()      rebuilds the original class from its mixins
    write_cli()          turns the `if __name__ == "__main__":` tail into main()
    main()               puts the entrypoint together and checks it compiles
"""

from __future__ import annotations

import argparse
import json
import os
import py_compile
import re
import sys

from gen_modules import uses


def load_manifest(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def reexports_for(base: str, buckets: dict[str, dict], needed: list[str]) -> list[str]:
    """One explicit import block per module.

    Every name the outside world (tests, other modules) used to reach as
    `<entrypoint>.NAME` must be re-exported here, otherwise the split breaks
    backwards compatibility.
    """
    out: list[str] = []
    for bucket in sorted(buckets):
        names = [n for n in buckets[bucket]["names"] if n in needed]
        mixin = buckets[bucket]["mixin"]
        if mixin:
            out.append(f"from {base}_{bucket} import {mixin}")
        if names:
            if len(names) == 1:
                out.append(f"from {base}_{bucket} import {names[0]}")
            else:
                nl = chr(10)
                out.append(f"from {base}_{bucket} import (" + nl + "".join(f"    {n},\n" for n in names) + ")")
    return out


def compose_class(class_name: str, docstring: str, mixins: list[str]) -> str:
    """The original class, rebuilt from the mixins that hold its methods."""
    body = docstring.strip() if docstring and docstring.strip() else \
        f'"""Composed from {", ".join(mixins)} -- see {", ".join(mixins)}."""'
    lines = [f"class {class_name}({', '.join(mixins)}):"]
    for line in body.splitlines():
        lines.append("    " + line.strip())
    return "\n".join(lines) + "\n"


def cli_imports(tail: str, header_imports: list[str], entrypoint_module: str, class_name: str) -> list[str]:
    """Imports the CLI tail needs: the original header imports it actually uses,
    plus the composed class from the entrypoint."""
    out = []
    for imp in header_imports:
        m = re.match(r"import ([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)(?: as ([A-Za-z_][A-Za-z0-9_]*))?", imp)
        if m:
            if uses(tail, m.group(2) or m.group(1).split(".")[0]):
                out.append(imp)
        else:
            m = re.match(r"from ([A-Za-z_][A-Za-z0-9_]*) import (.+)", imp, re.S)
            names = [n.strip() for n in m.group(2).split(",") if n.strip()]
            used = [n for n in names if uses(tail, n.split(" as ")[-1])]
            if used:
                out.append(f"from {m.group(1)} import {', '.join(used)}")
    if class_name and uses(tail, class_name):
        out.append(f"from {entrypoint_module} import {class_name}")
    return out


def write_cli(tail: str, cli_module: str, out_dir: str, header_imports: list[str],
              entrypoint_module: str, class_name: str) -> str:
    """The `if __name__ == \"__main__\":` block becomes `def main(argv=None)`.

    The body is copied verbatim (same indentation), only the guard line is swapped,
    so the CLI behaviour is identical.
    """
    if not tail.strip():
        return ""
    lines = tail.split("\n")
    for i, line in enumerate(lines):
        if line.startswith('if __name__ == "__main__":'):
            lines[i] = "def main(argv: list[str] | None = None) -> int:"
            break
    lines.append("")
    lines.append("    return 0")
    text = ("#!/usr/bin/env python3\n"
            "# -*- coding: utf-8 -*-\n"
            f'"""{os.path.splitext(cli_module)[0]} -- command line entry, moved verbatim '
            'from the original monolith"""\n\n'
            "from __future__ import annotations\n\n"
            + "\n".join(cli_imports(tail, header_imports, entrypoint_module, class_name))
            + "\n\n" + "\n".join(lines).rstrip("\n") + "\n")
    path = os.path.join(out_dir, cli_module)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return path


def main() -> int:
    ap = argparse.ArgumentParser(description="write the thin entrypoint after the split")
    ap.add_argument("--config", required=True, help="buckets.<name>.json")
    ap.add_argument("--manifest", help="split_manifest.json (default: <out_dir>/split_manifest.json)")
    args = ap.parse_args()

    cfg = json.load(open(args.config, encoding="utf-8"))
    out_dir = cfg.get("out_dir", ".")
    manifest_path = args.manifest or os.path.join(out_dir, "split_manifest.json")
    m = load_manifest(manifest_path)

    base, entrypoint = m["base"], cfg["entrypoint"]
    class_name = cfg.get("class") or next(iter(m["classes"]), "")
    mixins = [b["mixin"] for b in m["buckets"].values() if b["mixin"]]

    # names that must stay reachable as <entrypoint>.NAME
    needed = list(cfg.get("public_names", []))
    for bucket in m["buckets"].values():
        needed.extend(bucket["names"])
    needed = sorted(set(needed))

    parts = ["#!/usr/bin/env python3", "# -*- coding: utf-8 -*-"]
    if m["module_docstring"]:
        parts.append(m["module_docstring"])
    parts.append("")
    parts.append("from __future__ import annotations")
    parts.append("")
    parts.extend(reexports_for(base, m["buckets"], needed))
    parts.append("")
    if class_name:
        parts.append(compose_class(class_name, m["classes"][class_name]["docstring"], mixins))
    parts.append("")
    if m["tail"]:
        parts.append("from " + os.path.splitext(cfg["cli_module"])[0] + " import main")
        parts.append('if __name__ == "__main__":')
        parts.append("    raise SystemExit(main())")
        parts.append("")

    path = os.path.join(out_dir, entrypoint)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(parts))

    cli_path = write_cli(m["tail"], cfg["cli_module"], out_dir,
                         m.get("header_imports", []), base, class_name)

    for p in (path, cli_path):
        if p:
            py_compile.compile(p, doraise=True)
            print(f"ok: {p}")
    print(f"\nentrypoint: {path} ({open(path, encoding='utf-8').read().count(chr(10))} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
