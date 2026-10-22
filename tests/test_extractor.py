"""One test for each of the six Task 1 functions."""

import json
from unittest.mock import patch

import torch
import yaml

from src.extractor import (
    build_chain_of_thought_prompt,
    build_few_shot_prompt,
    build_zero_shot_prompt,
    extract_kdes,
    save_llm_logs,
    validate_and_read_pdfs,
)


SAMPLE_RECOMMENDATION = """
1.1.1 Ensure a separate partition for containers has been created
(Manual)
Profile Applicability:
Level 1 - Docker - Linux
Description:
All Docker containers are stored under /var/lib/docker.
Rationale:
The directory can fill the host disk.
Remediation:
Create a separate partition for /var/lib/docker.
Default Value:
Not configured.
"""


def test_validate_and_read_pdfs(tmp_path):
    """Valid PDFs are read, and bad inputs are rejected."""
    pdf_path = tmp_path / "docker-cis-v0.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\nplaceholder")

    class FakePage:
        def extract_text(self):
            return "Ensure secure Docker configuration."

    class FakeReader:
        is_encrypted = False
        pages = [FakePage()]

        def __init__(self, path):
            pass

    with patch("src.extractor.PdfReader", FakeReader):
        documents = validate_and_read_pdfs([pdf_path])

    assert documents["docker-cis-v0"] == "Ensure secure Docker configuration."

    missing = tmp_path / "missing.pdf"
    try:
        validate_and_read_pdfs([missing])
        raise AssertionError("missing PDF should fail")
    except FileNotFoundError:
        pass

    notes = tmp_path / "notes.txt"
    notes.write_text("not a pdf", encoding="utf-8")
    try:
        validate_and_read_pdfs([notes])
        raise AssertionError("non-PDF should fail")
    except ValueError:
        pass


def test_build_zero_shot_prompt():
    prompt = build_zero_shot_prompt("Ensure a secure setting.")

    assert isinstance(prompt, str)
    assert "key data elements" in prompt.lower()
    assert "DOCUMENT:" in prompt
    assert "Ensure a secure setting." in prompt
    assert "Example 1:" not in prompt
    assert "Think step by step" not in prompt

    try:
        build_zero_shot_prompt("   ")
        raise AssertionError("empty text should fail")
    except ValueError:
        pass


def test_build_few_shot_prompt():
    prompt = build_few_shot_prompt("Ensure a secure setting.")

    assert isinstance(prompt, str)
    assert "Example 1:" in prompt
    assert "9.9.1" in prompt
    assert "9.9.2" in prompt
    assert "DOCUMENT:" in prompt
    assert "Ensure a secure setting." in prompt


def test_build_chain_of_thought_prompt():
    prompt = build_chain_of_thought_prompt("Ensure a secure setting.")

    assert isinstance(prompt, str)
    assert "Think step by step" in prompt
    assert "Do not print the steps." in prompt
    assert "Ensure a secure setting." in prompt


def test_extract_kdes(tmp_path):
    """Gemma calls are mocked. All three prompts still run."""

    class FakeInputs(dict):
        def to(self, device):
            return self

    class FakeTokenizer:
        eos_token_id = 0
        pad_token_id = 0

        def apply_chat_template(self, messages, tokenize=False, add_generation_prompt=True):
            return messages[0]["content"]

        def __call__(self, prompt, return_tensors="pt"):
            return FakeInputs(input_ids=torch.tensor([[1, 2, 3]]))

        def decode(self, token_ids, skip_special_tokens=True):
            return json.dumps(
                {
                    "elements": [
                        {
                            "name": "Container storage",
                            "requirements": ["1.1.1"],
                        }
                    ]
                }
            )

    class FakeModel:
        device = "cpu"

        def generate(self, **kwargs):
            return torch.tensor([[1, 2, 3, 4, 5]])

    logs = []
    output_path = tmp_path / "docker-cis-v0-kdes.yaml"
    result = extract_kdes(
        model=FakeModel(),
        tokenizer=FakeTokenizer(),
        document_text=SAMPLE_RECOMMENDATION,
        log_records=logs,
        output_path=output_path,
        max_new_tokens=20,
    )

    assert list(result) == ["element1"]
    assert result["element1"]["name"] == "Container storage"
    assert result["element1"]["requirements"] == [
        "1.1.1 Ensure a separate partition for containers has been created. "
        "Create a separate partition for /var/lib/docker."
    ]
    assert [record["*Prompt Type*"] for record in logs] == [
        "zero-shot",
        "few-shot",
        "chain-of-thought",
    ]
    assert logs[0]["*LLM Name*"] == "google/gemma-3-1b-it"
    assert "key data elements" in logs[0]["*Prompt Used*"]

    with output_path.open(encoding="utf-8") as handle:
        saved = yaml.safe_load(handle)
    assert saved == result


def test_save_llm_logs(tmp_path):
    output_path = tmp_path / "llm-output.txt"
    records = [
        {
            "*LLM Name*": "google/gemma-3-1b-it",
            "*Prompt Used*": "Test prompt",
            "*Prompt Type*": "zero-shot",
            "*LLM Output*": '{"elements": []}',
        }
    ]

    save_llm_logs(records, output_path)
    text = output_path.read_text(encoding="utf-8")

    assert text == (
        "*LLM Name*\n"
        "google/gemma-3-1b-it\n"
        "\n"
        "*Prompt Used*\n"
        "Test prompt\n"
        "\n"
        "*Prompt Type*\n"
        "zero-shot\n"
        "\n"
        "*LLM Output*\n"
        '{"elements": []}\n'
    )
