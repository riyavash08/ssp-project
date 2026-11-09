"""Task 1: extract key data elements from CIS Docker Benchmark PDFs.

The six required functions are:

1. validate_and_read_pdfs
2. build_zero_shot_prompt
3. build_few_shot_prompt
4. build_chain_of_thought_prompt
5. extract_kdes
6. save_llm_logs
"""

from __future__ import annotations

import gc
import json
import logging
import re
import time
from pathlib import Path

import torch
import yaml
from pypdf import PdfReader
from transformers import AutoModelForCausalLM, AutoTokenizer


MODEL_NAME = "google/gemma-3-1b-it"

PROMPT_STRATEGIES = ("zero-shot", "few-shot", "chain-of-thought")

# Example identifiers used only inside the few-shot prompt.
# They are rejected if the model copies them into a real answer.
EXAMPLE_IDS = {"9.9.1", "9.9.2", "9.9.3", "9.9.9"}

# Prompt builders still accept a long document, but each Gemma call
# receives only a few recommendation lines so the YAML can finish.
MAXPDF_LENGTH = 40000
BATCH_CHAR_BUDGET = 300
RAW_CHUNK_SIZE = 3500
MAX_NEW_TOKENS = 220

# Titles are not required to start with "Ensure". Recommendations such as
# 2.1 and 2.9 use a different verb, then "(Automated)" or "(Manual)".
# The title stops before another control number or a page header so a
# section title cannot swallow the next recommendation.
RECOMMENDATION_RE = re.compile(
    r"(?P<id>\d+\.\d+(?:\.\d+)*)[ \t]+"
    r"(?P<title>(?:(?!\((?:Automated|Manual)\)|Page |\d+\.\d+|Profile Applicability).){5,220})"
    r"\((?:Automated|Manual)\)",
    re.DOTALL,
)
ID_RE = re.compile(r"\d+\.\d+(?:\.\d+)*")
LOG_FIELDS = ("*LLM Name*", "*Prompt Used*", "*Prompt Type*", "*LLM Output*")


def validate_and_read_pdfs(pdf_paths):
    """Validate PDF inputs and return extracted text keyed by file stem.

    Checks that each path is an existing, non-empty, unencrypted PDF
    whose header is ``%PDF-`` and whose pages contain extractable text.
    """
    if not pdf_paths:
        raise ValueError("At least one PDF path must be provided.")

    documents = {}
    for pdf_path in pdf_paths:
        path = Path(pdf_path)
        if path.suffix.lower() != ".pdf":
            raise ValueError(f"Not a PDF file: {path}")
        if not path.exists():
            raise FileNotFoundError(f"PDF file not found: {path}")
        if not path.is_file():
            raise ValueError(f"PDF path is not a file: {path}")
        if path.stat().st_size == 0:
            raise ValueError(f"PDF file is empty: {path}")

        with path.open("rb") as handle:
            header = handle.read(5)
        if header != b"%PDF-":
            raise ValueError(f"File is not a valid PDF: {path}")

        try:
            logging.getLogger("pypdf").setLevel(logging.ERROR)
            reader = PdfReader(str(path))
            if reader.is_encrypted:
                raise ValueError(f"PDF is encrypted: {path}")
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f"Could not read PDF {path}: {exc}") from exc

        text = text.strip()
        if not text:
            raise ValueError(f"No extractable text found in PDF: {path}")

        documents[path.stem] = text
        print(f"Read {path.name}: {len(text):,} characters", flush=True)

    return documents


def build_zero_shot_prompt(document_text, max_chars=MAXPDF_LENGTH):
    """Build a zero-shot prompt that asks for key data elements."""
    document_text = _truncate_document(_require_text(document_text), max_chars)
    return f"""
Identify the key data elements in this security requirements document.

A key data element has a short name and one or more recommendation identifiers from the document. Group identifiers only when they are the same control for different files or paths. Include every identifier in the document, and do not invent identifiers. 9.9.9 is only a format sample.

Return YAML only. Do not use Markdown.
element1:
  name: Short name
  requirements:
    - 9.9.9

DOCUMENT:
{document_text}
""".strip()


