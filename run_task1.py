"""Run Task 1 on two CIS Docker Benchmark PDFs."""

import argparse
import sys
from pathlib import Path
import shutil

from src.extractor import (
    extract_kdes,
    load_gemma,
    save_llm_logs,
    validate_and_read_pdfs,
)


BASE_DIR = (Path(sys.executable).resolve().parent if getattr(sys, "frozen", False)
            else Path(__file__).resolve().parent)
INPUT_DIR = BASE_DIR / "inputs"
OUTPUT_DIR = BASE_DIR / "outputs"
PDF_NAMES = ["docker-cis-v0.pdf", "docker-cis-v1.pdf"]


def resolve_pdf_path(value):
    path = Path(value)
    if path.is_file() or path.is_absolute():
        return path
    candidate = INPUT_DIR / path
    return candidate if candidate.is_file() else path


def run_extraction(pdf_paths, output_dir=OUTPUT_DIR):
    """Extract both inputs, retaining separate YAMLs when a PDF is repeated."""
    if len(pdf_paths) != 2:
        raise ValueError("Exactly two PDF files must be provided.")

    pdf_paths = [resolve_pdf_path(path) for path in pdf_paths]
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    # Validation and reading are performed once per distinct source file.
    texts = {}
    for path in pdf_paths:
        key = path.resolve()
        if key not in texts:
            texts[key] = validate_and_read_pdfs([path])[path.stem]

    print("Loading Gemma 3 1B...", flush=True)
    tokenizer, model = load_gemma()
    all_logs = []
    log_path = output_dir / "llm-output.txt"
    saved = {}
    yaml_paths = []
    same_name = pdf_paths[0].stem == pdf_paths[1].stem

    for index, path in enumerate(pdf_paths, start=1):
        suffix = f"-{index}" if same_name else ""
        yaml_path = output_dir / f"{path.stem}{suffix}-kdes.yaml"
        key = path.resolve()
        if key in saved:
            shutil.copyfile(saved[key], yaml_path)
            print(f"Reused extraction for repeated PDF: {path.name}", flush=True)
        else:
            print(f"Processing document: {path.name}", flush=True)
            result = extract_kdes(
                model=model,
                tokenizer=tokenizer,
                document_text=texts[key],
                log_records=all_logs,
                output_path=yaml_path,
                log_path=log_path,
            )
            saved[key] = yaml_path
            print(f"Saved {len(result)} key data elements to {yaml_path}", flush=True)
        yaml_paths.append(yaml_path)

    save_llm_logs(all_logs, log_path)
    print(f"Saved {len(all_logs)} LLM records to {log_path}", flush=True)
    return yaml_paths


def main(argv=None):
    parser = argparse.ArgumentParser(description="Extract KDEs from two CIS PDFs")
    parser.add_argument("pdfs", nargs="*", help="Two PDFs (absolute paths or names in inputs/)")
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    args = parser.parse_args(argv)
    if len(args.pdfs) not in (0, 2):
        parser.error("Provide exactly two PDF paths, or omit both to use v0 and v1")
    selected = args.pdfs or PDF_NAMES
    run_extraction(selected, args.output_dir)
    print("Task 1 completed successfully.", flush=True)


if __name__ == "__main__":
    main()
