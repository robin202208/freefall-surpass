"""Run Freefall on OSWorld 2.1 tasks and call OSWorld's official evaluator.

    python -m benchmarks.osworld.run \
      --osworld-root /path/to/OSWorld-V2 \
      --meta-path /path/to/OSWorld-V2/evaluation_examples/test_v2.json \
      --limit 10 --provider openai:MODEL --decider local \
      --provider-name docker --out-dir results/osworld-v2.1-baseline

The task classes, assets and VM are supplied by a checked-out, release-pinned
OSWorld-V2 `osworld-v2.1` tree.  This script never grades a task itself: it
only calls the official evaluator and stores its answer verbatim.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import importlib
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from .record import TaskResult, score_to_float, summarize, write_report

RELEASE = "osworld-v2.1"


def _default_meta(osworld_root: Path) -> Path:
    return osworld_root / "evaluation_examples" / "test_v2.json"


def _import_osworld(root: Path):
    """Import OSWorld's own code without vendoring or copying it into Freefall."""
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    # Relative paths in OSWorld (cache, mock websites, evaluator assets) are
    # rooted at the benchmark checkout.  Keep cwd deterministic for a run.
    os.chdir(root)
    return importlib.import_module("desktop_env.desktop_env").DesktopEnv, importlib.import_module("task_loader")


def _safe_id(task_id: str) -> str:
    keep = "".join(c if c.isalnum() or c in "-_." else "_" for c in str(task_id))[:100]
    return keep or "task"


def _task_get(task: Any, key: str, default: Any = None) -> Any:
    if isinstance(task, dict):
        return task.get(key, default)
    return getattr(task, key, default)


def _load_task_list(args: argparse.Namespace, root: Path, loader) -> list[Any]:
    """Tasks from explicit files and/or the official v2.1 task list."""
    tasks: list[Any] = []
    for name in args.task_file or []:
        tasks.append(loader.load_task_from_file(str(Path(name).resolve())))
    if not args.meta_path and not args.task_file:
        default_meta = _default_meta(root)
        if default_meta.is_file():
            args.meta_path = str(default_meta)
    if args.meta_path:
        meta = json.loads(Path(args.meta_path).read_text(encoding="utf-8"))
        if isinstance(meta, dict):
            ids = meta.get("tasks", [])
        elif isinstance(meta, list):
            ids = meta
        else:
            raise ValueError("--meta-path must contain a list or an object with a `tasks` list")
        if args.task_id:
            ids = [task_id for task_id in ids if str(task_id) in {str(x) for x in args.task_id}]
        start = max(0, int(args.start))
        stop = None if args.limit is None else start + max(0, int(args.limit))
        ids = ids[start:stop]
        base = Path(args.tasks_base).resolve() if args.tasks_base else root / "evaluation_examples"
        for task_id in ids:
            tasks.append(loader.load_task_config(None, task_id=str(task_id), base_dir=str(base), eval_version="v2"))
    elif args.task_id and not args.task_file:
        raise SystemExit("--task-id needs --meta-path")
    if not args.task_file and not args.meta_path:
        raise SystemExit("give --task-file or --meta-path (OSWorld 2.1 task list)")
    return tasks


