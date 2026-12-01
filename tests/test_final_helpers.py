"""Test the convenience scripts without downloading the language model."""

from pathlib import Path
from unittest.mock import patch

import pytest

import generate_v2
import run_all_pairs


def test_generate_v2_uses_original_extractor(tmp_path):
    pdf = tmp_path / "docker-cis-v2.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    out = tmp_path / "out"

    def fake_extract(*, output_path, log_records, **kwargs):
        Path(output_path).write_text("element1: {}\n")
        log_records.append({k: k for k in ("*LLM Name*", "*Prompt Used*",
                                                  "*Prompt Type*", "*LLM Output*")})
        return {"element1": {}}

    with patch.object(generate_v2, "validate_and_read_pdfs",
                      return_value={"docker-cis-v2": "benchmark text"}), \
         patch.object(generate_v2, "load_gemma", return_value=(object(), object())), \
         patch.object(generate_v2, "extract_kdes", side_effect=fake_extract):
        result = generate_v2.main(["--pdf", str(pdf), "--output-dir", str(out)])
    assert result.is_file()
    assert (out / "llm-output-v2.txt").is_file()


def test_generate_v2_does_not_overwrite_existing(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    path = out / "docker-cis-v2-kdes.yaml"
    path.write_text("preserved")
    with patch.object(generate_v2, "load_gemma") as load:
        assert generate_v2.main(["--output-dir", str(out)]) == path
    assert path.read_text() == "preserved"
    load.assert_not_called()


def test_all_pairs_reuses_each_yaml_and_runs_five(tmp_path):
    inputs = tmp_path / "outputs"
    inputs.mkdir()
    for v in ("v0", "v1", "v2"):
        (inputs / f"docker-cis-{v}-kdes.yaml").write_text("element1: {}\n")
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text("FROM alpine:3.20\n")
    with patch.object(run_all_pairs, "BASE_DIR", tmp_path), \
         patch.object(run_all_pairs, "run_project") as runner:
        runner.side_effect = lambda *args, output_dir, **kwargs: Path(output_dir) / "hadolint_results.csv"
        output = run_all_pairs.main(["--dockerfiles", str(dockerfile)])
    assert len(output) == runner.call_count == 5
    assert all(call.kwargs["max_files"] == 10 for call in runner.call_args_list)
    assert all(call.kwargs["reuse_yaml"][0].exists() for call in runner.call_args_list)


def test_all_pairs_requires_v2_yaml(tmp_path):
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text("FROM alpine\n")
    with patch.object(run_all_pairs, "BASE_DIR", tmp_path):
        with pytest.raises(SystemExit):
            run_all_pairs.main(["--dockerfiles", str(dockerfile)])