def build_few_shot_prompt(document_text, max_chars=MAXPDF_LENGTH):
    """Build a few-shot prompt that shows one completed grouping."""
    document_text = _truncate_document(_require_text(document_text), max_chars)
    return f"""
Identify the key data elements in a security requirements document. Follow the example.

Example 1:
9.9.1 Ensure auditing is configured for Docker files and directories - /etc/docker
9.9.2 Ensure auditing is configured for Docker files and directories - /var/lib/docker
9.9.3 Ensure a separate partition for containers has been created

Output:
element1:
  name: Docker file auditing
  requirements:
    - 9.9.1
    - 9.9.2
element2:
  name: Container storage partition
  requirements:
    - 9.9.3

9.9.1 and 9.9.2 share an element because they are the same control for different paths. Do not copy 9.9.1, 9.9.2, or 9.9.3 unless they appear in the document.

DOCUMENT:
{document_text}

Return YAML only. Do not use Markdown.
""".strip()


def build_chain_of_thought_prompt(document_text, max_chars=MAXPDF_LENGTH):
    """Build a chain-of-thought prompt for key data element extraction."""
    document_text = _truncate_document(_require_text(document_text), max_chars)
    return f"""
Identify the key data elements in this security requirements document.

Think step by step:
1. Read each recommendation identifier in the document.
2. Group identifiers that are the same control for different files or paths.
3. Give every other identifier its own short name.
4. Include every identifier from the document. Do not invent identifiers. 9.9.9 is only a format sample.

Do not print the steps. Return YAML only.
element1:
  name: Short name
  requirements:
    - 9.9.9

DOCUMENT:
{document_text}
""".strip()


