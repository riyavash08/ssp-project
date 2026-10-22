# Task 1 Prompts

Model: google/gemma-3-1b-it (Gemma 3 1B, instruction-tuned).

Each prompt is filled with recommendation lines from the source document. The placeholder below marks that text.

## zero-shot

```text
Identify the key data elements in this security requirements document.

A key data element has a short name and one or more recommendation identifiers from the document. Group identifiers only when they are the same control for different files or paths. Include every identifier in the document, and do not invent identifiers. 9.9.9 is only a format sample.

Return YAML only. Do not use Markdown.
element1:
  name: Short name
  requirements:
    - 9.9.9

DOCUMENT:
[DOCUMENT TEXT GOES HERE]
```

## few-shot

```text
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
[DOCUMENT TEXT GOES HERE]

Return YAML only. Do not use Markdown.
```

## chain-of-thought

```text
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
[DOCUMENT TEXT GOES HERE]
```

