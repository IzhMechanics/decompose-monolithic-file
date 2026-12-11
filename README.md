# DECOMPOSITION — split a monolithic GUI module into feature modules

A dependency-free toolkit (Python 3.9+, standard library only) that takes one huge GUI
file and cuts it into feature modules **without rewriting any logic** — lines are moved,
never edited.

The same pipeline split `./gui.py` (8076 lines, one class with 143
methods) into 17 modules + a thin entrypoint. `vosk_gui.py` here is a small runnable
example of the exact same steps.

## The rule

> Never rewrite logic. Move lines. The only new text allowed is: a module header, the
> derived import block, one class-composition line, and the CLI guard.

## Files

| file | role |
|---|---|
| `split_gui.py` | **step 1** — find the atoms (constants, defs, classes, methods) and report coverage |
| `buckets.vosk_gui.json` | **step 2** — the bucket map: which atom goes into which module |
| `gen_modules.py` | **step 3** — slice the source and write `<base>_<bucket>.py` modules |
| `finalize.py` | **step 4** — write the thin entrypoint (re-exports + composed class) and the CLI module |
| `verify_split.py` | **step 5** — prove that every code line of the monolith survived the split |
| `vosk_gui.py` | the example monolith (121 lines) |
| `DECOMPOSITION_INSTRUCTIONS.md` | full walk-through of the five steps, pitfalls, test fixes |

## Quick start (the example)

```bash
cd ./DECOMPOSITION

python split_gui.py vosk_gui.py
python gen_modules.py   --config buckets.vosk_gui.json
python finalize.py      --config buckets.vosk_gui.json
python verify_split.py  --config buckets.vosk_gui.json
```

Generated files land in `output/` (gitignored):

```
output/vosk_gui.py           thin entrypoint: re-exports + class VoiceRecorder(4 mixins)
output/vosk_gui_cli.py       the old if __name__ == "__main__": block, now main()
output/vosk_gui_settings.py  HOTKEY, TASK_FILE, ENERGY_THRESHOLD, PAUSE_THRESHOLD
output/vosk_gui_interface.py InterfaceMixin  (setup_gui, setup_hotkey, toggle_recording)
output/vosk_gui_recording.py RecordingMixin  (start_recording, stop_recording)
output/vosk_gui_audio.py     AudioMixin      (process_audio, save_task)
output/vosk_gui_lifecycle.py LifecycleMixin  (__init__, shutdown)
```

Check that the public API is unchanged:

```bash
python -c "import sys; sys.path.insert(0,'output'); import vosk_gui; print([c.__name__ for c in vosk_gui.VoiceRecorder.__mro__]); print(vosk_gui.HOTKEY)"
```

Run the split example (needs `vosk`, `speech_recognition`, `keyboard` installed):

```bash
python output/vosk_gui.py
```

## Config keys (`buckets.<name>.json`)

| key | meaning |
|---|---|
| `source` | the monolith to split |
| `out_dir` | where the modules are written |
| `entrypoint` | name of the thin entrypoint (usually the original file name) |
| `cli_module` | file that receives the `if __name__ == "__main__":` tail |
| `class` | the class composed from mixins |
| `mixin_suffix` | suffix of generated mixin classes (default `Mixin`) |
| `default_bucket` | where unassigned atoms go |
| `tail_start` | 1-based line of the `if __name__ == "__main__":` block |
| `buckets` | `{"bucket": ["ATOM", ...]}` — atom names or method names |
| `doc` | one-line docstring for each generated module |
| `public_names` | names the outside world must still reach as `<entrypoint>.NAME` |
| `keep_imports` | imports to preserve even when unused (side effects, optional deps) |
| `shim_bucket` | module holding optional-dependency try/except fallbacks |