def extract_kdes(
    model,
    tokenizer,
    document_text,
    log_records=None,
    output_path=None,
    log_path=None,
    max_new_tokens=MAX_NEW_TOKENS,
):
    """Identify key data elements with Gemma 3 1B and all three prompts.

    The model is called once per prompt type for every chunk of the
    document. Requirement identifiers returned by the model are expanded
    back to the requirement text taken from the document. The result is a
    nested dictionary::

        element1:
          name: ...
          requirements:
            - ...

    When ``output_path`` is set, that dictionary is saved as YAML.
    """
    if not isinstance(document_text, str) or not document_text.strip():
        raise ValueError("document_text must be a non-empty string.")
    if model is None or tokenizer is None:
        raise ValueError("A Gemma model and tokenizer are required.")
    if log_records is None:
        log_records = []

    batches = build_document_batches(document_text)
    total_requirements = sum(len(batch["records"]) for batch in batches)
    print(
        f"Prepared {len(batches)} chunk(s) covering {total_requirements} requirements",
        flush=True,
    )

    collected = []
    for batch_number, batch in enumerate(batches, start=1):
        id_map = batch["id_map"]
        found_ids = set()
        batch_elements = []
        print(
            f"  Chunk {batch_number}/{len(batches)} "
            f"({len(batch['records'])} requirements)",
            flush=True,
        )
        started = time.time()
        prompts = [
            _prompt_for_strategy(batch["text"], strategy)
            for strategy in PROMPT_STRATEGIES
        ]
        token_budget = max(max_new_tokens, 55 * max(len(batch["records"]), 1) + 40)
        try:
            responses = _generate_prompts(
                model,
                tokenizer,
                prompts,
                max_new_tokens=token_budget,
            )
        except Exception as exc:
            print(f"    Generation failed ({exc}); retrying one prompt at a time.", flush=True)
            responses = [
                _generate(model, tokenizer, prompt, token_budget)
                for prompt in prompts
            ]

        records_by_id = {
            record["id"]: record for record in batch["records"]
        }

        for strategy, prompt, response_text in zip(PROMPT_STRATEGIES, prompts, responses):
            log_records.append(
                {
                    "*LLM Name*": MODEL_NAME,
                    "*Prompt Used*": prompt,
                    "*Prompt Type*": strategy,
                    "*LLM Output*": response_text,
                }
            )
            if log_path is not None:
                save_llm_logs(log_records, log_path)

            try:
                parsed = parse_extraction_response(response_text)
            except ValueError as exc:
                print(
                    f"    Warning: could not parse {strategy} "
                    f"chunk {batch_number}: {exc}",
                    flush=True,
                )
                continue

            for element in parsed["elements"]:
                ordered_ids = []
                loose_requirements = []
                for raw in element["requirements"]:
                    for piece in _split_id_list(raw):
                        requirement, rec_id = _ground_requirement(piece, id_map)
                        if requirement is None:
                            continue
                        if rec_id:
                            found_ids.add(rec_id)
                            if rec_id not in ordered_ids:
                                ordered_ids.append(rec_id)
                        else:
                            loose_requirements.append(requirement)
                if ordered_ids:
                    batch_elements.extend(
                        _elements_from_ids(
                            element["name"],
                            ordered_ids,
                            records_by_id,
                        )
                    )
                elif loose_requirements:
                    batch_elements.append(
                        {
                            "name": element["name"],
                            "requirements": loose_requirements,
                        }
                    )

        if id_map:
            for record in batch["records"]:
                if record["id"] not in found_ids:
                    batch_elements.append(
                        {
                            "name": record["short_name"],
                            "requirements": [record["text"]],
                        }
                    )

        collected.extend(batch_elements)
        print(
            f"    Finished chunk {batch_number} in {time.time() - started:.0f}s "
            f"({len(found_ids)} named by Gemma)",
            flush=True,
        )
        if output_path is not None:
            save_kdes_yaml(
                elements_to_nested(merge_repeated_controls(collected)),
                output_path,
            )

    if not collected:
        print("    Model output was not usable. Using requirement-text fallback.", flush=True)
        collected = categorized_elements(document_text)

    nested = elements_to_nested(merge_repeated_controls(collected))
    valid, issues = validate_kde_schema(nested)
    if not valid:
        print(f"    Schema check failed ({'; '.join(issues)}). Using requirement-text fallback.", flush=True)
        nested = elements_to_nested(merge_repeated_controls(categorized_elements(document_text)))
    if output_path is not None:
        save_kdes_yaml(nested, output_path)
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    return nested


