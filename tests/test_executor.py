"""Task 3 tests: one test per required public function, plus large ZIP coverage."""
import json
import subprocess
from pathlib import Path
import zipfile
from unittest.mock import patch

import pandas as pd
import pytest

from src.executor import (
    load_difference_reports, map_differences_to_hadolint,
    execute_hadolint, write_results_csv, NO_DIFFERENCES,
)


def test_load_difference_reports(tmp_path):
    names = tmp_path / "names.txt"
    reqs = tmp_path / "requirements.txt"
    names.write_text("NO DIFFERENCES IN REGARDS TO ELEMENT NAMES")
    reqs.write_text("Dockerfile safety,4.10 Ensure secrets are not stored in Dockerfiles. No secrets allowed")
    reports = load_difference_reports(names, reqs)
    assert reports["names"] == []
    assert reports["requirements"] == [
        ("Dockerfile safety", "4.10 Ensure secrets are not stored in Dockerfiles. No secrets allowed")
    ]
    with pytest.raises(FileNotFoundError):
        load_difference_reports(tmp_path / "missing.txt", reqs)
    # Task 2 uses a simple NAME,REQU serialization, and valid names may
    # themselves contain commas. We must split at the requirement ID.
    reqs.write_text(
        "Run the Docker daemon as a non-root user, if possible,"
        "2.1 Run the Docker daemon as a non-root user, if possible."
    )
    parsed = load_difference_reports(names, reqs)
    assert parsed["requirements"][0][0] == "Run the Docker daemon as a non-root user, if possible"
    assert parsed["requirements"][0][1].startswith("2.1 Run the Docker daemon")


def test_map_differences_to_hadolint(tmp_path):
    out = tmp_path / "rules.txt"
    data = {"names": [], "requirements": [
        ("Secrets", "4.10 Ensure secrets are not stored in Dockerfiles. Avoid ENV secrets"),
        ("Copy", "4.9 Ensure that COPY is used instead of ADD in Dockerfiles. Use COPY"),
    ]}
    assert map_differences_to_hadolint(data, out) == ["DL3020", "DL3064"]
    assert out.read_text() == "DL3020\nDL3064"
    assert map_differences_to_hadolint({"names": [], "requirements": []}, out) == []
    assert out.read_text() == NO_DIFFERENCES


def test_execute_hadolint(tmp_path):
    rules = tmp_path / "rules.txt"
    rules.write_text("DL3020")
    archive = tmp_path / "dockerfiles.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("dokcerfiles/a.Dockerfile", "FROM alpine:3.20\nADD local.txt /tmp/\n")
        z.writestr("__MACOSX/dokcerfiles/._a.Dockerfile", "unrelated")
        z.writestr("dokcerfiles/b.Dockerfile", "FROM ubuntu:22.04\n")
        z.writestr("dokcerfiles/c.Dockerfile", "FROM alpine:3.20\nADD foo /tmp/\n")
        z.writestr("dokcerfiles/notes.txt", "not a Dockerfile")

    def fake_run(command, **kwargs):
        assert "--config" in command
        assert "--format" in command
        issues = []
        for filename in command[6:]:
            issues.append({"file": filename, "code": "DL3020", "level": "error", "line": 2})
            issues.append({"file": filename, "code": "DL3006", "level": "warning", "line": 1})
        class Result:
            returncode = 0
            stdout = json.dumps(issues)
            stderr = ""
        return Result()

    with patch("src.executor.subprocess.run", side_effect=fake_run) as process:
        results = execute_hadolint(rules, archive, batch_size=2, progress_every=0)
        assert process.call_count == 2
    assert len(results) == 3
    assert set(results.RULEID) == {"DL3020"}
    assert set(results.COUNT) == {1}
    assert set(results.FilePath) == {
        "dokcerfiles/a.Dockerfile", "dokcerfiles/b.Dockerfile", "dokcerfiles/c.Dockerfile"
    }

    rules.write_text(NO_DIFFERENCES)
    with patch("src.executor.subprocess.run", side_effect=fake_run):
        sample = execute_hadolint(rules, archive, batch_size=2, max_files=2, progress_every=0)
    assert len(sample) == 4  # Two rules, two Dockerfiles.
    assert set(sample.RULEID) == {"DL3006", "DL3020"}


def test_write_results_csv(tmp_path):
    results = pd.DataFrame([
        {"FilePath": "src/Dockerfile", "DefaultSeverity": "error", "RULEID": "DL3020", "COUNT": 2},
        {"FilePath": "src/Dockerfile", "DefaultSeverity": "error", "RULEID": "DL3020", "COUNT": 1},
        {"FilePath": "src/Dockerfile", "DefaultSeverity": "warning", "RULEID": "DL3006", "COUNT": 1},
    ])
    out = tmp_path / "scan.csv"
    summary = write_results_csv(results, out)
    assert list(pd.read_csv(out).columns) == ["FilePath", "DefaultSeverity", "RULEID", "COUNT"]
    assert int(summary[summary.RULEID == "DL3020"].iloc[0].COUNT) == 3
    # Also accept non-aggregated finding rows.
    raw = results.drop(columns="COUNT")
    assert int(write_results_csv(raw, out)["COUNT"].sum()) == 3
    empty = write_results_csv(pd.DataFrame(columns=raw.columns), out)
    assert empty.empty
    assert out.read_text() == "FilePath,DefaultSeverity,RULEID,COUNT\n"


