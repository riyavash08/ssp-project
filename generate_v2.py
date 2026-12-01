"""Generate the missing v2 YAML using the original Task 1 Gemma extractor."""

import argparse
from pathlib import Path

from src.extractor import (extract_kdes, load_gemma, save_llm_logs,
                           validate_and_read_pdfs)


BASE_DIR = Path(__file__).resolve().parent


def main(argv=None):
    parser = argparse.ArgumentParser(description="Generate the v2 KDEs with Gemma 3 1B")
    parser.add_argument("--pdf", type=Path, default=BASE_DIR / "inputs/docker-cis-v2.pdf")
    parser.add_argument("--output-dir", type=Path, default=BASE_DIR / "outputs")
    parser.add_argument("--force", action="store_true", help="Overwrite an existing v2 extraction")
    args = parser.parse_args(argv)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    yaml_path = args.output_dir / "docker-cis-v2-kdes.yaml"
    logs_path = args.output_dir / "llm-output-v2.txt"
    if yaml_path.exists() and not args.force:
        print(f"Already exists: {yaml_path}. Use --force to regenerate.", flush=True)
        return yaml_path

    text = validate_and_read_pdfs([args.pdf])[args.pdf.stem]
    tokenizer, model = load_gemma()
    logs = []
    result = extract_kdes(model=model, tokenizer=tokenizer, document_text=text,
                          log_records=logs, output_path=yaml_path, log_path=logs_path)
    save_llm_logs(logs, logs_path)
    print(f"Saved {len(result)} elements to {yaml_path}", flush=True)
    print(f"Saved {len(logs)} model calls to {logs_path}", flush=True)
    return yaml_path


if __name__ == "__main__":
    main()
