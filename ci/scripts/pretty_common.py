# SPDX-FileCopyrightText: Copyright (C) 2025 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Shared helpers for the pretty_* CI report scripts."""

import os
import re
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Tuple

# Columns that identify a row rather than measure it.
NON_METRIC_COLUMNS = {"Commit", "Date", "Test Path", "Test", "Checks", "Bench"}


class Metric(NamedTuple):
    """What a recorded metric measures, as the CSV does not say.

    `higher_is_better` is None for a figure that is neither better nor worse
    when it moves: an input size a test reports, or a norm held to 1.
    """

    unit: str
    higher_is_better: Optional[bool]


# Every metric the tests record. A metric missing here is reported without a
# unit and without a verdict on its moves.
METRICS = {
    "Latency": Metric("µs", False),
    "Latency MAD": Metric("µs", None),
    "Dispatch latency": Metric("µs", None),
    "CPU wait": Metric("µs", None),
    "Bandwidth": Metric("GB/s", True),
    "Throughput": Metric("GOP/s", True),
    "TTFT": Metric("s", False),
    "TPS": Metric("tokens/s", True),
    "GenerateTPS": Metric("tokens/s", True),
    "StreamTPS": Metric("tokens/s", True),
    "DeepTPS": Metric("tokens/s", True),
    "DeepPromptSeconds": Metric("s", False),
    "Cosine": Metric("", True),
    "Worst cosine": Metric("", True),
    "Exact": Metric("", True),
    "DeepTop1": Metric("", True),
    "DeepPromptTop1": Metric("", True),
    "DivergesAt": Metric("tokens", True),
    "MeanKL": Metric("", False),
    "MaxKL": Metric("", False),
    "P90KL": Metric("", False),
    "DeepKL": Metric("", False),
    "DeepPromptKL": Metric("", False),
    "Top1Mismatches": Metric("", False),
    "DifferingTokens": Metric("", False),
    "DifferingRuns": Metric("", False),
    "Relative error": Metric("", False),
    "Norm": Metric("", None),
    "Tokens": Metric("tokens", None),
}
UNKNOWN_METRIC = Metric("", None)

# A metric whose figure is another's spread: a latency's MAD over its timed calls.
SPREADS = {"Latency": "Latency MAD"}
# A figure computed from another's median carries that one's relative spread.
RELATIVE_SPREADS = {"Bandwidth": "Latency", "Throughput": "Latency"}

# The units of a timing, whose figure depends on the NPU's power mode.
TIMED_UNITS = {"µs", "GB/s", "GOP/s", "s", "tokens/s"}


def provenance_fields(line: str) -> Dict[str, str]:
    """Split ``"commit abc | pmode turbo | host bench-3"`` into its fields.

    The line is mlir-aie's ``aie.utils.benchmark.provenance``, which the root
    conftest records in each row; this reads it as mlir-aie's kernel checks do.
    """
    fields = {}
    for part in (line or "").split(" | "):
        key, _, value = part.strip().partition(" ")
        if key and value:
            fields[key] = value
    return fields


def spread(row: Dict[str, str], metric: str) -> Optional[float]:
    """Return a run's ± spread of ``metric``: its MAD, or a rate's share of the latency's."""
    if metric in SPREADS:
        return try_parse_float(row.get(SPREADS[metric] + MEAN_SUFFIX))
    base = RELATIVE_SPREADS.get(metric)
    if base is None:
        return None
    mad, median, value = (
        try_parse_float(row.get(column + MEAN_SUFFIX))
        for column in (SPREADS[base], base, metric)
    )
    if mad is None or not median or value is None:
        return None
    return value * mad / median


def comparable(curr: Dict[str, str], prev: Dict[str, str], metric: str) -> bool:
    """Whether two runs' figures of ``metric`` can be compared.

    A timing is compared only between runs the NPU measured in one power mode.
    """
    if METRICS.get(metric, UNKNOWN_METRIC).unit not in TIMED_UNITS:
        return True
    modes = [
        provenance_fields(row.get("Provenance")).get("pmode") for row in (curr, prev)
    ]
    return modes[0] == modes[1]


# Every metric is written out as mean, median, min, max and stddev. Reports and
# charts track the mean.
MEAN_SUFFIX = " (mean)"

# Rows written before the 'Test Path' column existed name no operator.
UNKNOWN_OPERATOR = "(unknown)"

# The results branch stores one directory per architecture and suite. The
# workflow that benchmarks each one names its artifact after the pair.
ARCHS = ["krackan", "phoenix"]
SUITES = ["small", "extensive", "examples", "nightly"]

# What each suite holds, for a reader of the report.
SUITE_LABELS = {
    "small": "Operators",
    "extensive": "Operators, extensive",
    "examples": "Applications",
    "nightly": "Applications, nightly",
}

# What a suite's report names each row's benchmark.
SUITE_SUBJECTS = {
    "small": "Operator",
    "extensive": "Operator",
    "examples": "Model",
    "nightly": "Model",
}

# A pull request runs the default and the example suites. The extensive and
# nightly suites run on a trunk branch alone, so no pull request reports them.
PR_SUITES = ["small", "examples"]


