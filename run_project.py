"""Run Tasks 1, 2, and 3 for one pair of CIS Docker Benchmark PDFs."""

import argparse
import sys
from pathlib import Path

from run_task1 import resolve_pdf_path, run_extraction
from src.comparator import (
    compare_element_names,
    compare_element_requirements,
    load_yaml_files,
)
from src.executor import (
    execute_hadolint,
    load_difference_reports,
    map_differences_to_hadolint,
    write_results_csv,
)


BASE_DIR = (Path(sys.executable).resolve().parent if getattr(sys, "frozen", False)
            else Path(__file__).resolve().parent)


def run_project(pdf_a, pdf_b, dockerfiles, hadolint="hadolint", output_dir=None,
                max_files=None, batch_size=64, reuse_yaml=None):
    """Run the existing Task 1, 2, and 3 functions in order."""
    pdfs = [resolve_pdf_path(pdf_a), resolve_pdf_path(pdf_b)]
    if output_dir is None:
        pair_name = f"{pdfs[0].stem}_vs_{pdfs[1].stem}"
        output_dir = BASE_DIR / "outputs" / "runs" / pair_name
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)

    if reuse_yaml is None:
        yaml_files = run_extraction(pdfs, output)
    else:
        if len(reuse_yaml) != 2:
            raise ValueError("Exactly two existing YAML files are required")
        yaml_files = [Path(path) for path in reuse_yaml]

    first, second = load_yaml_files(*yaml_files)
    names_report = output / "element_name_differences.txt"
    requirements_report = output / "element_requirement_differences.txt"
    names = compare_element_names(first, second, names_report)
    requirements = compare_element_requirements(first, second, requirements_report)
    print(f"Task 2: {len(names)} name and {len(requirements)} requirement differences", flush=True)

    reports = load_difference_reports(names_report, requirements_report)
    rule_report = output / "hadolint_rules.txt"
    rules = map_differences_to_hadolint(reports, rule_report)
    if (names or requirements) and not rules:
        print("No Hadolint rules map to these differences; scanning with all default rules.",
              flush=True)

    results = execute_hadolint(
        rule_report,
        dockerfiles,
        hadolint_executable=hadolint,
        batch_size=batch_size,
        max_files=max_files,
        checkpoint_path=output / "hadolint_checkpoint.sqlite3",
        failures_report=output / "hadolint_failures.csv",
    )
    csv_path = output / "hadolint_results.csv"
    summary = write_results_csv(results, csv_path)
    print(f"Task 3: saved {len(summary):,} rows to {csv_path}", flush=True)
    return csv_path


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run CIS PDF comparison and Dockerfile scanning")
    parser.add_argument("first_pdf", help="First CIS PDF path or filename in inputs/")
    parser.add_argument("second_pdf", help="Second CIS PDF path or filename in inputs/")
    parser.add_argument("--dockerfiles", required=True,
                        help="Dockerfile ZIP archive, directory, or single Dockerfile")
    parser.add_argument("--hadolint", default="hadolint", help="Hadolint executable/path")
    parser.add_argument("--output-dir", type=Path, help="Directory for this run's output")
    parser.add_argument("--max-files", type=int, default=None,
                        help="Only scan this many Dockerfiles for a test run")
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--reuse-yaml", nargs=2, metavar=("FIRST_YAML", "SECOND_YAML"),
                        help="Use existing Task 1 YAMLs rather than rerunning Gemma")
    args = parser.parse_args(argv)
    run_project(args.first_pdf, args.second_pdf, args.dockerfiles, args.hadolint,
                args.output_dir, args.max_files, args.batch_size, args.reuse_yaml)


if __name__ == "__main__":
    main()
