from pathlib import Path
import pytest
from src.comparator import (
    load_yaml_files, compare_element_names, compare_element_requirements,
    NO_NAME_DIFFERENCES, NO_REQUIREMENT_DIFFERENCES
)


def test_load_yaml_files(tmp_path):
    a, b = tmp_path / "a.yaml", tmp_path / "b.yaml"
    a.write_text("element1:\n  name: Docker audit\n  requirements:\n    - 1.1.1\n")
    b.write_text("element1:\n  name: Docker audit\n  requirements:\n    - 1.1.2\n")
    first, second = load_yaml_files(a, b)
    assert first["element1"]["requirements"] == ["1.1.1"]
    assert second["element1"]["requirements"] == ["1.1.2"]
    with pytest.raises(ValueError):
        load_yaml_files(a, tmp_path / "wrong.txt")


def test_compare_element_names(tmp_path):
    a = {"element1": {"name": "Audit", "requirements": ["1.1"]}}
    b = {"element8": {"name": "Network", "requirements": ["1.1"]}}
    out = tmp_path / "names.txt"
    assert compare_element_names(a, b, out) == ["Audit", "Network"]
    assert out.read_text() == "Audit\nNetwork"
    assert compare_element_names(a, a, out) == []
    assert out.read_text() == NO_NAME_DIFFERENCES


def test_compare_element_requirements(tmp_path):
    a = {"element1": {"name": "Audit", "requirements": ["1.1", "1.2"]}}
    b = {"element8": {"name": "Audit", "requirements": ["1.1", "1.3"]}}
    out = tmp_path / "requirements.txt"
    assert compare_element_requirements(a, b, out) == [("Audit", "1.2"), ("Audit", "1.3")]
    assert out.read_text() == "Audit,1.2\nAudit,1.3"
    assert compare_element_requirements(a, a, out) == []
    assert out.read_text() == NO_REQUIREMENT_DIFFERENCES