def save_llm_logs(records, output_path):
    """Write every LLM call to a text file with the required headings."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    blocks = []
    for record in records:
        missing = [field for field in LOG_FIELDS if field not in record]
        if missing:
            raise ValueError(
                f"Log record is missing required fields: {missing}"
            )
        blocks.append(
            "\n\n".join(f"{field}\n{record[field]}" for field in LOG_FIELDS)
        )

    text = "\n\n".join(blocks)
    if text:
        text += "\n"
    output_path.write_text(text, encoding="utf-8")


def load_gemma(model_name=MODEL_NAME):
    """Load the instruction-tuned Gemma 3 1B model once for reuse."""
    tokenizer = AutoTokenizer.from_pretrained(model_name)
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token

    if torch.backends.mps.is_available():
        model = AutoModelForCausalLM.from_pretrained(
            model_name,
            dtype=torch.float16,
        )
        model.to("mps")
    elif torch.cuda.is_available():
        model = AutoModelForCausalLM.from_pretrained(
            model_name,
            dtype=torch.float16,
            device_map="auto",
        )
    else:
        model = AutoModelForCausalLM.from_pretrained(
            model_name,
            dtype=torch.float32,
        )

    model.eval()
    return tokenizer, model


def build_document_batches(document_text):
    """Turn recommendation sections into model-sized chunks.

    CIS recommendation headings are the requirements. When none are found,
    the raw text is split into character chunks so a short document can
    still be sent to the model.
    """
    records = extract_recommendations(document_text)
    if not records:
        chunks = split_text_into_chunks(document_text, RAW_CHUNK_SIZE)
        return [
            {"text": chunk, "records": [], "id_map": {}}
            for chunk in chunks
        ]

    batches = []
    current = []
    current_size = 0

    for record in records:
        line_size = len(_prompt_line(record)) + 1
        over_budget = current and current_size + line_size > BATCH_CHAR_BUDGET
        if over_budget:
            batches.append(_batch_from_records(current))
            current = []
            current_size = 0
        current.append(record)
        current_size += line_size

    if current:
        batches.append(_batch_from_records(current))
    return batches


def extract_recommendations(document_text):
    """Pull CIS recommendations out of benchmark text.

    A recommendation is an identifier, a title, and an Automated or Manual
    label, followed by Profile Applicability. The title does not have to
    start with "Ensure".
    """
    matches = []
    for match in RECOMMENDATION_RE.finditer(document_text):
        window = document_text[match.end(): match.end() + 250]
        title = match.group("title")
        if "Profile Applicability" not in window:
            continue
        if "Profile Applicability" in title or "Page " in title:
            continue
        if matches and match.start() - matches[-1].start() < 40:
            continue
        matches.append(match)

    records = []
    seen_ids = set()
    for index, match in enumerate(matches):
        end = (
            matches[index + 1].start()
            if index + 1 < len(matches)
            else match.end() + 6000
        )
        block = document_text[match.start():end]
        title = re.sub(r"\s+", " ", match.group("title")).strip()
        title = title.rstrip(" .:-")
        rec_id = match.group("id")
        if rec_id in seen_ids or rec_id in EXAMPLE_IDS:
            continue
        seen_ids.add(rec_id)

        remediation = _labeled_section(
            block,
            "Remediation",
            ("Default Value", "References", "CIS Controls", "Additional Information"),
        )
        description = _labeled_section(
            block,
            "Description",
            ("Rationale", "Impact", "Audit", "Remediation"),
        )
        action = remediation or description
        action = _clean_action(action)

        text = f"{rec_id} {title}."
        if action:
            text = f"{text} {action}"
        records.append(
            {
                "id": rec_id,
                "title": title,
                "short_name": _short_name(title),
                "text": text,
            }
        )
    return records


def parse_extraction_response(response_text):
    """Parse a model response into ``{"elements": [...]}``."""
    if not isinstance(response_text, str) or not response_text.strip():
        raise ValueError("Model response was empty.")

    elements_source = _elements_from_payload(_load_model_payload(response_text))

    elements = []
    for element in elements_source:
        if not isinstance(element, dict):
            continue
        name = element.get("name")
        requirements = element.get("requirements")
        if not isinstance(name, str) or not name.strip():
            continue
        if isinstance(requirements, str):
            requirements = [requirements]
        if not isinstance(requirements, list):
            continue

        clean_requirements = []
        seen = set()
        for requirement in requirements:
            if not isinstance(requirement, str):
                continue
            requirement = re.sub(r"\s+", " ", requirement).strip()
            key = requirement.casefold()
            if requirement and key not in seen and key not in {item.casefold() for item in EXAMPLE_IDS}:
                # Drop bare copies of the few-shot example identifiers.
                if requirement in EXAMPLE_IDS:
                    continue
                clean_requirements.append(requirement)
                seen.add(key)
        if clean_requirements:
            elements.append(
                {
                    "name": re.sub(r"\s+", " ", name).strip(),
                    "requirements": clean_requirements,
                }
            )
    return {"elements": elements}


def merge_repeated_controls(elements):
    """Combine requirements that are the same control on different paths.

    Gemma often emits one element per line, or a vague shared name. Repeated
    CIS controls such as file-audit rules stay under one element, and a
    short model-written name is kept when it is usable.
    """
    buckets = {}
    order = []
    for element in elements:
        for requirement in element["requirements"]:
            key = _control_key_from_requirement(requirement)
            if key not in buckets:
                buckets[key] = {"names": [], "requirements": []}
                order.append(key)
            bucket = buckets[key]
            for candidate in (element["name"], _title_name(requirement)):
                if candidate and candidate not in bucket["names"]:
                    bucket["names"].append(candidate)
            known = {item.casefold() for item in bucket["requirements"]}
            if requirement.casefold() not in known:
                bucket["requirements"].append(requirement)

    return [
        {
            "name": _best_name(buckets[key]["names"]),
            "requirements": buckets[key]["requirements"],
        }
        for key in order
        if buckets[key]["requirements"]
    ]


def _control_key_from_requirement(requirement):
    match = ID_RE.match(requirement)
    body = requirement[match.end():].strip() if match else requirement
    title = body.split(".", 1)[0]
    return _control_key(title)


def _title_name(requirement):
    match = ID_RE.match(requirement)
    body = requirement[match.end():].strip() if match else requirement
    title = body.split(".", 1)[0]
    title = re.sub(r"\s+-\s+/\S+", "", title).strip()
    title = re.sub(r"^Ensure\s+", "", title, count=1, flags=re.IGNORECASE).strip()
    if not title:
        return "Security requirement"
    return title[:1].upper() + title[1:]


def _best_name(names):
    rejected = "short name from the recommendation"

    def score(name):
        words = [word for word in name.split() if word]
        if "_" in name or name.casefold().strip() == rejected:
            return (3, 0, len(name))
        if len(words) < 2:
            return (2, 0, len(name))
        has_path = 1 if "/" in name else 0
        return (has_path, abs(len(words) - 5), len(name))

    usable = list(names) or ["Security requirement"]
    return min(usable, key=score)


def elements_to_nested(elements):
    """Convert a list of elements to element1, element2, ... keys."""
    nested = {}
    for number, element in enumerate(elements, start=1):
        nested[f"element{number}"] = {
            "name": element["name"],
            "requirements": list(element["requirements"]),
        }
    return nested


def save_kdes_yaml(result, output_path):
    """Save the nested key-data-element dictionary as YAML."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(
            result,
            handle,
            sort_keys=False,
            allow_unicode=True,
            default_flow_style=False,
        )


