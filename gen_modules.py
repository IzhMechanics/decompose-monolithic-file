#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gen_modules.py -- step 2 of the pipeline: WRITE THE FEATURE MODULES.

It slices the monolith into atoms (see split_gui.py) and copies each atom,
verbatim, into the module named by your buckets file.  Nothing is rewritten:
the only new text is the per-module header and the derived import block.

    python gen_modules.py --config buckets.vosk_gui.json

What each function is responsible for:
    load_config()      reads buckets.<name>.json (bucket -> atom names)
    find_atoms()       same atom finder as split_gui.py (imported, not duplicated)
    header_imports()   parses the original import block so every module can get
                       exactly the imports it uses
    derives_imports()  per-module import list: stdlib/third-party + names coming
                       from already-written sibling modules
    build_module()     header + imports + atoms (constants) + mixin class (methods)
    main()             writes <module>_<bucket>.py for every bucket

Naming rule: a bucket that contains methods of a class becomes a mixin class
(default "<Bucket>Mixin"), and finalize.py composes the original class from them.
"""

from __future__ import annotations

import argparse
import json
import os
import re

from split_gui import find_atoms, find_header_end, split_methods

KEYWORDS = {
    "try", "except", "else", "if", "elif", "while", "for", "with", "return", "pass",
    "raise", "break", "continue", "lambda", "not", "and", "or", "in", "is", "del",
    "assert", "finally", "global", "nonlocal", "yield", "async", "await",
}


def load_config(path: str) -> dict:
    cfg = json.load(open(path, encoding="utf-8"))
    cfg.setdefault("default_bucket", "settings")
    cfg.setdefault("mixin_suffix", "Mixin")
    cfg.setdefault("doc", {})
    cfg.setdefault("tail_start", None)
    cfg.setdefault("optional_shim", [])
    return cfg


def header_imports(lines: list[str], header_end: int) -> list[tuple[str, object]]:
    """Every import statement of the original file.

    Returns a list of ("simple", name, statement) for `import x [as y]` and
    ("from", module, [raw names]) for `from m import a, b` / `from m import (a, b)`.
    """
    out = []
    i = 0
    while i < header_end:
        s = lines[i].strip()
        if not s or s.startswith("#") or s.startswith("from __future__"):
            i += 1
            continue
        if s.startswith("import ") or s.startswith("from "):
            j = i
            depth = s.count("(") - s.count(")")
            while depth > 0 and j + 1 < len(lines):
                j += 1
                depth += lines[j].count("(") - lines[j].count(")")
            block = "\n".join(lines[i:j + 1])
            if s.startswith("import "):
                m = re.match(r"import ([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)"
                            r"(?: as ([A-Za-z_][A-Za-z0-9_]*))?", block)
                out.append(("simple", m.group(2) or m.group(1), block))
            else:
                m = re.match(r"from ([A-Za-z_][A-Za-z0-9_]*) import (.+)", block, re.S)
                names = [n.strip() for n in m.group(2).replace("\n", " ").split(",") if n.strip()]
                out.append(("from", m.group(1), names))
            i = j + 1
            continue
        i += 1
    return out


def alias(raw: str) -> str:
    """The name actually bound by `a as b` -> b."""
    return raw.split(" as ")[-1].strip()


def uses(text: str, name: str) -> bool:
    """Is `name` referenced in the code (comments ignored)?"""
    code = "\n".join(l for l in text.splitlines() if not l.strip().startswith("#"))
    return re.search(r"(?<![A-Za-z0-9_])" + re.escape(name) + r"(?![A-Za-z0-9_])", code) is not None


def defines(text: str, name: str) -> bool:
    """Does this body itself bind `name` (def/class/assignment/import)?"""
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        m = re.match(r"(?:def |class )([A-Za-z_][A-Za-z0-9_]*)", s)
        if m:
            if m.group(1) == name:
                return True
            continue
        if s.startswith("@") or s.startswith(("import ", "from ")):
            if uses(s, name):
                return True
            continue
        m = re.match(r"([A-Za-z_][A-Za-z0-9_]*(?:\s*,\s*[A-Za-z_][A-Za-z0-9_]*)*)\s*[:=]", s)
        if m and name in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", m.group(1)):
            return True
    return False


def top_level_names(body: str) -> list[str]:
    """Public names a module defines (used by finalize.py to re-export them)."""
    names: list[str] = []
    for line in body.splitlines():
        if not line or line[0] in " \t#":
            continue
        m = re.match(r"(?:def |class )([A-Za-z_][A-Za-z0-9_]*)", line)
        if m:
            names.append(m.group(1))
            continue
        m = re.match(r"([A-Za-z_][A-Za-z0-9_]*(?:\s*,\s*[A-Za-z_][A-Za-z0-9_]*)*)\s*[:=]", line)
        if m:
            names.extend(n for n in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", m.group(1))
                         if n not in KEYWORDS)
    seen, out = set(), []
    for n in names:
        if n not in seen:
            seen.add(n)
            out.append(n)
    return out


def build_imports(body: str, imports: list[tuple[str, object]], siblings: dict[str, list[str]],
                  keep: set[str], shim_bucket: str | None) -> list[str]:
    """Imports a module needs: from the original header + from its sibling modules.

    `keep` lists names whose import must be preserved even when unused (side-effect
    imports, optional dependencies, monkeypatch targets).
    """
    out = []
    for kind, name, payload in imports:
        if kind == "simple":
            if (uses(body, name) or name in keep) and not defines(body, name):
                out.append(payload)
        else:
            module, raw_names = name, payload
            names = [n for n in raw_names
                     if (uses(body, alias(n)) or alias(n) in keep) and not defines(body, alias(n))]
            if not names:
                continue
            if len(names) == 1:
                out.append(f"from {module} import {names[0]}")
            else:
                nl = chr(10)
                out.append(f"from {module} import (" + nl + "".join(f"    {n},\n" for n in names) + ")")
    for mod, names in siblings.items():
        needed = [n for n in names if uses(body, n) and not defines(body, n)]
        if needed:
            if len(needed) == 1:
                out.append(f"from {mod} import {needed[0]}")
            else:
                out.append(f"from {mod} import ({', '.join(needed)})")
    if shim_bucket:
        out.append(f"# note: optional-dependency fallbacks live in {shim_bucket}")
    return out


def docstring_in(lines: list[str], start: int, end: int) -> str:
    """The first triple-quoted block inside [start, end) -- the module or class docstring."""
    for i in range(start, end):
        s = lines[i].strip()
        if s.startswith('"""') or s.startswith("'''"):
            quote = s[:3]
            j = i
            while j < end and not lines[j].strip().endswith(quote):
                j += 1
            return "\n".join(lines[i:j + 1])
    return ""