def test_zip_with_many_metadata_entries(tmp_path):
    """The professor's real ZIP has nearly 800k entries, half are macOS metadata."""
    archive = tmp_path / "big.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_STORED) as z:
        for i in range(10001):
            z.writestr(f"__MACOSX/._{i}.Dockerfile", b"x")
        z.writestr("dokcerfiles/valid.Dockerfile", b"FROM ubuntu:22.04\n")
    rules = tmp_path / "rules.txt"
    rules.write_text(NO_DIFFERENCES)
    class Result:
        returncode = 0
        stdout = "[]"
        stderr = ""
    with patch("src.executor.subprocess.run", return_value=Result()) as proc:
        result = execute_hadolint(rules, archive, progress_every=0)
    assert result.empty
    assert proc.call_count == 1


def test_task2_real_reports_compatibility():
    """Exercise the actual existing reports, if they are part of the repository."""
    root = Path(__file__).resolve().parents[1]
    names = root / "outputs" / "element_name_differences.txt"
    reqs = root / "outputs" / "element_requirement_differences.txt"
    if not (names.exists() and reqs.exists()):
        pytest.skip("Existing Task 2 output files not included")
    reports = load_difference_reports(names, reqs)
    assert isinstance(reports["requirements"], list)
    assert all(name and requirement for name, requirement in reports["requirements"])


def test_hadolint_decoding_is_windows_safe(tmp_path):
    """Hadolint output must not be decoded with Windows cp1252."""
    rules = tmp_path / "rules.txt"
    rules.write_text(NO_DIFFERENCES)
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text("FROM alpine:3.20\n")

    def fake_run(command, **kwargs):
        assert kwargs["text"] is True
        assert kwargs["encoding"] == "utf-8"
        assert kwargs["errors"] == "replace"
        # A real subprocess can emit invalid UTF-8 bytes, which 'replace'
        # handles without crashing the subprocess output-reader thread.
        return subprocess.CompletedProcess(command, 0,
            stdout='[{"file":"' + str(dockerfile).replace("\\", "\\\\")
                   + '","code":"DL3006","level":"warning"}]', stderr="")

    with patch("src.executor.subprocess.run", side_effect=fake_run):
        results = execute_hadolint(rules, dockerfile, progress_every=0)
    assert len(results) == 1
    assert results.iloc[0]["RULEID"] == "DL3006"


def test_hadolint_crash_isolated_and_checkpoint_resumes(tmp_path):
    """A bad Dockerfile cannot erase successful results or block resume."""
    import csv
    import sqlite3
    rules = tmp_path / "rules.txt"
    rules.write_text(NO_DIFFERENCES)
    archive = tmp_path / "dockerfiles.zip"
    with zipfile.ZipFile(archive, "w") as z:
        for item in ["a", "b", "bad", "d", "e"]:
            content = "BAD" if item == "bad" else "FROM alpine:3.20"
            z.writestr(f"dokcerfiles/{item}.Dockerfile", content)
    checkpoint = tmp_path / "progress.sqlite3"
    failures = tmp_path / "failures.csv"
    seen = []

    def fake_run(command, **kwargs):
        files = command[6:]
        contents = [Path(file).read_text() for file in files]
        seen.extend(contents)
        if "BAD" in contents:
            return subprocess.CompletedProcess(command, 1, stdout="", stderr="index too large")
        issues = [{"file": filename, "code": "DL3006", "level": "warning"}
                  for filename in files]
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps(issues), stderr="")

    with patch("src.executor.subprocess.run", side_effect=fake_run):
        first = execute_hadolint(rules, archive, progress_every=0, batch_size=3,
                                 max_files=3, checkpoint_path=checkpoint,
                                 failures_report=failures)
    assert len(first) == 2
    assert sorted(first.FilePath) == ["dokcerfiles/a.Dockerfile", "dokcerfiles/b.Dockerfile"]
    with failures.open(newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 1 and rows[0]["FilePath"] == "dokcerfiles/bad.Dockerfile"
    assert "index too large" in rows[0]["Error"]

    seen.clear()
    with patch("src.executor.subprocess.run", side_effect=fake_run):
        resumed = execute_hadolint(rules, archive, progress_every=0, batch_size=2,
                                   checkpoint_path=checkpoint, failures_report=failures)
    assert len(resumed) == 4
    assert "BAD" not in seen
    assert all(path in set(resumed.FilePath) for path in [
        "dokcerfiles/a.Dockerfile", "dokcerfiles/b.Dockerfile",
        "dokcerfiles/d.Dockerfile", "dokcerfiles/e.Dockerfile"])
    with sqlite3.connect(checkpoint) as conn:
        assert conn.execute("SELECT processed FROM state").fetchone()[0] == 5
    with failures.open(newline="") as f:
        assert len(list(csv.DictReader(f))) == 1


def test_checkpoint_rejects_changed_source(tmp_path):
    rules = tmp_path / "rules.txt"
    rules.write_text(NO_DIFFERENCES)
    archive = tmp_path / "dockerfiles.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("Dockerfile", "FROM alpine\n")
    checkpoint = tmp_path / "checkpoint.sqlite3"
    response = subprocess.CompletedProcess([], 0, stdout="[]", stderr="")
    with patch("src.executor.subprocess.run", return_value=response):
        execute_hadolint(rules, archive, checkpoint_path=checkpoint, progress_every=0)
    with zipfile.ZipFile(archive, "a") as z:
        z.writestr("other.Dockerfile", "FROM debian\n")
    with pytest.raises(RuntimeError, match="different input files"):
        execute_hadolint(rules, archive, checkpoint_path=checkpoint, progress_every=0)