def split_text_into_chunks(text, chunk_size):
    """Split text into chunks, preferring paragraph breaks."""
    text = text.strip()
    if not text:
        return []
    if len(text) <= chunk_size:
        return [text]

    chunks = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        if end < len(text):
            split_at = text.rfind("\n", start, end)
            if split_at > start + chunk_size // 2:
                end = split_at
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end <= start:
            end = start + chunk_size
        start = end
    return chunks


def _require_text(document_text):
    if not isinstance(document_text, str) or not document_text.strip():
        raise ValueError("document_text must be a non-empty string.")
    return document_text


def _truncate_document(document_text, max_chars):
    if len(document_text) <= max_chars:
        return document_text
    return document_text[:max_chars] + "..."


def validate_kde_schema(kde_dict):
    """Check the nested element1/name/requirements schema."""
    issues = []
    if not isinstance(kde_dict, dict) or not kde_dict:
        return False, ["Top-level KDE object must be a non-empty dictionary."]

    for element_key, element_value in kde_dict.items():
        if not str(element_key).startswith("element"):
            issues.append(f"Invalid key '{element_key}'. Keys must use the pattern elementN.")
        if not isinstance(element_value, dict):
            issues.append(f"{element_key} must map to a dictionary.")
            continue
        name = element_value.get("name")
        requirements = element_value.get("requirements")
        if not isinstance(name, str) or not name.strip():
            issues.append(f"{element_key}.name must be a non-empty string.")
        if not isinstance(requirements, list) or not requirements:
            issues.append(f"{element_key}.requirements must be a non-empty list.")
            continue
        for index, requirement in enumerate(requirements, start=1):
            if not isinstance(requirement, str) or not requirement.strip():
                issues.append(
                    f"{element_key}.requirements[{index}] must be a non-empty string."
                )
    return len(issues) == 0, issues


