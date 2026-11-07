"""Task 2: Compare key data elements from two Task 1 YAML files."""
from pathlib import Path
import yaml

NO_NAME_DIFFERENCES = "NO DIFFERENCES IN REGARDS TO ELEMENT NAMES"
NO_REQUIREMENT_DIFFERENCES = "NO DIFFERENCES IN REGARDS TO ELEMENT REQUIREMENTS"


def load_yaml_files(first_yaml, second_yaml):
    """Function 1: Read and validate the two Task 1 YAML files."""
    def load(path):
        path = Path(path)
        if path.suffix.lower() not in (".yaml", ".yml"):
            raise ValueError(f"Expected YAML file: {path}")
        if not path.is_file():
            raise FileNotFoundError(path)
        with path.open("r", encoding="utf-8") as stream:
            data = yaml.safe_load(stream)
        if not isinstance(data, dict):
            raise ValueError(f"YAML root must be a dictionary: {path}")
        for key, element in data.items():
            if not isinstance(element, dict) or not isinstance(element.get("name"), str):
                raise ValueError(f"Invalid KDE name in {path}: {key}")
            reqs = element.get("requirements")
            if not isinstance(reqs, list) or not all(isinstance(r, str) for r in reqs):
                raise ValueError(f"Invalid KDE requirements in {path}: {key}")
        return data
    return load(first_yaml), load(second_yaml)


def _by_name(elements):
    """Index KDEs by name; preserve requirements even if names repeat."""
    indexed = {}
    for element in elements.values():
        name = element["name"].strip()
        if not name:
            raise ValueError("KDE names cannot be empty")
        indexed.setdefault(name, set()).update(r.strip() for r in element["requirements"])
    return indexed


def compare_element_names(first, second, output_path):
    """Function 2: Write KDE names appearing in only one input."""
    first_names, second_names = set(_by_name(first)), set(_by_name(second))
    differences = sorted(first_names ^ second_names, key=str.casefold)
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(differences) if differences else NO_NAME_DIFFERENCES,
                    encoding="utf-8")
    return differences


def compare_element_requirements(first, second, output_path):
    """Function 3: Write NAME,REQU pairs for added/removed or changed requirements.

    A requirement is compared by its full text, preserving Task 1's YAML format.
    For names present in both files, only changed requirements are written.
    For names present in one file, all their requirements are written.
    """
    a, b = _by_name(first), _by_name(second)
    differences = []
    for name in sorted(set(a) | set(b), key=str.casefold):
        for requirement in sorted(a.get(name, set()) ^ b.get(name, set())):
            differences.append((name, requirement))
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(f"{name},{requirement.replace(chr(10), ' ')}" for name, requirement in differences)
        if differences else NO_REQUIREMENT_DIFFERENCES,
        encoding="utf-8"
    )
    return differences
