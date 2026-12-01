# CIS Docker Benchmark Comparison Project

COMP 5700, Fall 2026

Compare CIS Docker Benchmark versions by extracting key data elements (KDEs) with Gemma 3 1B, comparing KDE names and requirements, mapping differences to Hadolint rules, and scanning the supplied Dockerfiles.

## Team

| Name | Banner ID | Auburn email |
|---|---|---|
| Nathan Evans | 904239420 | nee0010@auburn.edu |
| Fabiya Mustari | **ADD NINE-DIGIT BANNER ID** | sfm0024@auburn.edu |
| Riya Vashisht | **ADD NINE-DIGIT BANNER ID** | rzv0028@auburn.edu |

**Task 1 LLM:** google/gemma-3-1b-it (instruction-tuned Gemma 3 1B).

## Project organization

| Task | Code | Tests and deliverables |
|---|---|---|
| Task 1, Extractor | src/extractor.py, run_task1.py | tests/test_extractor.py, PROMPT.md, outputs/*-kdes.yaml, outputs/llm-output.txt |
| Task 2, Comparator | src/comparator.py, run_task2.py | tests/test_comparator.py, outputs/element_name_differences.txt, outputs/element_requirement_differences.txt |
| Task 3, Executor | src/executor.py, run_task3.py | tests/test_executor.py, outputs/hadolint_rules.txt, outputs/hadolint_results.csv |
| Integration and packaging | run_project.py, generate_v2.py, run_all_pairs.py, build_windows.ps1 | tests/test_integration.py, tests/test_final_helpers.py, .github/workflows/ |

## Install on Windows

Use 64-bit Python 3.11. From the repository folder:

    py -3.11 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    .\.venv\Scripts\python.exe -m pytest -v

Download the Windows executable from the official [Hadolint releases](https://github.com/hadolint/hadolint/releases), rename it hadolint.exe, and place it in the repository folder. Put the instructor-supplied dockerfiles.zip beside it. Keep those files out of Git. PDFs are expected under inputs/ locally.

The Gemma model may require accepting access terms and authenticating with Hugging Face: [google/gemma-3-1b-it](https://huggingface.co/google/gemma-3-1b-it).

## Reproduce the v2 KDE extraction

All three benchmark YAMLs (v0, v1, v2) and the corresponding LLM logs have already been generated and are included in outputs/. To reproduce v2 from scratch after moving aside the existing output or using `--force`:

    .\.venv\Scripts\python.exe generate_v2.py

This uses the **original** src/extractor.py and saves outputs/docker-cis-v2-kdes.yaml and outputs/llm-output-v2.txt. Use --force to replace an existing v2 output. The v2 extraction has already been completed with Gemma on the supplied v2 PDF: 31 chunks, 93 model calls, 102 elements, and all 118 recommendation identifiers detected by the extractor accounted for. It can be rerun using `--force` if needed.

To run Task 1 on any chosen PDF pair, including identical PDFs:

    .\.venv\Scripts\python.exe run_task1.py docker-cis-v1.pdf docker-cis-v1.pdf

For a repeated input, the two generated YAML files have separate -1 and -2 suffixes.

## Run each task separately

    .\.venv\Scripts\python.exe run_task2.py outputs/docker-cis-v0-kdes.yaml outputs/docker-cis-v1-kdes.yaml
    .\.venv\Scripts\python.exe run_task3.py --dockerfiles dockerfiles.zip --hadolint .\hadolint.exe

Task 3 also supports --yaml-a and --yaml-b to regenerate Task 2 reports. It scans large archives in batches and checkpoints results for safe resumption.

## Run the integrated program

Actual Gemma extraction followed by comparison and a 10-Dockerfile scan:

    .\.venv\Scripts\python.exe run_project.py inputs/docker-cis-v0.pdf inputs/docker-cis-v2.pdf --dockerfiles dockerfiles.zip --hadolint .\hadolint.exe --max-files 10

To reuse genuine previously generated YAMLs rather than rerun the model:

    .\.venv\Scripts\python.exe run_project.py inputs/docker-cis-v0.pdf inputs/docker-cis-v2.pdf --dockerfiles dockerfiles.zip --hadolint .\hadolint.exe --max-files 10 --reuse-yaml outputs/docker-cis-v0-kdes.yaml outputs/docker-cis-v2-kdes.yaml

Remove --max-files 10 to scan the entire Dockerfile archive. Comparison outputs go into separate folders under outputs/runs/ so runs do not overwrite each other.

## Verify the five required combinations

All five benchmark combinations were verified successfully with the real YAMLs and ten Dockerfiles per comparison:

    .\.venv\Scripts\python.exe run_all_pairs.py --dockerfiles dockerfiles.zip --hadolint .\hadolint.exe

This command tests v0/v1, v0/v2, v1/v2, v1/v1, and v2/v2 using existing generated YAMLs and 10 real Dockerfiles per combination. All five combinations passed in the recorded local verification, with 0 Hadolint execution failures. The default is a fast **sample**; use --full for a full Hadolint scan for each pair. This helper reuses YAMLs and does not itself rerun the LLM.

## Build the PyInstaller executable

    .\build_windows.ps1
    .\dist\CISDockerComparison\CISDockerComparison.exe --help
    .\dist\CISDockerComparison\CISDockerComparison.exe inputs/docker-cis-v0.pdf inputs/docker-cis-v1.pdf --dockerfiles dockerfiles.zip --hadolint .\hadolint.exe --max-files 10 --reuse-yaml outputs/docker-cis-v0-kdes.yaml outputs/docker-cis-v1-kdes.yaml
    .\verify_executable.ps1

Keep the **entire** dist/CISDockerComparison/ directory. The same executable accepts all five required PDF pairs. Without --reuse-yaml, the executable invokes Gemma and may require a model download and license access. PDFs, Dockerfiles, and the separate Hadolint executable are supplied by the user; they are not bundled in the executable.

GitHub Actions runs tests and builds the Windows executable on push and pull requests. The Windows workflow smoke-tests the executable, downloads Hadolint, runs the packaged executable against all five supported PDF pairings with a sample Dockerfile and the already extracted YAMLs, then uploads the executable artifact when the checks pass. `verify_executable.ps1` performs the same checks locally, using up to 10 Dockerfiles from Downloads/dockerfiles.zip when present (or a generated sample Dockerfile otherwise). The script automatically downloads Hadolint 2.15.1 if it is not already in the project root. GitHub Actions does not receive local `git status` events.

## Existing full Task 3 scan

Hadolint 2.15.1 processed 397,567 Dockerfiles, of which 397,565 scanned successfully; 2 produced internal Hadolint errors. outputs/hadolint_results.csv contains 1,207,383 result rows. The exact headers are FilePath,DefaultSeverity,RULEID,COUNT. If no Hadolint rules map to the comparison differences, the scanner uses all default rules as required.

## Before submission

- Replace the two missing nine-digit Banner IDs above.
- Gemma v2 extraction and all five sample pairings have been completed and verified using the source program. The Windows build now executes all five pairings as part of its automated check; confirm its successful GitHub Actions run and artifact before submitting.
- **Check rights before making the repository public.** Benchmark PDFs are tracked in the existing repository and its history. Deleting PDF files in a later commit does not erase them from Git history. Obtain redistribution permission or publish a clean-history repository excluding the PDFs, and supply the PDFs as local input as permitted by the instructor.
- Provide the passing Actions logs, executable artifact, and public submission URL as required.

**Deadline:** December 1, 2026, 11:59 PM CST. [Submission form](https://forms.office.com/r/fMQeqiUbK3).