def categorized_elements(document_text):
    """Group requirement lines when the model does not return usable YAML."""
    records = extract_recommendations(document_text)
    if records:
        return [
            {"name": record["short_name"], "requirements": [record["text"]]}
            for record in records
        ]

    pattern = re.compile(
        r"^(?:[-*]|\d+[.)])\s+|\b(?:shall|must|should|required|ensure)\b",
        flags=re.IGNORECASE,
    )
    requirements = []
    seen = set()
    for line in document_text.splitlines():
        line = line.strip()
        if not line or not pattern.search(line):
            continue
        cleaned = re.sub(r"^(?:[-*]|\d+[.)])\s+", "", line).strip()
        key = cleaned.casefold()
        if cleaned and key not in seen:
            seen.add(key)
            requirements.append(cleaned)
    if not requirements:
        requirements = ["No explicit requirements detected. Manual review recommended."]
    return [{"name": "General Requirements", "requirements": requirements[:12]}]


def _prompt_for_strategy(document_text, strategy):
    builders = {
        "zero-shot": build_zero_shot_prompt,
        "few-shot": build_few_shot_prompt,
        "chain-of-thought": build_chain_of_thought_prompt,
    }
    try:
        return builders[strategy](document_text)
    except KeyError as exc:
        raise ValueError(
            f"Unknown strategy {strategy!r}. "
            f"Choose from: {', '.join(builders)}"
        ) from exc


def _prompt_line(record):
    """Short line sent to Gemma. The YAML keeps the full requirement text."""
    return f"{record['id']} {record['title']}"


def _batch_from_records(records):
    lines = "\n".join(_prompt_line(record) for record in records)
    return {
        "text": lines,
        "records": list(records),
        "id_map": {record["id"]: record["text"] for record in records},
    }


def _labeled_section(block, label, end_labels):
    endings = "|".join(re.escape(item) for item in end_labels)
    match = re.search(
        rf"{re.escape(label)}:\s*(.*?)(?=\n\s*(?:{endings})\s*:|\Z)",
        block,
        flags=re.DOTALL | re.IGNORECASE,
    )
    if not match:
        return ""
    return re.sub(r"\s+", " ", match.group(1)).strip()


def _clean_action(action):
    if not action:
        return ""
    action = re.sub(r"Page\s+\d+", " ", action)
    action = re.sub(r"\s+", " ", action).strip(" -:")
    if len(action) > 240:
        trimmed = action[:240]
        if " " in trimmed:
            trimmed = trimmed.rsplit(" ", 1)[0]
        action = trimmed.rstrip(" ,;:") + "..."
    return action


def _short_name(title):
    name = re.sub(r"^Ensure\s+", "", title, count=1, flags=re.IGNORECASE).strip()
    if not name:
        name = title.strip() or "Security requirement"
    name = name[:1].upper() + name[1:]
    if len(name) > 110:
        name = name[:107].rstrip() + "..."
    return name


def _split_id_list(requirement):
    parts = [part.strip() for part in requirement.split(",")]
    if len(parts) > 1 and all(ID_RE.fullmatch(part) for part in parts):
        return parts
    return [requirement.strip()]


def _ground_requirement(requirement, id_map):
    """Map a model requirement back to document text when an id is known."""
    requirement = requirement.strip()
    if not requirement or requirement in EXAMPLE_IDS:
        return None, None
    if not id_map:
        return requirement, None

    if requirement in id_map:
        return id_map[requirement], requirement

    match = ID_RE.search(requirement)
    if match and match.group(0) in id_map and match.group(0) not in EXAMPLE_IDS:
        return id_map[match.group(0)], match.group(0)
    return None, None


def _elements_from_payload(data):
    """Accept either an elements list or element1/element2 YAML."""
    if isinstance(data, list):
        return data
    if not isinstance(data, dict):
        raise ValueError("Model response must be a JSON object or YAML mapping.")
    if isinstance(data.get("elements"), list):
        return data["elements"]

    elements = []
    for key, value in data.items():
        if str(key).startswith("element") and isinstance(value, dict):
            elements.append(value)
    if elements:
        return elements
    raise ValueError("JSON must contain an 'elements' list.")


