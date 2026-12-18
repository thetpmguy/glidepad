# Comparing desktop command formats

These historical results compare the local JSON decoder and a separately supplied DSL parser on the same scripted inputs.

| Decoder | Completed replays | Exact action matches | Command lines | UTF-8 bytes |
| --- | ---: | ---: | ---: | ---: |
| Glidepad JSON | 8/8 | 28/28 | 28 | 847 |
| External DSL | 8/8 | 28/28 | 50 | 521 |

Both decoders preserved all tested actions. The DSL representation used fewer bytes. See the [per-trial report](reference.json).

## Reproduce

Run from the repository root on a machine with Python 3.11+, Pillow, Tesseract with English data, and the DejaVu Sans font. The reference run used Python 3.12.14, Pillow 13.0.0 and Tesseract 5.5.0. Font and OCR changes can affect the shared input.

The standalone parser is an external input, excluded from this repository. If you have a local copy from revision `77289c7704402a43969a4729503c250cef0c689d`, review that file before running the comparison. The script checks its SHA-256 digest before executing the supplied code.

```sh
folder=$(mktemp -d)
python -m comparison /path/to/dsl.py > "$folder/output.json"
diff -u comparison/reference.json "$folder/output.json"
```

Use `--seeds 10` to try more layouts. The default uses seeds 0 and 1.

## What was measured

1. The [task-specific OCR script](../benchmarks/baselines.py) reads [simulated screens](../benchmarks/world.py) to pin one project, archive another, save a draft, or change a notification preference. It produces one trace per task and layout with at most 12 actions.
2. For each trace, the comparison creates two fresh simulated desktops. Glidepad uses its JSON decoding and validation path. The external decoder uses `parse_stream` with a complete newline-terminated command group per action. A local adapter converts parsed commands to the simulator's common input format. An absolute move plus click counts as one click, hold plus release as one key, and scroll signs follow each project's convention.
3. The simulator checks the saved state. The report also counts exact action matches and serialized command sizes, using compact JSON and a final LF for both formats. These are application payload bytes, excluding prompts, screenshots, and network overhead.

This tests command decoding on valid traces only. No model was asked to choose an action, and no microphone, operating system input, approval interface, or streaming performance was tested. The numbers cannot establish that either product is faster, safer or more capable. For comparing model-driven planning on these screens, use [the planner suite](../benchmarks/README.md).
