"""Parallel, resumable execution of a run matrix.

Design constraints, in order of importance:

1. **Results must not depend on scheduling.** Each cell builds its own policy,
   RNG and simulation from (config, seed); workers share nothing mutable. The
   output order in ``results.jsonl`` varies, the content does not - the report
   sorts by cell id.
2. **A crash must not cost the matrix.** Rows are appended and flushed as cells
   finish; re-running the same command skips every cell id already present.
   A cell that raises is written to ``errors.jsonl`` and the run continues.
3. **Every row is self-describing.** It carries the resolved parameters, the
   trace hash and the git commit, so a row can be audited without the spec.

Each worker loads the base config and the 43,200-row trace once (process
initializer), not once per cell.
"""

from __future__ import annotations

import json
import os
import platform
import sys
import time
import traceback
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np

from spothedge.config import Config, load_config
from spothedge.simulate.matrix_spec import Cell, MatrixSpec, load_matrix_spec
from spothedge.simulate.runner import git_sha, load_demand, sha256_file, simulate

HOURS_PER_MONTH = 730.0

# Per-process state, populated by ``_init_worker``.
_WORKER: dict[str, Any] = {}


def load_traces(spec: MatrixSpec, base: Config, days: int | None) -> dict[str, tuple]:
    """``{trace name: (demand array, sha256)}``; ``None`` is the base trace."""

    import hashlib

    from spothedge.trace import day_block_bootstrap

    demand_path = Path(base.workload.demand_csv)
    base_demand = load_demand(demand_path, days=days)
    traces: dict[str | None, tuple] = {None: (base_demand, sha256_file(demand_path))}
    for name, body in spec.traces.items():
        if "demandCsv" in body:
            path = Path(body["demandCsv"])
            traces[name] = (load_demand(path, days=days), sha256_file(path))
        else:
            # Bootstrap the full trace, then truncate, so a short smoke run
            # (``--days``) sees the first days of the same bootstrap.
            full = load_demand(demand_path)
            values = day_block_bootstrap(full, int(body["bootstrapSeed"]))
            digest = hashlib.sha256(values.tobytes()).hexdigest()
            if days is not None:
                values = values[: days * 1440]
            traces[name] = (values, digest)
    return traces


def _init_worker(spec_path: str, days: int | None) -> None:
    spec = load_matrix_spec(spec_path)
    base = load_config(spec.base_config)
    traces = load_traces(spec, base, days)
    _WORKER.update(spec=spec, base=base, traces=traces)


def summarise_result(result: dict, horizon_hours: float) -> dict:
    """Flatten a ``SimulationResult.to_dict()`` into report-ready metrics."""

    recovery = result.pop("recovery_seconds", []) or []
    reschedule = result.pop("reschedule_seconds", []) or []
    metrics = dict(result)
    metrics["monthly_cost_usd"] = result["cost_usd"] / horizon_hours * HOURS_PER_MONTH
    metrics["violation_minutes"] = result["violation_seconds"] / 60.0
    metrics["recovery_count"] = len(recovery)
    metrics["recovery_mean_s"] = float(np.mean(recovery)) if recovery else None
    metrics["recovery_p95_s"] = float(np.percentile(recovery, 95)) if recovery else None
    metrics["recovery_max_s"] = float(np.max(recovery)) if recovery else None
    metrics["reschedule_mean_s"] = float(np.mean(reschedule)) if reschedule else None
    metrics["reschedule_max_s"] = float(np.max(reschedule)) if reschedule else None
    return metrics


def run_cell(
    spec: MatrixSpec,
    base: Config,
    demand: np.ndarray,
    demand_sha: str,
    cell: Cell,
    timeseries: bool = False,
) -> tuple[dict, Any]:
    """Simulate one cell; return its result row (and the Simulation object)."""

    started = time.perf_counter()
    config, interruptions, options = spec.cell_inputs(base, cell)
    result, simulation = simulate(
        config,
        demand,
        policy_name=cell.policy,
        interruptions=interruptions,
        seed=cell.seed,
        policy_options=options or None,
        **({"timeseries": True} if timeseries else {}),
    )
    horizon_hours = len(demand) / 60.0
    row = {
        "cell_id": cell.cell_id,
        "group_id": cell.group_id,
        "slice": cell.slice,
        "policy": cell.policy,
        "seed": cell.seed,
        "varied": dict(cell.varied),
        "params": dict(cell.params),
        "interruptions": asdict(interruptions),
        "demand_sha256": demand_sha,
        "horizon_hours": horizon_hours,
        "metrics": summarise_result(result.to_dict(), horizon_hours),
        "wall_seconds": round(time.perf_counter() - started, 3),
    }
    return row, simulation


def _worker_run(cell: Cell) -> dict:
    try:
        demand, digest = _WORKER["traces"][cell.params.get("trace")]
        row, _ = run_cell(_WORKER["spec"], _WORKER["base"], demand, digest, cell)
        return {"ok": True, "row": row}
    except Exception as exc:  # noqa: BLE001 - one bad cell must not stop the matrix
        return {
            "ok": False,
            "cell_id": cell.cell_id,
            "error": f"{type(exc).__name__}: {exc}",
            "traceback": traceback.format_exc(),
        }


