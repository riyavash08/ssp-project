"""Integration checks for all five required PDF combinations."""

from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest
import yaml

import run_project as project_runner
import run_task1 as task1_runner
from src.comparator import load_yaml_files
from src.executor import NO_DIFFERENCES


@pytest.mark.parametrize("first,second", [
    ("docker-cis-v0", "docker-cis-v1"),
    ("docker-cis-v0", "docker-cis-v2"),
    ("docker-cis-v1", "docker-cis-v2"),
    ("docker-cis-v1", "docker-cis-v1"),
    ("docker-cis-v2", "docker-cis-v2"),
])
def test_task1_accepts_all_five_pdf_pairs(tmp_path, first, second):
    files = {}
    for stem in {first, second}:
        path = tmp_path / f"{stem}.pdf"
        path.write_bytes(b"%PDF-1.4\n")
        files[stem] = path

    calls = []

    def fake_validate(paths):
        path = Path(paths[0])
        return {path.stem: f"Recommendations for {path.stem}"}

    def fake_extract(*, document_text, log_records, output_path, **kwargs):
        calls.append(document_text)
        result = {"element1": {"name": "Docker audit", "requirements": ["1.1.1"]}}
        Path(output_path).write_text(yaml.safe_dump(result), encoding="utf-8")
        log_records.append({
            "*LLM Name*": "google/gemma-3-1b-it",
            "*Prompt Used*": document_text,
            "*Prompt Type*": "zero-shot",
            "*LLM Output*": "element1: ...",
        })
        return result

    with patch.object(task1_runner, "validate_and_read_pdfs", side_effect=fake_validate), \
         patch.object(task1_runner, "load_gemma", return_value=(object(), object())), \
         patch.object(task1_runner, "extract_kdes", side_effect=fake_extract):
        yaml_paths = task1_runner.run_extraction(
            [files[first], files[second]], tmp_path / "results"
        )

    assert len(yaml_paths) == 2
    assert yaml_paths[0] != yaml_paths[1]
    assert all(path.exists() for path in yaml_paths)
    assert len(calls) == len({first, second})
    assert all(load_yaml_files(*yaml_paths))
    assert (tmp_path / "results" / "llm-output.txt").is_file()


def test_task1_rejects_wrong_number_of_inputs(tmp_path):
    with pytest.raises(ValueError, match="Exactly two"):
        task1_runner.run_extraction([tmp_path / "only.pdf"], tmp_path)


def test_project_runs_task2_and_task3_in_order(tmp_path):
    a, b = tmp_path / "first.yaml", tmp_path / "second.yaml"
    a.write_text(yaml.safe_dump({"element1": {"name": "Audit", "requirements": ["1.1.1"]}}))
    b.write_text(yaml.safe_dump({"element1": {"name": "Audit", "requirements": ["1.1.2"]}}))
    findings = pd.DataFrame([{
        "FilePath": "Dockerfile", "DefaultSeverity": "warning", "RULEID": "DL3006", "COUNT": 1
    }])
    output = tmp_path / "results"

    with patch.object(project_runner, "run_extraction", return_value=[a, b]) as extraction, \
         patch.object(project_runner, "execute_hadolint", return_value=findings) as hadolint:
        csv_path = project_runner.run_project(
            "docker-cis-v0.pdf", "docker-cis-v1.pdf", "dockerfiles.zip",
            output_dir=output,
        )

    extraction.assert_called_once()
    hadolint.assert_called_once()
    assert (output / "element_name_differences.txt").read_text() == (
        "NO DIFFERENCES IN REGARDS TO ELEMENT NAMES"
    )
    assert (output / "element_requirement_differences.txt").read_text() == (
        "Audit,1.1.1\nAudit,1.1.2"
    )
    assert (output / "hadolint_rules.txt").read_text() == NO_DIFFERENCES
    assert csv_path == output / "hadolint_results.csv"
    assert pd.read_csv(csv_path).to_dict("records") == findings.to_dict("records")


def test_project_can_reuse_existing_task1_yaml(tmp_path):
    a = tmp_path / "a.yaml"
    # A quoted requirement string is required by Task 2's existing validator.
    a.write_text('element1:\n  name: Audit\n  requirements: ["1.1.1"]\n')
    output = tmp_path / "out"
    with patch.object(project_runner, "run_extraction") as extraction, \
         patch.object(project_runner, "execute_hadolint", return_value=pd.DataFrame(
             columns=["FilePath", "DefaultSeverity", "RULEID", "COUNT"]
         )):
        csv_path = project_runner.run_project(
            "docker-cis-v1.pdf", "docker-cis-v1.pdf", "dockerfiles.zip",
            output_dir=output, reuse_yaml=[a, a],
        )
    extraction.assert_not_called()
    assert csv_path.is_file()
    assert (output / "element_requirement_differences.txt").read_text() == (
        "NO DIFFERENCES IN REGARDS TO ELEMENT REQUIREMENTS"
    )
    assert (output / "hadolint_rules.txt").read_text() == NO_DIFFERENCES
