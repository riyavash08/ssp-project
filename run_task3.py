"""Run Task 3 using the two comparison reports produced by Task 2."""
import argparse
from pathlib import Path
from src.executor import (load_difference_reports, map_differences_to_hadolint,
                          execute_hadolint, write_results_csv)


def main():
    parser = argparse.ArgumentParser(description="Task 3 Hadolint executor")
    parser.add_argument("--yaml-a", default=None,
                        help="Optional first YAML. Provide with --yaml-b to regenerate Task 2 reports")
    parser.add_argument("--yaml-b", default=None,
                        help="Optional second YAML. Provide with --yaml-a to regenerate Task 2 reports")
    parser.add_argument("--names", default="outputs/element_name_differences.txt")
    parser.add_argument("--requirements", default="outputs/element_requirement_differences.txt")
    parser.add_argument("--third-report", default=None)
    parser.add_argument("--dockerfiles", required=True,
                        help="Dockerfile ZIP archive, directory or single Dockerfile")
    parser.add_argument("--hadolint", default="hadolint", help="Hadolint executable or path")
    parser.add_argument("--output-dir", default="outputs")
    parser.add_argument("--batch-size", type=int, default=64,
                        help="Dockerfiles per Hadolint command (default: 64)")
    parser.add_argument("--max-files", type=int, default=None,
                        help="Scan only this many Dockerfiles for a TEST run; omit for a full scan")
    parser.add_argument("--progress-every", type=int, default=10000)
    parser.add_argument("--no-checkpoint", action="store_true",
                        help="Disable the resumable checkpoint (not recommended for a full scan)")
    args = parser.parse_args()

    output = Path(args.output_dir)
    if bool(args.yaml_a) != bool(args.yaml_b):
        parser.error("--yaml-a and --yaml-b must be provided together")
    names_report = args.names
    requirements_report = args.requirements
    if args.yaml_a and args.yaml_b:
        from src.comparator import (load_yaml_files, compare_element_names,
                                    compare_element_requirements)
        output.mkdir(parents=True, exist_ok=True)
        first, second = load_yaml_files(args.yaml_a, args.yaml_b)
        names_report = output / "element_name_differences.txt"
        requirements_report = output / "element_requirement_differences.txt"
        compare_element_names(first, second, names_report)
        compare_element_requirements(first, second, requirements_report)
        print(f"Generated comparison reports for {args.yaml_a} and {args.yaml_b}")
    reports = load_difference_reports(names_report, requirements_report, args.third_report)
    rules_file = output / "hadolint_rules.txt"
    rules = map_differences_to_hadolint(reports, rules_file)
    print("Mapped rules:", ", ".join(rules) if rules else "none; running all default rules")
    if args.max_files is not None:
        print("SAMPLE MODE: output is NOT a full dataset scan")
    findings = execute_hadolint(rules_file, args.dockerfiles, args.hadolint,
                                batch_size=args.batch_size,
                                max_files=args.max_files,
                                progress_every=args.progress_every,
                                checkpoint_path=(None if args.no_checkpoint else
                                                 output / "hadolint_checkpoint.sqlite3"),
                                failures_report=output / "hadolint_failures.csv")
    summary_file = output / "hadolint_results.csv"
    summary = write_results_csv(findings, summary_file)
    print(f"Saved {len(summary):,} result rows to {summary_file}")


if __name__ == "__main__":
    main()
