"""Task 3: compare reports, select Hadolint rules, scan Dockerfiles, export CSV.

The four public functions match the assignment's four required functions.  ZIP
members are processed in bounded batches so large archives are not extracted
into one folder or loaded into memory at once.
"""
from __future__ import annotations

from collections import Counter
import csv
import json
import shutil
import sqlite3
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile

import pandas as pd
import yaml


NO_NAME_DIFFERENCES = "NO DIFFERENCES IN REGARDS TO ELEMENT NAMES"
NO_REQUIREMENT_DIFFERENCES = "NO DIFFERENCES IN REGARDS TO ELEMENT REQUIREMENTS"
NO_DIFFERENCES = "NO DIFFERENCES FOUND"
COLUMNS = ["FilePath", "DefaultSeverity", "RULEID", "COUNT"]
RULE_PATTERN = re.compile(r"(?:DL|SC)\d{4,5}\Z")

# These patterns refer to a CIS recommendation title, not the full document.
RULE_MAPPINGS = (
    (re.compile(r"(?:a user for the container has been created|container.*non[- ]root user)", re.I), ("DL3002",)),
    (re.compile(r"unnecessary packages are not installed", re.I), ("DL3015",)),
    (re.compile(r"HEALTHCHECK instructions have been added", re.I), ("DL3057",)),
    (re.compile(r"COPY is used instead of ADD", re.I), ("DL3020",)),
    (re.compile(r"secrets are not stored in Dockerfiles", re.I), ("DL3064",)),
)

# Hadolint CLI has --ignore, not --only; disabling unrelated rules is needed.
# This list covers the officially documented DL/SC rules (v2.15.1).
DOCUMENTED_RULES = set("""
DL1001 DL3000 DL3001 DL3002 DL3003 DL3004 DL3006 DL3007 DL3008
DL3009 DL3010 DL3011 DL3012 DL3013 DL3014 DL3015 DL3016 DL3018
DL3019 DL3020 DL3021 DL3022 DL3023 DL3024 DL3025 DL3026 DL3027
DL3028 DL3029 DL3030 DL3032 DL3033 DL3034 DL3035 DL3036 DL3037
DL3038 DL3040 DL3041 DL3042 DL3043 DL3044 DL3045 DL3046 DL3047
DL3048 DL3049 DL3050 DL3051 DL3052 DL3053 DL3054 DL3055 DL3056
DL3057 DL3058 DL3059 DL3060 DL3061 DL3062 DL3063 DL3064 DL3065
DL3066 DL3067 DL3068 DL4000 DL4001 DL4003 DL4004 DL4005 DL4006
SC1000 SC1001 SC1007 SC1010 SC1018 SC1035 SC1045 SC1065 SC1066
SC1068 SC1077 SC1078 SC1079 SC1081 SC1083 SC1086 SC1087 SC1091
SC1095 SC1097 SC1098 SC1099 SC2002 SC2015 SC2026 SC2028 SC2035
SC2039 SC2046 SC2086 SC2140 SC2154 SC2155 SC2164
""".split())


def _read_report(path: str | Path, no_diff_marker: str) -> list[str]:
    file = Path(path)
    if file.suffix.lower() != ".txt":
        raise ValueError(f"Expected a .txt report: {file}")
    if not file.is_file():
        raise FileNotFoundError(file)
    content = file.read_text(encoding="utf-8").strip()
    if content == no_diff_marker:
        return []
    if not content:
        raise ValueError(f"Empty difference report: {file}")
    return [line.strip() for line in content.splitlines() if line.strip()]


def load_difference_reports(
    name_report: str | Path,
    requirement_report: str | Path,
    third_report: str | Path | None = None,
) -> dict:
    """Function 1: Read the two Task 2 TXT files (and optional third report)."""
    names = _read_report(name_report, NO_NAME_DIFFERENCES)
    raw_reqs = _read_report(requirement_report, NO_REQUIREMENT_DIFFERENCES)
    requirements = []
    for line in raw_reqs:
        if "," not in line:
            raise ValueError(f"Expected NAME,REQU line, got: {line!r}")
        # KDE names may contain commas (e.g. "Run the Docker daemon as a
        # non-root user, if possible"). Task 2 outputs "NAME,REQU" without
        # CSV quoting, so locate the delimiter preceding a CIS control ID.
        delimiter = re.search(r",(?=\s*\d+(?:\.\d+)+\s+)", line)
        if delimiter:
            name = line[:delimiter.start()]
            requirement = line[delimiter.end():]
        else:
            name, requirement = line.split(",", 1)
        if not name.strip() or not requirement.strip():
            raise ValueError(f"Invalid requirement entry: {line!r}")
        requirements.append((name.strip(), requirement.strip()))
    extra = _read_report(third_report, NO_DIFFERENCES) if third_report else []
    return {"names": names, "requirements": requirements, "extra": extra}


