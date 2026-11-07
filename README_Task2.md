# Task 2 — Comparator

Implements exactly three public functions and three pytest test cases.

## Run

From this folder:

```powershell
python -m pip install PyYAML pytest
python -m pytest tests/test_comparator.py -v
python run_task2.py inputs/docker-cis-v0-kdes.yaml inputs/docker-cis-v1-kdes.yaml
```

The generated outputs are:
- `outputs/element_name_differences.txt`
- `outputs/element_requirement_differences.txt`

Requirement comparison uses full requirement text as stored in Riya's current YAML.
This detects textual changes, but can also report minor wording differences. It does
not assume that `element1` in one YAML corresponds to `element1` in another.
It matches KDEs by name instead. Once Riya updates the YAML, rerun the command.

**Integration:** copy `src/comparator.py` and `tests/test_comparator.py` into
the corresponding folders of the team repository. Ensure PyYAML and pytest
are included in the team's requirements.
