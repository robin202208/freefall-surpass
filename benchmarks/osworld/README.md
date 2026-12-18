# OSWorld 2.1 evaluation harness

This is the first, deliberately small, public benchmark harness for Freefall. It runs the
real Freefall planner loop against an official OSWorld `DesktopEnv` and stores OSWorld's
own evaluator result verbatim. It does not re-implement a grader.

The path it fixes:

- no hand-picked fixture tasks;
- no simulated screenshots or injected model latency for the capability score;
- every run records its model, seed, command count, safety confirmations, wall time,
  token usage (when the provider reports it) and the raw evaluator result;
- failures stay in `report.json`, not only in logs.

## Prerequisites

1. A checkout of [`xlang-ai/OSWorld-V2`](https://github.com/xlang-ai/OSWorld-V2) at tag
   `osworld-v2.1`, with its own dependencies installed (`uv sync --frozen`), its release
   assets, task classes and webs/VM provider configured. Follow the official
   [public evaluation guide](https://github.com/xlang-ai/OSWorld-V2/blob/osworld-v2.1/docs/PUBLIC_EVALUATION_GUIDELINE_v2.1.md).
   The gated task classes and assets require accepting the Hugging Face dataset terms.
2. A working OSWorld provider: Docker (KVM on a Linux host) or AWS (see that guide).
   The runner passes `--provider-name`, `--region`, `--path-to-vm`, `--headless` and the
   screen size to `DesktopEnv`.
3. Run from this Freefall checkout with its Python environment. Example:

```sh
cd /path/to/freefall
PYTHONPATH=src python -m benchmarks.osworld.run --help
```

## Run a first smoke task

Set OSWorld's provider environment exactly as its guide says (for example AWS keys,
security group, subnet, or a Docker provider on Linux). Then, inside Freefall's `.venv`:

```sh
PYTHONPATH=src python -m benchmarks.osworld.run \
  --osworld-root /path/to/OSWorld-V2 \
  --task-id 001 \
  --provider openai:YOUR_MODEL \
  --decider openai:YOUR_DECIDER_MODEL \
  --provider-name docker \
  --out-dir results/osworld-v2.1-smoke
```

- `--task-id 001` selects from the official `evaluation_examples/test_v2.json` task list.
- Without `--task-id`, `--limit N`, all loaded tasks are run.
- `--task-file path/to/task_001.py` runs a downloaded task class directly.
- `--provider-name aws --region us-east-1 --path-to-vm ...` uses OSWorld's AWS provider.
- `--max-turns 500 --max-seconds 3600` are the per-task limits, and `report.json` records
  them in `meta`; state any changed limit next to a result.
- `--fps 4` is the capture rate. 30 FPS gives a different latency measurement; see below.
- `--confirm-policy deny` (default) declines every safety confirmation. `allow` simulates
  an operator who approves all of them. **A result is only comparable when the policy is
  stated.**
- `--confirmations` keeps Freefall's default safety gate; `--no-confirmations` mirrors the
  config option that turns confirmations off (quit/close exceptions still apply).
- `--require-evidence` (default on) requires a passing `expect "..."` about a frame newer
  than the last mutating action before `done` is accepted. The local decider answers 0.5
  to `step_done`, so **it cannot verify an expect claim** — use a real decision backend
  or pass `--no-require-evidence` for a smoke run only. State which mode was used.

## Output

```
out-dir/
  report.json                  # meta, summary, every TaskResult
  logs/<index>-<task>.log      # Freefall's own planner log
  traces/<index>-<task>/       # Freefall JSONL telemetry (typed text lives here; keep private)
  cache/                       # OSWorld's task cache
```

`TaskResult` fields are defined in `record.py`. `report.json` also includes:

- `summary.tasks`, `full_success` (only `official_score >= 1.0`), `success_rate`,
  `mean_score` (partial credit), median duration, command count, confirmations, tokens;
- each task's raw `evaluation` object and `score`;
- each action's Freefall timing record;
- each recorded `expect` evidence item: claim, verifier backend, confidence, frame seq,
  frame digest and time.

If `env.evaluate()` returns a dict with `score`, that value is used. A float is used as-is.
Anything else becomes `score: null`, never a successful score.

## What this harness is and is not (read before quoting a number)

This MVP intentionally measures the **Freefall brain loop with screenshots and pointer
commands** running in the OSWorld VM. It does **not** yet:

- send Accessibility element tables, so it is a conservative pixel-only Freefall baseline.
  The real macOS Freefall app can use AX elements and background actions;
- drive the macOS native client/overlay or voice mode;
- support OSWorld `MultiPhaseTask` (those tasks exit with a clear unsupported error);
- print a binary success metric unless OSWorld's own evaluation returns one;
- make a direct comparison to OpenAI Skydive. Skydive is a different product with its own
  published setup; start with the **same OSWorld 2.1 protocol** and publish conditions.

Do not report simulated `bench_speed` timings as OSWorld capability. Do not call a partial
score a pass. Do not compare a `--confirm-policy allow` run with one using `deny` without
saying so.

## Verification without a VM

The pieces that do not need OSWorld are covered by

```sh
PYTHONPATH=src python -m pytest tests/test_osworld_benchmark.py
```

The tests exercise the real `Brain`, `Executor`, safety gate, fake provider/decider and
an in-memory fake controller. They do not prove a real VM round-trip; that row must be
filled in by an actual provider run before claiming a public baseline.

## Next work

- run the first real smoke task and commit its report (or a redacted copy) plus exact
  release/commit/help output;
- add AX element tables to the bridge (path: `ax.elements` after each frame);
- add multi-phase task support from OSWorld's own runner;
- add latency marks for screen change → first command → guest acknowledgement;
- add a task-set declaration and comparison table separate from `BENCHMARKS.md`.