def main() -> int:
    ap = argparse.ArgumentParser(description="split a monolithic gui module into feature modules")
    ap.add_argument("--config", required=True, help="buckets.<name>.json")
    ap.add_argument("--source", help="override the source file from the config")
    ap.add_argument("--out-dir", help="where to write the modules (default: config out_dir)")
    args = ap.parse_args()

    cfg = load_config(args.config)
    source = args.source or cfg["source"]
    out_dir = args.out_dir or cfg.get("out_dir", ".")
    base = os.path.splitext(os.path.basename(source))[0]   # "vosk_gui" -> prefix of new modules
    os.makedirs(out_dir, exist_ok=True)

    lines = open(source, encoding="utf-8").read().split("\n")
    header_end = cfg.get("header_end") or find_header_end(lines)
    tail_start = cfg.get("tail_start")            # 1-based line of the __main__ block
    body_end = (tail_start - 1) if tail_start else len(lines)

    atoms = find_atoms(lines, header_end, body_end)
    atom_index = {name: (kind, s, e) for kind, name, s, e in atoms}

    # methods of each class, so buckets can name methods directly
    methods: dict[str, list[tuple[str, int, int]]] = {}
    classes: dict[str, tuple[int, int]] = {}
    for kind, name, s, e in atoms:
        if kind == "code" and lines[s].startswith("class "):
            classes[name] = (s, e)
            methods[name] = split_methods(lines, s, e)

    buckets: dict[str, list[tuple[str, str, int, int]]] = {}
    assigned = set()
    for bucket, names in cfg["buckets"].items():
        for name in names:
            if name in atom_index:
                buckets.setdefault(bucket, []).append((name, *atom_index[name]))
                assigned.add(name)
            else:
                for cls, ms in methods.items():
                    for mname, s, e in ms:
                        if mname == name:
                            buckets.setdefault(bucket, []).append(("method", mname, s, e))
                            assigned.add(f"{cls}.{mname}")
                            break
                    else:
                        continue
                    break
                else:
                    print(f"WARNING: '{name}' is not an atom or a method of {list(classes)}")

    default = cfg["default_bucket"]
    for name, (kind, s, e) in atom_index.items():
        if name in assigned or lines[s].startswith("class "):
            continue
        buckets.setdefault(default, []).append((name, kind, s, e))
    for cls, ms in methods.items():
        for mname, s, e in ms:
            if f"{cls}.{mname}" not in assigned:
                buckets.setdefault(default, []).append(("method", mname, s, e))

    # bodies first, so a module can import names defined by its siblings
    bodies = {b: "\n".join("\n".join(lines[s:e]) for _n, _k, s, e in parts) for b, parts in buckets.items()}
    defined = {b: top_level_names(t) for b, t in bodies.items()}

    imports = header_imports(lines, header_end)
    written = 0
    for bucket, parts in sorted(buckets.items()):
        body = bodies[bucket]
        siblings = {f"{base}_{other}": sorted(defined[other])
                    for other in defined if other != bucket}
        header = [
            "#!/usr/bin/env python3",
            "# -*- coding: utf-8 -*-",
            f'"""{base} {bucket} module -- {cfg["doc"].get(bucket, "part of the original module")}"""',
            "",
            "from __future__ import annotations",
            "",
        ]
        imp = build_imports(body, imports, siblings, set(cfg.get("keep_imports", [])),
                            cfg.get("shim_bucket"))

        plain = [p for p in parts if p[0] != "method"]
        meth = [p for p in parts if p[0] == "method"]
        text = "\n".join(header) + "\n" + "\n".join(imp) + "\n\n"
        if plain:
            text += "\n".join("\n".join(lines[s:e]) for _n, _k, s, e in plain).rstrip("\n") + "\n"
        if meth:
            mixin = f"{bucket.title()}{cfg['mixin_suffix']}"
            text += "\n\nclass {0}:\n".format(mixin)
            text += "\n".join("\n".join(lines[s:e]) for _n, _k, s, e in meth).rstrip("\n") + "\n"
        path = os.path.join(out_dir, f"{base}_{bucket}.py")
        open(path, "w", encoding="utf-8", newline="\n").write(text)
        written += 1
        print(f"wrote {os.path.basename(path)}: {len(parts)} atoms, {text.count(chr(10))} lines")

    manifest = {
        "base": base,
        "source": source,
        "out_dir": out_dir,
        "header_end": header_end,
        "module_docstring": docstring_in(lines, 0, header_end),
        "header_imports": [imp for kind, name, payload in imports
                           if kind == "simple" for imp in [payload]] +
                        [f"from {name} import {', '.join(n for n in names)}"
                         for kind, name, names in imports if kind == "from"],
        "classes": {c: {"lines": [s + 1, e], "docstring": docstring_in(lines, s + 1, e)} for c, (s, e) in classes.items()},
        "tail": "\n".join(lines[tail_start - 1:]) if tail_start else "",
        "buckets": {b: {"names": top_level_names(bodies[b]),
                        "mixin": f"{b.title()}{cfg['mixin_suffix']}"
                        if any(p[0] == "method" for p in buckets[b]) else None}
                    for b in buckets},
    }
    with open(os.path.join(out_dir, "split_manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2, ensure_ascii=False)

    print("\nmixins produced:", ", ".join(sorted(
        f"{b.title()}{cfg['mixin_suffix']}" for b in buckets
        if any(p[0] == "method" for p in buckets[b]))) or "none")
    print(f"modules written: {written}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
