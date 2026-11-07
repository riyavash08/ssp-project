"""Run Task 2 with two Task 1 YAML files."""
import argparse
from pathlib import Path
from src.comparator import load_yaml_files, compare_element_names, compare_element_requirements

def main():
    parser = argparse.ArgumentParser(description="Compare two Task 1 KDE YAML files")
    parser.add_argument("first_yaml")
    parser.add_argument("second_yaml")
    parser.add_argument("--output-dir", default="outputs")
    args = parser.parse_args()
    first, second = load_yaml_files(args.first_yaml, args.second_yaml)
    out = Path(args.output_dir)
    names = compare_element_names(first, second, out / "element_name_differences.txt")
    reqs = compare_element_requirements(first, second, out / "element_requirement_differences.txt")
    print(f"Compared YAMLs: {len(names)} name differences, {len(reqs)} requirement entries")
    print(f"Output files: {out.resolve()}")

if __name__ == "__main__":
    main()