def run_exemplar(spec: MatrixSpec, out_dir: Path, days: int | None = None) -> Path | None:
    """Run the spec's exemplar cell once with a per-tick time series.

    Figures (c), (e) and (f) need tick-level data that would be far too large to
    keep for 2,820 cells, so exactly one designated run records it. Skipped when
    the output already exists (resumable like the matrix).
    """

    cell = spec.exemplar_cell()
    if cell is None:
        return None
    target = out_dir / "exemplar"
    series_path = target / "timeseries.csv.gz"
    if series_path.exists():
        return series_path
    base = load_config(spec.base_config)
    demand_path = Path(base.workload.demand_csv)
    demand = load_demand(demand_path, days=days)
    row, simulation = run_cell(spec, base, demand, sha256_file(demand_path), cell, timeseries=True)
    target.mkdir(parents=True, exist_ok=True)
    simulation.timeseries_frame().to_csv(series_path, index=False, compression="gzip")
    (target / "row.json").write_text(json.dumps(row, indent=2), encoding="utf-8")
    print(f"  exemplar {cell.cell_id} -> {series_path}")
    return series_path


def completed_ids(results_path: Path) -> set[str]:
    """Cell ids already present in ``results.jsonl`` (tolerates a torn last line)."""

    if not results_path.exists():
        return set()
    done: set[str] = set()
    with results_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                done.add(json.loads(line)["cell_id"])
            except (json.JSONDecodeError, KeyError):
                continue  # partial write from an interrupted run; it will be redone
    return done


def _manifest(spec: MatrixSpec, spec_path: Path, total: int, workers: int, days) -> dict:
    return {
        "name": spec.name,
        "spec": str(spec_path),
        "spec_sha256": sha256_file(spec_path),
        "base_config": spec.base_config,
        "git_sha": git_sha(),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "workers": workers,
        "days_override": days,
        "cells_total": total,
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def run_matrix(
    spec_path: Path,
    out_dir: Path,
    workers: int | None = None,
    slices: set[str] | None = None,
    limit: int | None = None,
    days: int | None = None,
    dry_run: bool = False,
) -> int:
    """Run every not-yet-completed cell of the matrix; return an exit code."""

    spec = load_matrix_spec(spec_path)
    cells = spec.cells(only=slices)
    out_dir.mkdir(parents=True, exist_ok=True)
    results_path = out_dir / "results.jsonl"
    errors_path = out_dir / "errors.jsonl"

    done = completed_ids(results_path)
    todo = [cell for cell in cells if cell.cell_id not in done]
    if limit is not None:
        todo = todo[:limit]

    counts: dict[str, int] = {}
    for cell in cells:
        counts[cell.slice] = counts.get(cell.slice, 0) + 1
    print(f"matrix {spec.name}: {len(cells)} cells {counts}")
    print(
        f"  already done {len(cells) - len([c for c in cells if c.cell_id not in done])}, "
        f"to run now {len(todo)}"
    )
    full_run = slices is None and limit is None
    if dry_run:
        return 0
    if not todo:
        if full_run:
            run_exemplar(spec, out_dir, days)
        return 0

    workers = workers or max(1, (os.cpu_count() or 2) - 1)
    (out_dir / "manifest.json").write_text(
        json.dumps(_manifest(spec, spec_path, len(cells), workers, days), indent=2),
        encoding="utf-8",
    )

    started = time.perf_counter()
    finished = failed = 0
    # Longest cells first (P3 is ~2x slower) so the tail of the run stays parallel.
    todo.sort(key=lambda cell: 0 if cell.policy.startswith("p3") else 1)

    with (
        ProcessPoolExecutor(
            max_workers=workers,
            initializer=_init_worker,
            initargs=(str(spec_path), days),
        ) as pool,
        results_path.open("a", encoding="utf-8") as results,
        errors_path.open("a", encoding="utf-8") as errors,
    ):
        queue = iter(todo)
        pending = set()
        # Keep a bounded number of futures in flight so memory stays flat.
        for cell in queue:
            pending.add(pool.submit(_worker_run, cell))
            if len(pending) >= workers * 2:
                break
        while pending:
            complete, pending = wait(pending, return_when=FIRST_COMPLETED)
            for future in complete:
                outcome = future.result()
                if outcome["ok"]:
                    results.write(json.dumps(outcome["row"]) + "\n")
                    results.flush()
                    finished += 1
                else:
                    errors.write(json.dumps(outcome) + "\n")
                    errors.flush()
                    failed += 1
                    print(f"  ERROR {outcome['cell_id']}: {outcome['error']}", file=sys.stderr)
                next_cell = next(queue, None)
                if next_cell is not None:
                    pending.add(pool.submit(_worker_run, next_cell))
            total_done = finished + failed
            if total_done % 20 == 0 or not pending:
                elapsed = time.perf_counter() - started
                rate = total_done / elapsed if elapsed else 0.0
                remaining = (len(todo) - total_done) / rate if rate else 0.0
                print(
                    f"  {total_done}/{len(todo)} cells  {failed} errors  "
                    f"{elapsed / 60:.1f} min elapsed  ~{remaining / 60:.0f} min left",
                    flush=True,
                )

    if full_run:
        run_exemplar(spec, out_dir, days)
    print(f"matrix done: {finished} ok, {failed} errors -> {results_path}")
    return 0 if failed == 0 else 1
