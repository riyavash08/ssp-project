# CIS Docker Benchmark Comparison

COMP 5700 | Fall 2026

Compares CIS Docker Benchmark versions, identifies changes in security requirements using **Gemma 3 1B**, and scans Dockerfiles using **Hadolint**.

## Team

| Name | Banner ID | Auburn email |
| --- | --- | --- |
| Nathan Evans | 904239420 | nee0010@auburn.edu |
| Fabiya Mustari | 904179224 | sfm0024@auburn.edu |
| Riya Vashisht | 904286065 | rzv0028@auburn.edu |

**LLM:** [`google/gemma-3-1b-it`](https://huggingface.co/google/gemma-3-1b-it)

## Project files

| Task | Code | Tests / results |
| --- | --- | --- |
| **1. Extractor** | `src/extractor.py`, `run_task1.py` | `tests/test_extractor.py`, `PROMPT.md`, `outputs/docker-cis-v*-kdes.yaml`, `outputs/llm-output*.txt` |
| **2. Comparator** | `src/comparator.py`, `run_task2.py` | `tests/test_comparator.py`, `outputs/element_*_differences.txt` |
| **3. Executor** | `src/executor.py`, `run_task3.py` | `tests/test_executor.py`, `outputs/hadolint_rules.txt`, `outputs/hadolint_results.csv` |
| **4. Integration / CI** | `run_project.py`, `run_all_pairs.py`, `generate_v2.py`, `build_windows.ps1`, `verify_executable.ps1` | `tests/test_integration.py`, `tests/test_final_helpers.py`, `.github/workflows/` |

## Setup (Windows)

Requires **Python 3.11**, [Hadolint](https://github.com/hadolint/hadolint/releases), and the instructor-supplied `dockerfiles.zip`. Place `hadolint.exe` and `dockerfiles.zip` in the project root. The three benchmark PDFs belong in `inputs/`.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -v
```

All **30 automated tests pass**. The tests do not require downloading Gemma.

For new LLM extraction, accept the [Gemma license](https://huggingface.co/google/gemma-3-1b-it) and sign in using `hf auth login`. The repository already contains previously generated YAMLs and LLM logs.

## Run the project

To compare all five required pairs with existing YAMLs and a sample of **10 Dockerfiles per pair**:

```powershell
.\.venv\Scripts\python.exe run_all_pairs.py --dockerfiles dockerfiles.zip --hadolint .\hadolint.exe
```

Supported pairs: **v0/v1**, **v0/v2**, **v1/v2**, **v1/v1**, and **v2/v2**. Results are saved under `outputs/runs/`. Add `--full` to this command to scan the entire archive for each pair instead of a sample.

To run a single pair with existing Gemma results:

```powershell
.\.venv\Scripts\python.exe run_project.py inputs/docker-cis-v0.pdf inputs/docker-cis-v1.pdf --dockerfiles dockerfiles.zip --hadolint .\hadolint.exe --max-files 10 --reuse-yaml outputs/docker-cis-v0-kdes.yaml outputs/docker-cis-v1-kdes.yaml
```

Remove `--reuse-yaml` and its two file paths to run fresh Gemma extraction. Remove `--max-files 10` to scan the whole Dockerfile archive. You can also run the tasks separately with `run_task1.py`, `run_task2.py`, and `run_task3.py`. To regenerate the v2 YAML, run `python generate_v2.py --force` using the virtual environment.

## Windows executable

GitHub Actions builds the project with **PyInstaller**. From the repository's [Actions page](https://github.com/riyavash08/ssp-project/actions), open a successful **Build Windows executable** run and download **CISDockerComparison-Windows**. Extract it with `CISDockerComparison.exe` and `_internal/` together in `dist/CISDockerComparison/`.

Run one example comparison from the project root:

```powershell
.\dist\CISDockerComparison\CISDockerComparison.exe inputs/docker-cis-v0.pdf inputs/docker-cis-v1.pdf --dockerfiles dockerfiles.zip --hadolint .\hadolint.exe --max-files 10 --reuse-yaml outputs/docker-cis-v0-kdes.yaml outputs/docker-cis-v1-kdes.yaml
```

Test the packaged executable against **all five combinations**:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\verify_executable.ps1
```

The executable was tested with the saved YAMLs. Fresh Gemma inference inside the packaged EXE has not been separately verified. The executable requires the supplied PDFs, Dockerfiles, and Hadolint tool; those are not bundled into it.

## GitHub Actions and `git pull`

`.github/workflows/tests.yml` runs all tests automatically on **pushes and pull requests**. `build-windows.yml` builds and tests the executable. Both can be started manually from GitHub Actions.

**Why a Git hook?** The assignment mentions triggering tests after `git pull`, but GitHub Actions cannot detect a command run on someone's computer. As an additional workaround, `.githooks/post-merge` starts the existing tests workflow after a local pull that performs a merge.

**Enable the hook once per clone:** Install [GitHub CLI](https://cli.github.com/), authenticate with an account that can run the repository's workflow, and run:

```powershell
gh auth login
git config core.hooksPath .githooks
```

Git does not automatically enable shared hooks. This hook does not cover every pull, such as `git pull --rebase` or pulls without a merge. The standard push and pull-request workflows work without it.

## Verified results

- **Gemma:** Three YAML files and prompt logs generated. The v2 YAML contains all **118** recommendation IDs detected in the v2 PDF.
- **Comparisons:** All five pairs were successfully tested; matching-version pairs produced zero differences.
- **Hadolint:** Full scan processed **397,567** Dockerfiles, with **397,565 successful** scans and **2 internal Hadolint errors**. `outputs/hadolint_results.csv` has **1,207,383 rows** and headers `FilePath,DefaultSeverity,RULEID,COUNT`.
- **Tests:** All **30 tests** passed. The packaged executable successfully ran all five sample comparisons with saved YAMLs.

The full Hadolint scan is separate from the smaller five-pair comparison tests. When no relevant Hadolint rules are mapped, the executor uses Hadolint's default rules.

## Submission

Submit the **public GitHub repository** through the [course submission form](https://forms.office.com/r/fMQeqiUbK3). The source, results, workflows, test logs, and Windows executable artifact are available through the repository and its Actions runs.

**Deadline:** December 1, 2026, 11:59 PM CST.

Before making the repository public, confirm that the CIS benchmark PDFs already tracked in its Git history may be redistributed under their applicable terms.