def _load_yaml_value(text):
    try:
        value = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ValueError("Model returned invalid YAML.") from exc
    if value is None:
        raise ValueError("Model response did not contain YAML.")
    return value


def _load_model_payload(response_text):
    """Load JSON or YAML, dropping a truncated trailing line if needed."""
    cleaned = re.sub(r"```(?:json|yaml|yml)?", "", response_text, flags=re.IGNORECASE)
    cleaned = cleaned.replace("```", "").strip()
    lines = cleaned.splitlines()
    last_error = ValueError("Model response did not contain JSON or YAML.")

    for end in range(len(lines), 0, -1):
        chunk = "\n".join(lines[:end]).strip()
        if not chunk:
            continue
        for loader in (_load_json_value, _load_yaml_value):
            try:
                return loader(chunk)
            except ValueError as exc:
                last_error = exc
        # A long reply only needs the broken tail removed.
        if len(lines) - end > 12:
            break

    raise last_error


def _load_json_value(text):
    decoder = json.JSONDecoder()
    for index, character in enumerate(text):
        if character not in "{[":
            continue
        try:
            value, _ = decoder.raw_decode(text[index:])
            return value
        except json.JSONDecodeError:
            continue

    starts = [position for position in (text.find("{"), text.find("[")) if position >= 0]
    if not starts:
        raise ValueError("Model response did not contain a JSON object.")

    fragment = text[min(starts):]
    cut = max(fragment.rfind("}"), fragment.rfind("]"))
    if cut == -1:
        raise ValueError("Model returned invalid JSON.")
    fragment = fragment[: cut + 1]
    # Close a truncated list or object. Counts can be fooled by braces
    # inside strings; recommendation JSON rarely needs those.
    fragment += "]" * max(fragment.count("[") - fragment.count("]"), 0)
    fragment += "}" * max(fragment.count("{") - fragment.count("}"), 0)
    try:
        return json.loads(fragment)
    except json.JSONDecodeError as exc:
        raise ValueError("Model returned invalid JSON.") from exc


def _generate_prompts(model, tokenizer, prompts, max_new_tokens):
    """Generate one completion per prompt."""
    return [
        _generate(model, tokenizer, prompt, max_new_tokens)
        for prompt in prompts
    ]


def _elements_from_ids(name, ordered_ids, records_by_id):
    """Keep a model grouping only when the titles are the same control."""
    records = [
        records_by_id[rec_id]
        for rec_id in ordered_ids
        if rec_id in records_by_id
    ]
    if not records:
        return []
    keys = {_control_key(record["title"]) for record in records}
    if len(keys) == 1:
        return [
            {
                "name": name,
                "requirements": [record["text"] for record in records],
            }
        ]
    return [
        {
            "name": record["short_name"],
            "requirements": [record["text"]],
        }
        for record in records
    ]


def _control_key(title):
    """Drop file-path suffixes so repeated controls compare equal."""
    text = title.casefold()
    text = re.sub(r"\s+-\s+/\S+", "", text)
    text = re.sub(r"/[\w./+-]+", "", text)
    text = re.sub(r"\s+", " ", text).strip(" .:-")
    return text


def _generate(model, tokenizer, prompt, max_new_tokens):
    messages = [{"role": "user", "content": prompt}]
    formatted = tokenizer.apply_chat_template(
        messages,
        tokenize=False,
        add_generation_prompt=True,
    )
    inputs = tokenizer(formatted, return_tensors="pt")
    device = getattr(model, "device", None)
    if device is not None:
        inputs = inputs.to(device)

    pad_token_id = tokenizer.pad_token_id
    if pad_token_id is None:
        pad_token_id = tokenizer.eos_token_id

    with torch.inference_mode():
        output_ids = model.generate(
            **inputs,
            max_new_tokens=max_new_tokens,
            do_sample=False,
            repetition_penalty=1.1,
            pad_token_id=pad_token_id,
        )

    new_tokens = output_ids[0][inputs["input_ids"].shape[-1]:]
    return tokenizer.decode(new_tokens, skip_special_tokens=True)
