# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Global pytest configuration to ensure src directory is in Python path
"""

import sys
from pathlib import Path

import pytest

# Add src directory to Python path so tests can import from it
src_path = Path(__file__).parent / "src"
if str(src_path) not in sys.path:
    sys.path.insert(0, str(src_path))


@pytest.fixture(autouse=True)
def _default_guardrail_optional(monkeypatch):
    """Opt every test out of the Bedrock guardrail-required fail-closed check by
    default (see GenAIConfig._require_guardrail_id), so tests exercising Bedrock
    code paths don't need to know about guardrail wiring. Tests that specifically
    cover the fail-closed/opt-out behavior (tests/app/test_genai_config.py) set
    their own env vars via monkeypatch, which override this default within the
    same test.
    """
    monkeypatch.setenv("MDAA_GUARDRAIL_OPTIONAL", "true")
