# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Shared helpers for scanning YAML content for ``<...>`` / ``${...}`` placeholder tokens.

Centralizes YAML-comment stripping so every placeholder scanner behaves identically:
a token that appears only inside a ``#`` comment is documentation (e.g. a
commented-out VPC-endpoint example), NOT a real placeholder, and must never be reported
as a required parameter or an unfilled value.
"""

import re

# Canonical placeholder token used across the real Secure AI Foundations starter kits.
CANONICAL_TOKEN_PATTERN = r"<YOUR_[A-Z0-9_]+>"
# Broad angle-bracket token (inner name captured) used by the requirement-advertising
# scanners, which also surface legacy/friendly tokens beyond the canonical shape.
ANGLE_BRACKET_PATTERN = r"<([^>]+)>"


def strip_yaml_comment(line: str) -> str:
    """Return the line with any trailing YAML comment removed.

    A ``#`` starts a comment when it is at the start of the line or preceded by
    whitespace; a ``#`` inside a token (e.g. a URL fragment) is left intact. This
    is a lightweight heuristic sufficient for placeholder scanning, not a full
    YAML parser.
    """
    if line.lstrip().startswith("#"):
        return ""
    match = re.search(r"\s#", line)
    return line[: match.start()] if match else line


def find_placeholders(content: str, pattern: str = ANGLE_BRACKET_PATTERN) -> list[str]:
    """Run a placeholder regex over ``content`` with YAML comments stripped first.

    Returns ``re.findall`` results for ``pattern`` (whole matches, or the captured
    group when the pattern has one) — but only over the uncommented portion of each
    line, so commented-out example tokens are never surfaced.
    """
    uncommented = "\n".join(strip_yaml_comment(line) for line in content.splitlines())
    return re.findall(pattern, uncommented)


# C0 controls (incl. CR/LF/NUL/TAB), DEL, C1 controls, and the Unicode line/paragraph
# separators YAML treats as line breaks. None may appear in a substituted value.
CONTROL_CHAR_PATTERN = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")


def contains_control_chars(value: str) -> bool:
    """True if ``value`` contains any control / line-break character."""
    return bool(CONTROL_CHAR_PATTERN.search(value))
