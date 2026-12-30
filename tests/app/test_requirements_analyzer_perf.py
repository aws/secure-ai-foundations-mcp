# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""The deterministic RequirementsAnalyzer's business/technical keyword
extraction must stay linear on period-free text and must cap input length,
rather than running the old [^.]*pattern[^.]* whole-text scan per keyword.
"""

import time

import pytest

from app.utils.genai_security import MAX_REQUIREMENTS_TEXT_LENGTH
from app.utils.requirements_analyzer import RequirementsAnalyzer


@pytest.fixture(scope="module")
def analyzer():
    return RequirementsAnalyzer()


def test_business_and_technical_requirements_still_detected(analyzer):
    """Behavioral equivalence: normal requirements text still surfaces the
    expected business/technical requirement fragments after the rewrite."""
    text = (
        "We need a dashboard for revenue analytics and customer insights. "
        "The platform must provide high availability, encryption, and monitoring."
    )
    analysis = analyzer.analyze_requirements(text)

    assert any("dashboard" in r.lower() for r in analysis.business_requirements)
    assert any("revenue" in r.lower() for r in analysis.business_requirements)
    assert any("availability" in r.lower() for r in analysis.technical_requirements)
    assert any("encryption" in r.lower() for r in analysis.technical_requirements)


def test_period_free_adversarial_text_stays_bounded(analyzer):
    """A long period-free string must not force quadratic-time regex scans."""
    adversarial = ("dashboard analytics revenue customer market " * 4000)[
        : MAX_REQUIREMENTS_TEXT_LENGTH * 2
    ]
    assert "." not in adversarial

    start = time.monotonic()
    analyzer.analyze_requirements(adversarial)
    elapsed = time.monotonic() - start

    assert elapsed < 2.0, f"analysis took {elapsed:.2f}s, expected well under 2s"


def test_input_is_truncated_to_max_length(analyzer):
    """A string far longer than the cap must be truncated, not analyzed whole."""
    oversized = "a" * (MAX_REQUIREMENTS_TEXT_LENGTH * 3)
    analysis = analyzer.analyze_requirements(oversized)

    assert len(analysis.original_text) <= MAX_REQUIREMENTS_TEXT_LENGTH
