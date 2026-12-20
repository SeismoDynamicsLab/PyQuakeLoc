"""Run the in-tree Zhuweiqiang hypoDD solver behind one pipeline contract.

Solver source: Weiqiang Zhu, PyPI hypodd 0.2.1 (zhuwq0).
This adapter is PyQuakeLoc integration code; it does not invoke the legacy
relocDD-py relative solver. See docs/code_sources.md.
"""

from __future__ import annotations

from pathlib import Path

from pyquakeloc.contracts import run_logged
from pyquakeloc.hypodd_compat import normalize_input


def _external_input(template: Path, destination: Path, data_dir: Path,
                    output_dir: Path, use_cc: bool) -> Path:
    """Make a hypoDD.inp whose file paths are absolute.

    The legacy driver resolves the nine file names through run.inp. The
    direct in-tree package reads hypoDD.inp itself, so its paths must be
    explicit for relocation and bootstrap trial directories.
    """
    lines = template.read_text(encoding="utf-8").splitlines()
    rows = [index for index, line in enumerate(lines)
            if not line.strip().startswith("*")]
    if rows and lines[rows[0]].strip().startswith('hypoDD'):
        rows = rows[1:]
    if len(rows) < 9:
        raise ValueError(f"Invalid hypoDD input template: fewer than 9 file entries: {template}")
    files = [
        data_dir / "dte.cc" if use_cc else None,
        data_dir / "dte.ct",
        data_dir / "event.dat",
        data_dir / "station.dat",
        output_dir / "hypoDD.loc",
        output_dir / "hypoDD.reloc",
        output_dir / "hypoDD.sta",
        output_dir / "hypoDD.res",
        output_dir / "hypoDD.src",
    ]
    for row, path in zip(rows[:9], files):
        lines[row] = "" if path is None else str(path.resolve())
    lines = normalize_input(lines)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return destination


def run_solver(config: dict, config_path: str | Path, *, input_template: Path,
               data_dir: Path, output_dir: Path, cwd: Path, env: dict[str, str],
               log: Path, timeout: float | None = None,
               run_input: Path | None = None) -> None:
    """Run the hypoDD implementation stored in engines/5_relocate/hypoDD."""
    root = Path(config["project"]["root"])
    python = config["runtime"]["python"]
    runner = root / "hypodd_runner.py"
    if not runner.is_file():
        raise FileNotFoundError(f"Bundled hypoDD entry point is missing: {runner}; extract the complete release.")
    output_dir = Path(output_dir)
    (output_dir).mkdir(parents=True, exist_ok=True)
    external_input = _external_input(
        Path(input_template), cwd / "hypoDD.inp", Path(data_dir),
        output_dir, bool(config["relocate"]["cross_correlation"]["enabled"]),
    )
    run_logged([python, str(runner), str(external_input)], cwd=cwd,
               env=dict(env), log=log, timeout=timeout)
