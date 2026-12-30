# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Tests that analyze_diagram_requirements never logs the user's hint text.
"""

import asyncio
from unittest import mock

import pytest
from loguru import logger

from app.tools import requirements as requirements_tools

IMAGE = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def _run(hint_text, image=IMAGE, media_type="image/png"):
    """Run analyze_diagram_requirements with the analyzer mocked; return (logs, analyzer, result)."""
    records = []
    handler_id = logger.add(
        lambda m: records.append(str(m)), level="TRACE", format="{level}|{message}"
    )
    analyzer = mock.MagicMock()
    analyzer.analyze_diagram.return_value = mock.MagicMock(name="analysis")
    try:
        with (
            mock.patch.object(
                requirements_tools, "_create_diagram_analyzer", return_value=analyzer
            ),
            mock.patch.object(
                requirements_tools, "_build_analysis_response", return_value={"ok": True}
            ),
        ):
            result = asyncio.run(
                requirements_tools.analyze_diagram_requirements(image, media_type, hint_text)
            )
    finally:
        logger.remove(handler_id)
    return records, analyzer, result


def test_hint_content_not_logged():
    """The user-supplied hint text must not appear anywhere in the emitted logs."""
    hint = "Patient John Doe SSN 123-45-6789 uses this confidential pipeline"
    logs, _, _ = _run(hint)
    joined = "\n".join(logs)
    assert hint not in joined
    assert "John Doe" not in joined
    assert "123-45-6789" not in joined
    assert "confidential" not in joined


def test_truncated_prefix_not_logged():
    """Not even an 80-character prefix of a long hint may be logged."""
    hint = "SECRETPREFIXMARKER " + ("customer-private-detail " * 20)
    logs, _, _ = _run(hint)
    joined = "\n".join(logs)
    assert hint[:80] not in joined
    assert "SECRETPREFIXMARKER" not in joined
    assert "customer-private-detail" not in joined
    assert "with hint:" not in joined


def test_only_length_metadata_logged():
    """The INFO log still records non-sensitive metadata (media type, sizes, hint length)."""
    hint = "three tier web app"
    logs, _, _ = _run(hint)
    info = [r for r in logs if r.startswith("INFO|") and "Analyzing architecture diagram" in r]
    assert len(info) == 1
    line = info[0]
    assert "image/png" in line
    assert f"{len(IMAGE)} bytes" in line
    assert f"({len(hint)} chars)" in line
    assert hint not in line


def test_hint_still_forwarded_to_analyzer():
    """The hint is still passed unchanged to the analyzer and the response is returned."""
    hint = "S3 to Glue to Athena"
    _, analyzer, result = _run(hint)
    analyzer.analyze_diagram.assert_called_once_with(IMAGE, "image/png", hint)
    assert result == {"ok": True}


def test_empty_hint_no_hint_suffix():
    """An empty hint produces no hint clause in the log line."""
    logs, analyzer, _ = _run("")
    line = next(r for r in logs if "Analyzing architecture diagram" in r)
    assert "hint" not in line
    analyzer.analyze_diagram.assert_called_once_with(IMAGE, "image/png", "")


@pytest.mark.parametrize(
    "hint",
    [
        "line1-PRIVATE\nline2-PRIVATE\r\n{curly}-PRIVATE",
        "ünïcødé-PRIVATE 日本語の秘密 🔒-PRIVATE",
        "x" * 10000 + "TAILPRIVATE",
        "P",
    ],
)
def test_special_and_boundary_hints_not_logged(hint):
    """Newlines, braces, unicode, very long and single-char hints are never echoed into logs."""
    logs, _, _ = _run(hint)
    joined = "\n".join(logs)
    assert "PRIVATE" not in joined
    assert "日本語の秘密" not in joined
    assert "x" * 80 not in joined
    line = next(r for r in logs if "Analyzing architecture diagram" in r)
    assert f"({len(hint)} chars)" in line
