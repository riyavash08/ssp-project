"""Run Task 1 on two CIS Docker Benchmark PDFs."""

from pathlib import Path

from src.extractor import (
    extract_kdes,
    load_gemma,
    save_llm_logs,
    validate_and_read_pdfs,
)


BASE_DIR = Path(__file__).resolve().parent
INPUT_DIR = BASE_DIR / "inputs"
OUTPUT_DIR = BASE_DIR / "outputs"

# The assignment asks for two requirement documents and two YAML files.
PDF_NAMES = [
    "docker-cis-v0.pdf",
    "docker-cis-v1.pdf",
]


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    pdf_paths = [INPUT_DIR / name for name in PDF_NAMES]

    print("Step 1: Validating and reading PDFs...", flush=True)
    documents = validate_and_read_pdfs(pdf_paths)

    print("\nStep 2: Loading Gemma 3 1B...", flush=True)
    tokenizer, model = load_gemma()

    all_logs = []
    log_path = OUTPUT_DIR / "llm-output.txt"

    for document_name, document_text in documents.items():
        print(f"\nProcessing document: {document_name}", flush=True)
        yaml_path = OUTPUT_DIR / f"{document_name}-kdes.yaml"
        result = extract_kdes(
            model=model,
            tokenizer=tokenizer,
            document_text=document_text,
            log_records=all_logs,
            output_path=yaml_path,
            log_path=log_path,
        )
        print(
            f"Saved {len(result)} key data elements to {yaml_path}",
            flush=True,
        )

    save_llm_logs(all_logs, log_path)
    print(f"\nSaved {len(all_logs)} LLM records to {log_path}", flush=True)
    print("Task 1 completed successfully.", flush=True)


if __name__ == "__main__":
    main()