def results_dir(arch: str, suite: str) -> str:
    """Name the results branch directory holding one suite's CSVs."""
    return f"{arch}/{suite}"


def suite_label(arch: str, suite: str) -> str:
    """Name a suite for a reader."""
    return f"{arch.capitalize()} - {SUITE_LABELS.get(suite, suite)}"


def split_test_path(test_path: str) -> Tuple[str, str]:
    """Split a 'Test Path' value of the form 'dir/.../test.py::funcname'.

    Returns the pair (directory, funcname), with ('', '') style fallbacks if
    parts are missing.
    """
    if "::" in test_path:
        file_part, func = test_path.split("::", 1)
    else:
        file_part, func = test_path, ""
    directory = os.path.dirname(file_part).rstrip("/")
    return directory, func


def display_name(func: str, params: str, fallback: str = "?") -> str:
    """Build a 'funcname[params]' display string with sensible fallbacks."""
    if func and params:
        return f"{func}[{params}]"
    if func:
        return func
    return params or fallback


def parse_checks(checks: str) -> Tuple[int, int]:
    """Parse a 'p/n' checks string into (passed, total).

    Returns (0, 0) on malformed input.
    """
    if not checks:
        return 0, 0
    try:
        p, n = map(int, checks.split("/"))
        return p, n
    except (ValueError, AttributeError):
        return 0, 0


def status_emoji(passed: int, total: int, partial: bool = True) -> str:
    """Render pass/fail status as an emoji.

    - ✅ when all checks pass
    - ❌ when none pass
    - 🟠 when some pass (only if `partial` is True; otherwise ❌)
    - '?' when there are no checks at all
    """
    if total == 0:
        return "?"
    if passed == total:
        return "✅"
    if passed == 0:
        return "❌"
    return "🟠" if partial else "❌"


# The modules whose parametrize ids lead with what they test: every declared
# operator ('GEMV-cols_4-...') and the decoders sharing one test
# ('gemma3-long-40').
LEADING_ID_TEST_FILES = (
    "iron/tests/operators/test_catalog.py",
    "tests/applications/decoders/test.py",
)


def operator_name(test_path: str, test_name: str = "") -> str:
    """Name the operator a row of 'Test Path' and 'Test' belongs to.

    'iron/operators/flm/gemm/test.py::test_gemm' names 'flm/gemm', and
    'tests/applications/llama/test.py::test_llama' names 'llama'. A row of
    a LEADING_ID_TEST_FILES module is named by its test's leading id, after
    the device the catalog prefixes: 'iron/tests/operators/test_catalog.py::
    test_operator' with test 'npu2-GEMV-cols_4' names 'GEMV'. Any other test
    is named by its module, 'test_' dropped.
    """
    file_part = test_path.split("::", 1)[0]
    if file_part in LEADING_ID_TEST_FILES:
        parts = test_name.split("-")
        if len(parts) > 1 and re.fullmatch(r"npu\d+", parts[0]):
            parts = parts[1:]
        return parts[0] or UNKNOWN_OPERATOR
    directory, _ = split_test_path(test_path)
    # iron/applications/ held the application tests before tests/applications/.
    for prefix in ("iron/operators/", "tests/applications/", "iron/applications/"):
        if directory.startswith(prefix):
            return directory[len(prefix) :] or UNKNOWN_OPERATOR
    stem = os.path.splitext(os.path.basename(file_part))[0]
    return stem.removeprefix("test_") or UNKNOWN_OPERATOR


def try_parse_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    text = str(value).strip()
    if text == "" or text.lower() in {"n/a", "na", "none"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def row_key(row: Dict[str, str]) -> Tuple[str, str]:
    """Identify the parametrization a row measures, by its test's path and id."""
    return ((row.get("Test Path") or "").strip(), (row.get("Test") or "").strip())


def select_bench_rows(rows: Iterable[Dict[str, str]]) -> List[Dict[str, str]]:
    """Keep the rows of the parametrizations that carry the 'bench' marker.

    A parametrization qualifies when any one of its rows says so, which gives a
    benched parametrization the history it accumulated before the column
    existed.
    """
    rows = list(rows)
    benched = {
        row_key(row)
        for row in rows
        if (row.get("Bench") or "").strip().lower() == "yes"
    }
    return [row for row in rows if row_key(row) in benched]


def metric_label(column: str) -> Optional[str]:
    """Name the metric a column tracks, or None if the column tracks none."""
    if column in NON_METRIC_COLUMNS or not column.endswith(MEAN_SUFFIX):
        return None
    return column[: -len(MEAN_SUFFIX)]


def tracked_metrics(
    rows: Iterable[Dict[str, str]], field_order: Iterable[str]
) -> List[Tuple[str, str]]:
    """List the (column, metric) pairs holding a number for one of `rows`."""
    rows = list(rows)
    pairs = ((column, metric_label(column)) for column in field_order)
    return [
        (column, metric)
        for column, metric in pairs
        if metric is not None
        and any(try_parse_float(row.get(column)) is not None for row in rows)
    ]
