"""Run the five required document combinations using existing Task 1 YAML files."""

import argparse
from pathlib import Path

from run_project import run_project

BASE_DIR = Path(__file__).resolve().parent
PAIRS = (("v0", "v1"), ("v0", "v2"), ("v1", "v2"),
         ("v1", "v1"), ("v2", "v2"))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check all five required CIS PDF combinations")
    parser.add_argument("--dockerfiles", required=True, type=Path)
    parser.add_argument("--hadolint", default="hadolint")
    parser.add_argument("--max-files", type=int, default=10,
                        help="Dockerfiles per pair (default: 10); use --full for the entire archive")
    parser.add_argument("--full", action="store_true", help="Scan the full archive for every pair")
    parser.add_argument("--output-dir", type=Path, default=BASE_DIR / "outputs/runs")
    args = parser.parse_args(argv)

    yaml_paths = {version: BASE_DIR / f"outputs/docker-cis-{version}-kdes.yaml"
                  for version in ("v0", "v1", "v2")}
    missing = [str(path) for path in yaml_paths.values() if not path.is_file()]
    if missing:
        parser.error("Missing Gemma YAML(s): " + ", ".join(missing)
                     + ". Run python generate_v2.py to produce v2.")
    if not args.dockerfiles.exists():
        parser.error(f"Dockerfile input not found: {args.dockerfiles}")
    max_files = None if args.full else args.max_files
    if max_files is not None and max_files < 1:
        parser.error("--max-files must be positive")

    results = []
    for first, second in PAIRS:
        print(f"\nChecking docker-cis-{first} vs docker-cis-{second}", flush=True)
        pair_dir = args.output_dir / f"docker-cis-{first}_vs_docker-cis-{second}"
        result = run_project(
            BASE_DIR / f"inputs/docker-cis-{first}.pdf",
            BASE_DIR / f"inputs/docker-cis-{second}.pdf",
            args.dockerfiles,
            hadolint=args.hadolint,
            output_dir=pair_dir,
            max_files=max_files,
            reuse_yaml=[yaml_paths[first], yaml_paths[second]],
        )
        results.append(result)
    print("\nAll five comparisons completed. Outputs:", flush=True)
    for path in results:
        print(f"  {path}", flush=True)
    return results


if __name__ == "__main__":
    main()