def _recommendation_title(text: str) -> str:
    text = re.sub(r"^\s*\d+(?:\.\d+)+\s+", "", text)
    return text.split(". ", 1)[0]


def map_differences_to_hadolint(reports: dict, output_path: str | Path) -> list[str]:
    """Function 2: Save the related Hadolint rules or NO DIFFERENCES FOUND."""
    if not isinstance(reports, dict) or not all(k in reports for k in ("names", "requirements")):
        raise ValueError("Expected Task 2 reports with names and requirements")
    descriptions = set(reports["names"])
    for name, requirement in reports["requirements"]:
        descriptions.add(name)
        descriptions.add(_recommendation_title(requirement))
    descriptions.update(reports.get("extra", []))
    rules = sorted({rule for description in descriptions
                    for pattern, mapped in RULE_MAPPINGS
                    if pattern.search(description)
                    for rule in mapped})
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(rules) if rules else NO_DIFFERENCES, encoding="utf-8")
    return rules


def _selected_rules(rule_report: str | Path) -> set[str] | None:
    file = Path(rule_report)
    if not file.is_file():
        raise FileNotFoundError(file)
    content = file.read_text(encoding="utf-8").strip()
    if content == NO_DIFFERENCES:
        return None  # Assignment: scan all available rules.
    rules = {line.strip().upper() for line in content.splitlines() if line.strip()}
    if not rules or not all(RULE_PATTERN.fullmatch(rule) for rule in rules):
        raise ValueError(f"Invalid Hadolint rule report: {file}")
    if not rules <= DOCUMENTED_RULES:
        raise ValueError(f"Unknown Hadolint rule(s): {', '.join(sorted(rules - DOCUMENTED_RULES))}")
    return rules


def _is_dockerfile(filename: str) -> bool:
    name = Path(filename).name.lower()
    return name == "dockerfile" or name.startswith("dockerfile.") or name.endswith(".dockerfile")


def _dockerfile_inputs(source: Path, temporary_dir: Path, start_at: int = 0):
    """Yield validated Dockerfiles, skipping already checkpointed entries.

    ZIP order is stable, which lets us resume without re-extracting old inputs.
    """
    seen = 0
    if source.is_dir():
        for path in sorted(source.rglob("*")):
            if path.is_file() and not path.is_symlink() and _is_dockerfile(path.name):
                if seen >= start_at:
                    yield path, path.relative_to(source).as_posix(), False
                seen += 1
        return
    if not source.is_file():
        raise FileNotFoundError(source)
    if source.suffix.lower() != ".zip":
        if not _is_dockerfile(source.name):
            raise ValueError("Expected a Dockerfile, a directory, or a ZIP archive")
        if start_at == 0:
            yield source, source.name, False
        return
    with zipfile.ZipFile(source) as archive:
        for position, info in enumerate(archive.infolist()):
            name = info.filename.replace("\\", "/")
            if info.is_dir() or name.startswith("__MACOSX/") or "/._" in name:
                continue
            if not _is_dockerfile(name):
                continue
            parts = Path(name)
            if parts.is_absolute() or ".." in parts.parts or not parts.parts:
                raise ValueError(f"Unsafe ZIP path: {name}")
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                continue
            if info.file_size > 2_000_000:
                raise ValueError(f"Dockerfile exceeds 2 MB: {name}")
            if seen < start_at:
                seen += 1
                continue
            seen += 1
            temp_path = temporary_dir / f"{position:08d}.Dockerfile"
            temp_path.write_bytes(archive.read(info))
            yield temp_path, parts.as_posix(), True


class _HadolintBatchError(RuntimeError):
    pass


