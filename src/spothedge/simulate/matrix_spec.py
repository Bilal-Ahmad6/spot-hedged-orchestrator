"""Run-matrix specification: YAML -> a flat, deterministic list of cells.

A cell is one simulation: (slice, policy, parameter overrides, seed). The spec
is deliberately small - defaults, named interruption scenarios, named ablation
variants and per-slice grids - so that the whole pre-registered experiment is
readable in one file (experiments/configs/primary.yaml).

Every override is resolved here, not in the runner, so ``cell_inputs`` is the
single place that decides what a cell actually simulates. Unknown parameter
names are rejected for the same reason as in ``config.py``: a typo must not
silently fall back to a default and make two "different" cells identical.
"""

from __future__ import annotations

import itertools
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import yaml

from spothedge.config import Config, _snake
from spothedge.simulate.interruptions import InterruptionConfig

#: Cell parameters and where each one lands.
PRICE_PARAMS = {"discount": "spot_discount", "volatile": "volatile"}
POLICY_PARAMS = {
    "headroomH": "headroom_h",
    "policyQ": "loss_fraction_q",
    "leadTimeSeconds": "lead_time_seconds",
    "drainHeadroomVcpu": "drain_headroom_vcpu",
    "onDemandFloorVcpu": "on_demand_floor_vcpu",
    "onDemandFloorFraction": "on_demand_floor_fraction",
    "noticeSeconds": "notice_seconds",
}
INTERRUPTION_PARAMS = {
    "q": "correlated_q",
    "noticeSeconds": "notice_seconds",
    "abruptFraction": "abrupt_fraction",
}
SPECIAL_PARAMS = {"interruption", "variant", "policyOptions", "trace"}
KNOWN_PARAMS = set(PRICE_PARAMS) | set(POLICY_PARAMS) | set(INTERRUPTION_PARAMS) | SPECIAL_PARAMS
KNOWN_POLICIES = {"p0", "p1", "p2", "p3", "p3plus", "p3plus2"}


@dataclass(frozen=True, slots=True)
class Cell:
    """One simulation of the matrix."""

    slice: str
    policy: str
    seed: int
    params: Mapping[str, Any]
    #: Only the parameters this slice varies or fixes, used for the id and for
    #: grouping in the report (defaults are the same everywhere).
    varied: Mapping[str, Any]

    @property
    def cell_id(self) -> str:
        parts = [f"{key}={_fmt(value)}" for key, value in sorted(self.varied.items())]
        return "/".join([self.slice, self.policy, *parts, f"seed={self.seed}"])

    @property
    def group_id(self) -> str:
        """The cell id without the seed: seeds of one group are paired replicates."""

        return self.cell_id.rsplit("/seed=", 1)[0]


def _fmt(value: Any) -> str:
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


@dataclass(frozen=True)
class MatrixSpec:
    name: str
    base_config: str
    reference_workload: Mapping[str, Any]
    defaults: Mapping[str, Any]
    interruption_models: Mapping[str, Mapping[str, Any]]
    variants: Mapping[str, Mapping[str, Any]]
    slices: Mapping[str, Mapping[str, Any]]
    exemplar: Mapping[str, Any] = field(default_factory=dict)
    #: Named demand traces for the ``trace`` cell parameter. Each entry is
    #: ``{demandCsv: path}`` or ``{bootstrapSeed: k}`` (day-block bootstrap of
    #: the base config's trace). Cells without ``trace`` use the base trace.
    traces: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    path: str | None = None

    # --------------------------------------------------------------- expansion

    def cells(self, only: set[str] | None = None) -> list[Cell]:
        """Expand every slice into cells, in a stable order."""

        cells: list[Cell] = []
        for slice_name, body in self.slices.items():
            if only and slice_name not in only:
                continue
            fixed = dict(body.get("fixed") or {})
            grid = dict(body.get("grid") or {})
            keys = list(grid)
            for combo in itertools.product(*(grid[key] for key in keys)):
                varied = {**fixed, **dict(zip(keys, combo, strict=True))}
                params = self._resolve({**self.defaults, **varied})
                for policy in body["policies"]:
                    for seed in range(1, int(body["seeds"]) + 1):
                        cells.append(
                            Cell(
                                slice=slice_name,
                                policy=policy,
                                seed=seed,
                                params=params,
                                varied=varied,
                            )
                        )
        return cells

    def _resolve(self, params: dict[str, Any]) -> dict[str, Any]:
        """Apply a named variant on top of the cell's parameters."""

        variant = params.get("variant")
        if variant is None:
            return params
        overrides = dict(self.variants[variant])
        merged = {**params, **overrides}
        if "policyOptions" in overrides:
            merged["policyOptions"] = dict(overrides["policyOptions"])
        return merged

    def exemplar_cell(self) -> Cell | None:
        if not self.exemplar:
            return None
        varied = {k: v for k, v in self.exemplar.items() if k not in {"policy", "seed"}}
        return Cell(
            slice="exemplar",
            policy=self.exemplar["policy"],
            seed=int(self.exemplar.get("seed", 1)),
            params=self._resolve({**self.defaults, **varied}),
            varied=varied,
        )

    # ------------------------------------------------------------ resolution

    def cell_inputs(
        self, base: Config, cell: Cell
    ) -> tuple[Config, InterruptionConfig, dict[str, Any]]:
        """Resolve a cell to (config, interruption config, policy options)."""

        params = cell.params
        price = replace(
            base.price,
            **{field_: params[key] for key, field_ in PRICE_PARAMS.items() if key in params},
        )
        policy = replace(
            base.policy,
            **{field_: params[key] for key, field_ in POLICY_PARAMS.items() if key in params},
        )
        config = replace(base, price=price, policy=policy)

        scenario = self.interruption_models[params.get("interruption", "independent")]
        interruption_kwargs = {_snake(key): value for key, value in scenario.items()}
        interruption_kwargs.update(
            {field_: params[key] for key, field_ in INTERRUPTION_PARAMS.items() if key in params}
        )
        interruptions = InterruptionConfig(**interruption_kwargs)
        options = dict(params.get("policyOptions") or {})
        return config, interruptions, options


