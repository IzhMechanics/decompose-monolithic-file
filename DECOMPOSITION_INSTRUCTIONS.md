# Instructions: how to decompose a monolithic GUI file (for a neural network)

Worked example in this folder: `vosk_gui.py` (121 lines, 1 class, 9 methods, 4 constants)
→ **5 feature modules + a thin entrypoint + a CLI module**.

The same pipeline was used on the real project: `gui.py` (8076 lines,
one class with 143 methods) → 17 modules (`gui_tags.py`, `gui_table.py`, …) +
`gui_cli.py`, with 31 test modules passing and the GUI verified by probes.

| script | what it is responsible for |
|---|---|
| `split_gui.py` | step 1 — find the atoms (constant block, def, class, method) and report coverage |
| `buckets.vosk_gui.json` | step 2 — the bucket map you write by hand |
| `gen_modules.py` | step 3 — slice the monolith with **verbatim line ranges** and write `<base>_<bucket>.py` |
| `finalize.py` | step 4 — write the thin entrypoint (re-exports + composed class) and the CLI tail |
| `verify_split.py` | step 5 — prove that not a single code line was lost or rewritten |

The main principle: **do not rewrite logic, move lines.** The only text that changes is
the per-module header, the derived imports, one class-declaration line, and the CLI guard.

---

## Step 0. Freeze the original and record the baseline

```bash
cd ./DECOMPOSITION
mkdir -p backups
cp vosk_gui.py backups/vosk_gui.py          # the reference copy; never edit it afterwards
```

For a real project, also run the test suite **before** the split and note which tests
already fail — those failures are not caused by the decomposition and must not be
"fixed" by it.

```bash
uv run python run_tests.py 2>&1 | tail -5
```

## Step 1. Find the atoms

```bash
python split_gui.py vosk_gui.py
```

Output for the example:

```
source:        vosk_gui.py
total lines:   121
header ends at line (1-based): 11          # everything before it is docstring + imports
__main__ guard line (tail_start): 117      # the CLI tail, moved to <base>_cli.py

module-level atoms  (ranges are [first, last_exclusive), 1-based)
  HOTKEY                       const  lines 11..11
  TASK_FILE                    const  lines 12..12
  ENERGY_THRESHOLD             const  lines 13..13
  PAUSE_THRESHOLD              const  lines 14..16

class VoiceRecorder  lines 17..116  (9 methods)
  __init__                     lines 18..34
  setup_gui                    lines 35..47
  setup_hotkey                 lines 48..50
  toggle_recording             lines 51..56
  start_recording              lines 57..75
  stop_recording               lines 76..82
  process_audio                lines 83..103
  save_task                    lines 104..108
  shutdown                     lines 109..116

lines not covered by any atom: 0
```

`lines not covered by any atom` must be **0**. If it is not 0, the parser missed a block:
run with `--show-missing` to see the uncovered lines.

Nested `def` inside a method (here `callback` inside `start_recording`) is deliberately
kept inside the parent atom — only defs at the class indentation level count as methods.

## Step 2. Decide the buckets

A bucket is one feature module. Group atoms by *responsibility*, not by size.
For `vosk_gui.py`:

| bucket | atoms | why |
|---|---|---|
| `settings` | `HOTKEY`, `TASK_FILE`, `ENERGY_THRESHOLD`, `PAUSE_THRESHOLD` | configuration, no behaviour |
| `interface` | `setup_gui`, `setup_hotkey`, `toggle_recording` | widgets, labels, hotkey wiring |
| `recording` | `start_recording`, `stop_recording` | the microphone listener lifecycle |
| `audio` | `process_audio`, `save_task` | queue draining, recognition, persistence |
| `lifecycle` | `__init__`, `shutdown` | construction and clean teardown |

Rules that keep the split safe:

1. **No import cycles.** Order the layers: constants → model → theme/config → layout →
   feature modules. If `model` calls something from `config` and `config` calls back into
   `model`, move that function to the lower layer.
2. **Methods of one class become mixins.** Every bucket that holds methods becomes
   `class <Bucket>Mixin:`; the entrypoint composes the original class from them. Method
   bodies are copied verbatim, so `view._on_row_select(...)` still resolves exactly as
   before.
3. **Optional dependencies (try/except imports) go in one module**, otherwise the fallback
   names (`DEFAULT_SPEAKER`, `is_event_row`, …) disappear. Use `shim_bucket` for that.
4. **Methods referenced by name in config dicts** (e.g. `"_on_ticker_panel"`) must be
   assigned to a bucket explicitly, otherwise they vanish from the MRO.
5. Anything you did not assign goes to `default_bucket` (`settings` here), so nothing is
   dropped.

Config used for the example (`buckets.vosk_gui.json`):

```json
{
  "source": "vosk_gui.py",
  "out_dir": "output",
  "entrypoint": "vosk_gui.py",
  "cli_module": "vosk_gui_cli.py",
  "class": "VoiceRecorder",
  "mixin_suffix": "Mixin",
  "default_bucket": "settings",
  "tail_start": 117,
  "buckets": {
    "settings":   ["HOTKEY", "TASK_FILE", "ENERGY_THRESHOLD", "PAUSE_THRESHOLD"],
    "interface":  ["setup_gui", "setup_hotkey", "toggle_recording"],
    "recording":  ["start_recording", "stop_recording"],
    "audio":      ["process_audio", "save_task"],
    "lifecycle":  ["__init__", "shutdown"]
  },
  "public_names": ["HOTKEY", "TASK_FILE", "ENERGY_THRESHOLD", "PAUSE_THRESHOLD", "VoiceRecorder"]
}
```

## Step 3. Generate the modules