def _git(value: list[str], root: Path) -> str | None:
    try:
        return subprocess.check_output(["git", "-C", str(root), *value], text=True, timeout=5).strip()
    except Exception:
        return None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--osworld-root", required=True, help="checkout of xlang-ai/OSWorld-V2 at osworld-v2.1")
    parser.add_argument("--meta-path", help="official task list (default: evaluation_examples/test_v2.json)")
    parser.add_argument("--tasks-base", help="evaluation_examples directory (default: <root>/evaluation_examples)")
    parser.add_argument("--task-file", action="append", default=[], help="a .py task class or .json task; repeatable")
    parser.add_argument("--task-id", action="append", default=[], help="only these ids from --meta-path; repeatable")
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--provider", help="Freefall provider spec; default: config/environment")
    parser.add_argument("--decider", help="Freefall decider spec; default: config/environment")
    parser.add_argument("--config", help="Freefall TOML config")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--max-turns", type=int, default=500)
    parser.add_argument("--max-seconds", type=float, default=3600.0)
    parser.add_argument("--fps", type=float, default=4.0)
    parser.add_argument("--max-edge", type=int, default=1280)
    parser.add_argument("--confirm-policy", choices=["deny", "allow"], default="deny")
    parser.add_argument("--confirmations", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument(
        "--require-evidence",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="require a passing expect about a frame newer than the last action before done",
    )
    parser.add_argument("--platform", choices=["linux", "windows", "macos"], default="linux")
    parser.add_argument("--pause", type=float, default=0.0, help="seconds OSWorld waits after every posted command")
    parser.add_argument("--frames-per-turn", type=int, default=1)
    parser.add_argument("--provider-name", default="docker", help="OSWorld provider (docker, aws, ...)")
    parser.add_argument("--region", default=None)
    parser.add_argument("--path-to-vm", default=None)
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--screen-width", type=int, default=1920)
    parser.add_argument("--screen-height", type=int, default=1080)
    parser.add_argument("--enable-proxy", action="store_true")
    parser.add_argument(
        "--client-password", default=os.environ.get("OSWORLD_CLIENT_PASSWORD", "osworld-public-evaluation")
    )
    parser.add_argument("--no-evaluate", action="store_true", help="debug only: do not call the official evaluator")
    return parser


def _runtime_settings(args: argparse.Namespace, cfg, out_dir: Path, index: int, task_id: str) -> dict[str, Any]:
    return {
        "fps": args.fps,
        "max_edge": args.max_edge,
        "max_turns": args.max_turns,
        "max_seconds": args.max_seconds,
        "frames_per_turn": args.frames_per_turn,
        "confirm_policy": args.confirm_policy,
        "confirmations": args.confirmations,
        "require_evidence": bool(args.require_evidence),
        "platform": args.platform,
        "pause_s": args.pause,
        "trace_dir": str(out_dir / "traces" / f"{index:03d}-{_safe_id(task_id)}"),
        "log_file": str(out_dir / "logs" / f"{index:03d}-{_safe_id(task_id)}.log"),
        "risk_threshold": cfg.risk_threshold,
        "risk_timeout_s": cfg.risk_timeout_s,
        "risk_check": cfg.risk_check,
        "risk_fast_path": cfg.risk_fast_path,
    }


async def _amain(args: argparse.Namespace) -> int:
    root = Path(args.osworld_root).expanduser().resolve()
    out_dir = Path(args.out_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "logs").mkdir(exist_ok=True)

    DesktopEnv, loader = _import_osworld(root)
    freefall_src = Path(__file__).resolve().parents[2] / "src"
    if str(freefall_src) not in sys.path:
        sys.path.insert(0, str(freefall_src))
    from freefall import __version__ as freefall_version
    from freefall.config import load_config
    from freefall.decide import get_decider
    from freefall.providers import get_provider

    overrides = {}
    if args.provider:
        overrides["provider"] = args.provider
    if args.decider:
        overrides["decider"] = args.decider
    cfg = load_config(args.config, overrides)
    provider = get_provider(cfg.provider, cfg)
    decider = get_decider(cfg.decider, cfg)

    manifest_path = root / "benchmark_releases" / f"{RELEASE}.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.is_file() else {}
    meta: dict[str, Any] = {
        "release": manifest.get("release") or RELEASE,
        "osworld_root": str(root),
        "osworld_commit": _git(["rev-parse", "HEAD"], root),
        "osworld_tag": _git(["describe", "--tags", "--exact-match"], root),
        "freefall_version": freefall_version,
        "provider": provider.name,
        "decider": getattr(decider, "name", cfg.decider),
        "confirm_policy": args.confirm_policy,
        "confirmations": args.confirmations,
        "require_evidence": bool(args.require_evidence),
        "osworld_provider": args.provider_name,
        "max_turns": args.max_turns,
        "max_seconds": args.max_seconds,
        "fps": args.fps,
        "python": platform.python_version(),
        "started_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    }

    tasks = _load_task_list(args, root, loader)
    if not tasks:
        raise SystemExit("no tasks loaded")
    if args.require_evidence and getattr(decider, "name", "") == "local":
        print(
            "warning: the local decider answers 0.5 to step_done, so it cannot verify expect claims. "
            "Use a real decision backend, or pass --no-require-evidence for a smoke run."
        )
    print(f"OSWorld {meta['release']} · {len(tasks)} task(s) · Freefall {freefall_version} · {provider.name}")
    if manifest and int(manifest.get("task_hash_manifest", {}).get("task_count", 0)) not in (0, 108):
        print(f"warning: release manifest task_count is {manifest['task_hash_manifest']['task_count']}")

    env_args = dict(
        provider_name=args.provider_name,
        region=args.region,
        path_to_vm=args.path_to_vm,
        action_space="pyautogui",
        screen_size=(args.screen_width, args.screen_height),
        headless=args.headless,
        require_a11y_tree=False,
        enable_proxy=args.enable_proxy,
        client_password=args.client_password,
        cache_dir=str(out_dir / "cache"),
    )
    env = DesktopEnv(**env_args)
    results: list[TaskResult] = []
    try:
        from .bridge import OSWorldRuntime

        for index, task in enumerate(tasks):
            task_id = str(_task_get(task, "id") or index)
            instruction = str(_task_get(task, "instruction") or "")
            print(f"\n[{index + 1}/{len(tasks)}] {task_id}: {instruction[:120]}")
            reset_started = time.monotonic()
            try:
                if callable(getattr(task, "get_phases", None)):
                    raise NotImplementedError(
                        "OSWorld MultiPhaseTask is not supported by this harness yet; "
                        "run it with OSWorld's own runner or exclude it from this slice"
                    )
                await asyncio.to_thread(env.reset, task_config=task)
                runtime = OSWorldRuntime(
                    env,
                    provider=provider,
                    decider=decider,
                    runtime_settings=_runtime_settings(args, cfg, out_dir, index, task_id),
                )
                try:
                    result = await runtime.run(task_id, instruction, seed=args.seed)
                finally:
                    runtime.close()
                result.provider = provider.name
                result.model = provider.name
                if not args.no_evaluate:
                    evaluation = await asyncio.to_thread(env.evaluate)
                    result.evaluation = evaluation
                    result.score = score_to_float(evaluation)
                    result.full_success = result.score is not None and result.score >= 1.0
            except Exception as exc:
                result = TaskResult(
                    task_id=task_id,
                    instruction=instruction,
                    seed=args.seed,
                    status="error",
                    error=f"{type(exc).__name__}: {exc}"[:500],
                    duration_s=time.monotonic() - reset_started,
                    osworld_steps=len(getattr(env, "action_history", []) or []),
                )
            results.append(result)
            write_report(out_dir / "report.json", results, {**meta, "tasks_loaded": len(tasks)})
            print(
                f"  status={result.status} score={result.score} full={result.full_success} "
                f"time={result.duration_s:.1f}s turns={result.turns} commands={result.commands}"
            )
    finally:
        env.close()
        write_report(out_dir / "report.json", results, {**meta, "tasks_loaded": len(tasks)})
    summary = summarize(results).to_dict()
    print("\nSummary:", json.dumps(summary, ensure_ascii=False))
    print("Report:", out_dir / "report.json")
    return 0 if all(r.status == "done" for r in results) else 1


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return asyncio.run(_amain(args))


if __name__ == "__main__":
    raise SystemExit(main())
