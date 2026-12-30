# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Grounding coverage for the deterministic RequirementsAnalyzer: SMUS / DataZone
requirements must surface the DATAZONE service (previously unrecognized, so the
pipeline never mapped DataZone/SMUS to the @aws-mdaa/datazone module), and generic
ETL/jobs wording must NOT hallucinate EMR.
"""

import pytest

from app.utils.requirements_analyzer import RequirementsAnalyzer


@pytest.fixture(scope="module")
def analyzer():
    return RequirementsAnalyzer()


@pytest.mark.parametrize(
    "text",
    [
        "Glue ETL jobs visible in a SageMaker Unified Studio (SMUS) project",
        "governed by Amazon DataZone",
        "deploy a SMUS environment for my data team",
        "data processing jobs in a unified studio project",
    ],
)
def test_datazone_is_detected(analyzer, text):
    analysis = analyzer.analyze_requirements(text)
    assert "DATAZONE" in analysis.aws_services, analysis.aws_services


def test_generic_etl_does_not_hallucinate_emr(analyzer):
    analysis = analyzer.analyze_requirements(
        "I need Glue ETL dataops jobs for a data processing project governed by DataZone"
    )
    assert "EMR" not in analysis.aws_services, analysis.aws_services


def test_explicit_spark_still_maps_to_emr(analyzer):
    analysis = analyzer.analyze_requirements("run Spark jobs on a Hadoop cluster")
    assert "EMR" in analysis.aws_services, analysis.aws_services