# ------------------------------------------------------------------- loading


def _require_mapping(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{where} must be a mapping")
    return dict(value)


def _check_params(params: Mapping[str, Any], where: str) -> None:
    unknown = set(params) - KNOWN_PARAMS
    if unknown:
        raise ValueError(f"unknown parameters in {where}: {sorted(unknown)}")


def parse_matrix_spec(data: Mapping[str, Any], path: str | None = None) -> MatrixSpec:
    data = _require_mapping(data, "matrix spec")
    allowed = {
        "name",
        "baseConfig",
        "referenceWorkload",
        "defaults",
        "interruptionModels",
        "variants",
        "slices",
        "exemplar",
        "traces",
    }
    unknown = set(data) - allowed
    if unknown:
        raise ValueError(f"unknown top-level keys: {sorted(unknown)}")

    defaults = _require_mapping(data.get("defaults", {}), "defaults")
    _check_params(defaults, "defaults")

    models = _require_mapping(data.get("interruptionModels", {}), "interruptionModels")
    for name, body in models.items():
        body = _require_mapping(body, f"interruptionModels.{name}")
        allowed_fields = set(InterruptionConfig.__dataclass_fields__)
        bad = {_snake(key) for key in body} - allowed_fields
        if bad:
            raise ValueError(f"unknown fields in interruptionModels.{name}: {sorted(bad)}")
        InterruptionConfig(**{_snake(k): v for k, v in body.items()})  # validates values

    variants = _require_mapping(data.get("variants", {}), "variants")
    for name, body in variants.items():
        _check_params(_require_mapping(body or {}, f"variants.{name}"), f"variants.{name}")

    traces = _require_mapping(data.get("traces", {}) or {}, "traces")
    for name, body in traces.items():
        body = _require_mapping(body, f"traces.{name}")
        if set(body) - {"demandCsv", "bootstrapSeed"} or len(body) != 1:
            raise ValueError(f"traces.{name} needs exactly one of demandCsv, bootstrapSeed")

    slices = _require_mapping(data.get("slices", {}), "slices")
    if not slices:
        raise ValueError("matrix spec has no slices")
    for name, body in slices.items():
        body = _require_mapping(body, f"slices.{name}")
        bad = set(body) - {"policies", "seeds", "grid", "fixed"}
        if bad:
            raise ValueError(f"unknown keys in slices.{name}: {sorted(bad)}")
        policies = body.get("policies") or []
        if not policies or set(policies) - KNOWN_POLICIES:
            raise ValueError(f"slices.{name}.policies must be a subset of {sorted(KNOWN_POLICIES)}")
        if int(body.get("seeds", 0)) < 1:
            raise ValueError(f"slices.{name}.seeds must be >= 1")
        grid = _require_mapping(body.get("grid", {}), f"slices.{name}.grid")
        fixed = _require_mapping(body.get("fixed", {}), f"slices.{name}.fixed")
        _check_params(grid, f"slices.{name}.grid")
        _check_params(fixed, f"slices.{name}.fixed")
        for key, values in grid.items():
            if not isinstance(values, list) or not values:
                raise ValueError(f"slices.{name}.grid.{key} must be a non-empty list")
        for key, value in {**fixed, **{k: v for k, vs in grid.items() for v in vs}}.items():
            if key == "interruption" and value not in models:
                raise ValueError(f"slices.{name}: unknown interruption scenario {value!r}")
            if key == "variant" and value not in variants:
                raise ValueError(f"slices.{name}: unknown variant {value!r}")
            if key == "trace" and value not in traces:
                raise ValueError(f"slices.{name}: unknown trace {value!r}")

    exemplar = _require_mapping(data.get("exemplar", {}) or {}, "exemplar")
    if exemplar:
        _check_params(
            {k: v for k, v in exemplar.items() if k not in {"policy", "seed"}}, "exemplar"
        )

    return MatrixSpec(
        name=str(data.get("name", "matrix")),
        base_config=str(data.get("baseConfig", "configs/base.yaml")),
        reference_workload=_require_mapping(data.get("referenceWorkload", {}), "referenceWorkload"),
        defaults=defaults,
        interruption_models=models,
        variants=variants,
        slices=slices,
        exemplar=exemplar,
        traces=traces,
        path=path,
    )


def load_matrix_spec(path: str | Path) -> MatrixSpec:
    path = Path(path)
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    return parse_matrix_spec(data, path=str(path))