```bash
python gen_modules.py --config buckets.vosk_gui.json
```

```
wrote vosk_gui_audio.py:     2 atoms, 39 lines
wrote vosk_gui_interface.py: 3 atoms, 38 lines
wrote vosk_gui_lifecycle.py: 2 atoms, 36 lines
wrote vosk_gui_recording.py: 2 atoms, 37 lines
wrote vosk_gui_settings.py:  4 atoms, 12 lines
mixins produced: AudioMixin, InterfaceMixin, LifecycleMixin, RecordingMixin
```

What the generator does, function by function:

- `find_atoms()` / `split_methods()` — locate atoms (imported from `split_gui.py`, so the
  report and the generator always agree);
- `header_imports()` — parse the original import block once;
- `uses()` / `defines()` — decide which imports each module actually needs;
- `build_imports()` — emit those imports plus imports of names defined by sibling modules;
- `build_module()` — header + docstring + imports + constant atoms + mixin class;
- the manifest `split_manifest.json` — written for `finalize.py` so it never re-parses.

## Step 4. Write the entrypoint

```bash
python finalize.py --config buckets.vosk_gui.json
```

`finalize.py`:

- keeps the original module docstring;
- re-exports every public name (`from vosk_gui_settings import HOTKEY, ...`) so the old
  `<module>.NAME` API keeps working;
- composes the class:
  ```python
  class VoiceRecorder(InterfaceMixin, RecordingMixin, AudioMixin, LifecycleMixin):
      """Composed from ... """
  ```
- moves the `if __name__ == "__main__":` body verbatim into `vosk_gui_cli.py` as
  `def main(argv: list[str] | None = None) -> int:` (only the guard line is replaced, the
  indentation of the body is untouched), and re-adds the imports that the tail needs;
- compiles both files with `py_compile` before returning.

Sanity check:

```bash
python -c "import sys; sys.path.insert(0,'output'); import vosk_gui; print([c.__name__ for c in vosk_gui.VoiceRecorder.__mro__])"
# ['VoiceRecorder', 'InterfaceMixin', 'RecordingMixin', 'AudioMixin', 'LifecycleMixin', 'object']
```

## Step 5. Prove nothing was lost

```bash
python verify_split.py --config buckets.vosk_gui.json
```

```
code lines in the monolith: 89
modules checked:            7
OK -- every code line of the monolith is present, nothing was invented
```

Declared (not counted as differences): re-derived imports, mixin class headers,
`class Foo:` → `class Foo(MixinA, MixinB):`, and the guard → `main()` + `return 0`.
Everything else that appears or disappears is a real bug.

## Step 6. Fix tests that patched the monolith

After a split, `gui.set_row_color = fake` no longer affects the code that lives in
`gui_table`. Patch the module where the code actually is — do not change production
code to satisfy the test:

```python
import gui_table
gui_table.set_row_color = record
...
gui_table.set_row_color = original
```

If two modules create the same object (e.g. an announcer built both by the runtime and by
the voice module), patch **both**:

```python
gui_voice._make_announcer = fake_factory
gui_runtime._make_announcer = fake_factory
```

Tests that read the source text of the old monolith must read all modules:

```python
for name in ("gui.py", "gui_cli.py", "gui_tray.py"):
    text += open(os.path.join(ROOT, name), encoding="utf-8").read()
```

## Step 7. Full verification

```bash
uv run python run_tests.py                       # failed: 0
```

Plus LSP: `lsp_diagnostics(path="*")` → 0 errors.

---

## Checklist for another project

1. `cp big_module.py backups/big_module.py`.
2. Baseline test run: `uv run python run_all_tests.py` (or `pytest`).
3. `grep -rho "big_module\.[A-Za-z_]*" tests/ | sort -u` → the public names you must keep.
4. Get `tail_start` from `split_gui.py` (it prints the `__main__` guard line); fill the
   config with `source`, `out_dir`, `entrypoint`, `cli_module`, `class`.
5. Build `buckets` by feature groups (5–40 methods per bucket; split further if a bucket
   exceeds ~1000 lines).
6. Everything not explicitly assigned goes to `default_bucket`.
7. Check the layer order: constants → model → theme → config → layout → features.
8. `gen_modules.py` → `finalize.py` → `verify_split.py`.
9. Fix monkey-patch targets and source-text tests (Step 6).
10. Run tests, GUI probes, LSP diagnostics.
11. Timestamped copy of the folder + git commit.

## Common mistakes and how to fix them

| symptom | cause | fix |
|---|---|---|
| `SyntaxError` in the entrypoint: `from x import try` | `top_level_names()` treats Python keywords as names | keyword filter (`KEYWORDS`) in `gen_modules.py` |
| `ImportError: cannot import name 'DEFAULT_CHUNK' from gui_tags` | the name lives in a different module than assumed | import from the module where the original declares it |
| a comment or line vanished in the CLI module | off-by-one in `lines[a:b]` (end is exclusive) | cross-check with `verify_split.py` |
| `NameError: 'set_row_color' is not defined` inside a module | the cross-module import was not derived | re-run `gen_modules.py`; `build_imports()` must see sibling `DEFINED` names |
| `UnboundLocalError: text` | a bucket has no methods | the `else` branch in `build_module()` (constants-only bucket) |
| `IndentationError` in the composed class | class docstring not indented | `compose_class()` indents every docstring line by 4 |
| tests fail although the code is "the same" | monkey-patch targets are stale | patch the module where the code now lives (Step 6) |
| circular import | a feature module imports the entrypoint | strict layering; entrypoint imports only features |
| `NameError: Tk` in the CLI module | the tail's imports were not carried over | `finalize.py` derives CLI imports from the manifest's `header_imports` |