def _run_batch(batch, config_path: Path, hadolint_executable: str, allowed):
    command = [hadolint_executable, "--config", str(config_path),
               "--format", "json", "--no-fail", *(str(p) for p, _, _ in batch)]
    try:
        result = subprocess.run(command, capture_output=True, text=True,
                                encoding="utf-8", errors="replace",
                                timeout=120, check=False)
    except FileNotFoundError as exc:
        raise RuntimeError(
            f"Hadolint executable {hadolint_executable!r} was not found; "
            "install Hadolint or specify --hadolint path/to/hadolint."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise _HadolintBatchError(f"Hadolint timed out on {len(batch)} files") from exc
    if result.returncode != 0:
        raise _HadolintBatchError(
            "Hadolint exit code " + str(result.returncode) + ": "
            + (result.stderr or "").strip()[:500]
        )
    try:
        issues = json.loads((result.stdout or "").strip() or "[]")
    except json.JSONDecodeError as exc:
        raise _HadolintBatchError("Hadolint returned invalid JSON") from exc
    if not isinstance(issues, list):
        raise _HadolintBatchError("Hadolint output is not a JSON list")

    label_by_path = {}
    for path, label, _ in batch:
        label_by_path[str(path)] = label
        label_by_path[path.as_posix()] = label
    one_label = batch[0][1] if len(batch) == 1 else None
    counts = Counter()
    for item in issues:
        if not isinstance(item, dict):
            continue
        rule = str(item.get("code", "")).upper()
        if not RULE_PATTERN.fullmatch(rule) or (allowed is not None and rule not in allowed):
            continue
        label = label_by_path.get(str(item.get("file", "")), one_label)
        if label is None:
            raise _HadolintBatchError(
                "Unexpected Hadolint finding path: " + str(item.get("file"))
            )
        severity = "ignore" if rule == "DL3057" else str(item.get("level", "unknown")).lower()
        counts[(label, severity, rule)] += 1
    return counts


def _run_batch_safely(batch, config_path, hadolint_executable, allowed):
    """Retry a crashing batch by halves; log only files that crash alone."""
    try:
        return _run_batch(batch, config_path, hadolint_executable, allowed), []
    except _HadolintBatchError as exc:
        if len(batch) == 1:
            return Counter(), [(batch[0][1], str(exc)[:1000])]
        middle = len(batch) // 2
        left, failures_left = _run_batch_safely(
            batch[:middle], config_path, hadolint_executable, allowed
        )
        right, failures_right = _run_batch_safely(
            batch[middle:], config_path, hadolint_executable, allowed
        )
        left.update(right)
        return left, failures_left + failures_right


def _checkpoint_signature(source: Path, rule_report: str | Path, executable: str):
    """Reject accidental resume against a different ZIP, rules, or binary."""
    source_stat = source.stat()
    binary = Path(executable)
    if not binary.is_file():
        found = shutil.which(executable)
        binary = Path(found) if found else binary
    binary_stat = binary.stat() if binary.is_file() else None
    return json.dumps({
        "version": 1,
        "source": str(source.resolve()),
        "source_size": source_stat.st_size,
        "source_modified": source_stat.st_mtime_ns,
        "rules": Path(rule_report).read_text(encoding="utf-8").strip(),
        "hadolint": str(binary.resolve()) if binary.is_file() else executable,
        "binary_size": binary_stat.st_size if binary_stat else None,
        "binary_modified": binary_stat.st_mtime_ns if binary_stat else None,
    }, sort_keys=True)


def _open_checkpoint(path: Path, signature: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE IF NOT EXISTS state "
                 "(id INTEGER PRIMARY KEY CHECK (id = 1), signature TEXT NOT NULL, "
                 "processed INTEGER NOT NULL)")
    conn.execute("CREATE TABLE IF NOT EXISTS findings "
                 "(filepath TEXT NOT NULL, severity TEXT NOT NULL, "
                 "ruleid TEXT NOT NULL, count INTEGER NOT NULL, "
                 "PRIMARY KEY (filepath, severity, ruleid))")
    conn.execute("CREATE TABLE IF NOT EXISTS failures "
                 "(filepath TEXT PRIMARY KEY, error TEXT NOT NULL)")
    row = conn.execute("SELECT signature, processed FROM state WHERE id = 1").fetchone()
    if row is None:
        conn.execute("INSERT INTO state VALUES (1, ?, 0)", (signature,))
        conn.commit()
        return conn, 0
    if row[0] != signature:
        conn.close()
        raise RuntimeError(
            f"Checkpoint {path} belongs to different input files, rules, or Hadolint. "
            "Use a new --output-dir or delete that checkpoint to start a new scan."
        )
    return conn, row[1]


def execute_hadolint(
    rule_report: str | Path,
    dockerfiles_source: str | Path,
    hadolint_executable: str = "hadolint",
    *,
    batch_size: int = 64,
    max_files: int | None = None,
    progress_every: int = 10000,
    checkpoint_path: str | Path | None = None,
    failures_report: str | Path | None = None,
) -> pd.DataFrame:
    """Function 3: Scan Dockerfiles in batches and return a results DataFrame.

    If a batch crashes Hadolint, retry smaller halves, down to one file. A file
    that still crashes Hadolint is recorded in failures_report, not fabricated
    as a clean result. With checkpoint_path, completed batches can be resumed.
    """
    if batch_size < 1 or batch_size > 200:
        raise ValueError("batch_size must be between 1 and 200")
    if max_files is not None and max_files < 1:
        raise ValueError("max_files must be positive")
    if progress_every < 0:
        raise ValueError("progress_every cannot be negative")
    allowed = _selected_rules(rule_report)
    source = Path(dockerfiles_source)
    if not source.exists():
        raise FileNotFoundError(source)
    conn = None
    processed = 0
    totals = Counter()
    failures = []
    try:
        if checkpoint_path is not None:
            checkpoint = Path(checkpoint_path)
            conn, processed = _open_checkpoint(
                checkpoint, _checkpoint_signature(source, rule_report, hadolint_executable)
            )
            if processed:
                print(f"Resuming from {processed:,} previously processed Dockerfiles", flush=True)

        with tempfile.TemporaryDirectory(prefix="task3_hadolint_") as temp:
            temporary_dir = Path(temp)
            config_path = temporary_dir / "hadolint.yaml"
            config = {"no-fail": True}
            if allowed is not None:
                config["ignored"] = sorted(DOCUMENTED_RULES - allowed)
                if "DL3057" in allowed:
                    config["override"] = {"warning": ["DL3057"]}
            config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
            batch = []

            def consume_batch():
                nonlocal batch, processed
                if not batch:
                    return
                batch_results, batch_failures = _run_batch_safely(
                    batch, config_path, hadolint_executable, allowed
                )
                new_processed = processed + len(batch)
                if conn is not None:
                    # All of a batch's findings, failures, and its position are
                    # committed together. A crash cannot advance only one.
                    with conn:
                        conn.executemany(
                            "INSERT INTO findings VALUES (?, ?, ?, ?) "
                            "ON CONFLICT (filepath, severity, ruleid) "
                            "DO UPDATE SET count = count + excluded.count",
                            [(path, severity, rule, count)
                             for (path, severity, rule), count in batch_results.items()]
                        )
                        conn.executemany(
                            "INSERT OR REPLACE INTO failures VALUES (?, ?)", batch_failures
                        )
                        conn.execute("UPDATE state SET processed = ? WHERE id = 1", (new_processed,))
                else:
                    totals.update(batch_results)
                    failures.extend(batch_failures)
                for path, _, temporary in batch:
                    if temporary:
                        path.unlink(missing_ok=True)
                processed = new_processed
                batch = []
                if batch_failures:
                    print(f"Warning: {len(batch_failures)} Dockerfile(s) crashed Hadolint; "
                          "recording them in the failure report", flush=True)
                if progress_every and processed % progress_every == 0:
                    print(f"Processed {processed:,} Dockerfiles", flush=True)

            if max_files is None or processed < max_files:
                for path, label, is_temporary in _dockerfile_inputs(
                    source, temporary_dir, start_at=processed
                ):
                    batch.append((path, label, is_temporary))
                    until_progress = (progress_every - processed % progress_every
                                      if progress_every else batch_size)
                    if (len(batch) >= min(batch_size, until_progress)
                            or (max_files is not None and processed + len(batch) >= max_files)):
                        consume_batch()
                    if max_files is not None and processed >= max_files:
                        break
                consume_batch()

        if processed == 0:
            raise ValueError(f"No Dockerfiles found in {source}")
        if conn is not None:
            rows = conn.execute(
                "SELECT filepath, severity, ruleid, count FROM findings"
            ).fetchall()
            failures = conn.execute(
                "SELECT filepath, error FROM failures ORDER BY filepath"
            ).fetchall()
            results = pd.DataFrame(rows, columns=COLUMNS)
        else:
            results = pd.DataFrame(
                [(path, severity, rule, count)
                 for (path, severity, rule), count in totals.items()],
                columns=COLUMNS,
            )
        if failures_report is not None:
            report = Path(failures_report)
            report.parent.mkdir(parents=True, exist_ok=True)
            with report.open("w", encoding="utf-8", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["FilePath", "Error"])
                writer.writerows(failures)
        successful = processed - len(failures)
        print(f"Finished processing {processed:,} Dockerfiles; "
              f"Hadolint succeeded on {successful:,}, failed on {len(failures):,}", flush=True)
        if failures:
            print("WARNING: Files in the Hadolint failure report were NOT successfully scanned.",
                  flush=True)
        return results
    finally:
        if conn is not None:
            conn.close()


def write_results_csv(results: pd.DataFrame, output_path: str | Path) -> pd.DataFrame:
    """Function 4: Aggregate counts and export the required four-column CSV."""
    if not isinstance(results, pd.DataFrame):
        raise TypeError("Expected a pandas DataFrame")
    missing = set(COLUMNS[:3]) - set(results.columns)
    if missing:
        raise ValueError(f"Missing scan-result columns: {sorted(missing)}")
    if results.empty:
        summary = pd.DataFrame(columns=COLUMNS)
    elif "COUNT" in results.columns:
        summary = (results.groupby(COLUMNS[:3], dropna=False)["COUNT"]
                   .sum().reset_index().sort_values(COLUMNS[:3]).reset_index(drop=True))
    else:
        summary = (results.groupby(COLUMNS[:3], dropna=False).size().reset_index(name="COUNT")
                   .sort_values(COLUMNS[:3]).reset_index(drop=True))
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    summary.to_csv(output, index=False)
    return summary
