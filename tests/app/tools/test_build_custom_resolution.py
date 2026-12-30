# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Tests for the build_custom module-resolution path in starter_kits.

Regression coverage for the SMUS/dataops gap: the requirement text must drive
module resolution (via the capability-aware recommender), not just the narrow
AWS-service->primary-module map. Previously a "dataops jobs governed by DataZone
in SMUS" requirement resolved to glue-catalog/dataops-lambda and missed
dataops-project, dataops-job, and datazone entirely.
"""

import json
from pathlib import Path

import pytest

import ingestion.module_index as module_index_module
from ingestion.capability_mapper import load_or_build_capability_mapper
from ingestion.module_index import ModuleIndex

REPO_ROOT = Path(__file__).resolve().parents[3]
REGISTRY_DIR = REPO_ROOT / ".cache" / "registry_data"


@pytest.fixture(scope="module", autouse=True)
def _init_registry():
    """Load the module index + capability mapper singletons from the cache.

    This repo doesn't ship the real upstream Secure AI Foundations source tree (``packages/apps``),
    so there's no ``repo_location`` this test can point at to legitimately
    recompute a source signature (the index loader rejects a cache when the source is
    unavailable, by design). This fixture instead loads the local, gitignored
    ``.cache/registry_data/module_index.json`` (populated by running the real
    ingestion against an actual Secure AI Foundations checkout at least once) directly, trusting
    its own recorded signature rather than pretending a real source tree is
    available here. If that local cache is absent or empty, skip -- there is
    no way to run this test meaningfully in an environment that never built it.
    """
    json_path = REGISTRY_DIR / "module_index.json"
    if not json_path.exists():
        pytest.skip("registry cache not present; run the ingestion/startup once")
    with open(json_path, encoding="utf-8") as f:
        cached_data = json.load(f)
    if not cached_data.get("modules"):
        pytest.skip(
            "registry cache is empty (module_count=0); run the ingestion/startup "
            "against a real Secure AI Foundations checkout once to populate .cache/registry_data"
        )
    cached_signature = cached_data.get("metadata", {}).get("source_signature")
    module_index = ModuleIndex(str(REPO_ROOT))
    assert module_index._load_from_json(str(REGISTRY_DIR), current_signature=cached_signature), (
        "fixture module_index.json could not be loaded against its own recorded signature"
    )
    module_index_module._module_index = module_index
    load_or_build_capability_mapper(
        module_index, json_path=str(REGISTRY_DIR / "capability_mapping.json")
    )
    yield


SMUS_REQUIREMENT = (
    "I need AWS Glue ETL dataops jobs for a data processing project that must be "
    "visible in a SageMaker Unified Studio (SMUS) project, governed by Amazon DataZone."
)


def test_requirement_resolution_includes_dataops_and_datazone():
    from app.tools.starter_kits import _resolve_modules_for_requirement

    # aws_services mirrors what the analyzer emits for this requirement.
    result = _resolve_modules_for_requirement(
        SMUS_REQUIREMENT, aws_services=["GLUE", "S3", "SAGEMAKER", "LAMBDA"]
    )

    resolved = result["resolved_modules"]
    assert "@aws-mdaa/dataops-project" in resolved
    assert "@aws-mdaa/dataops-job" in resolved
    assert "@aws-mdaa/datazone" in resolved
    # capability_matches carries the rationale for the requirement-driven picks
    matched_names = {m["module_name"] for m in result["capability_matches"]}
    assert "@aws-mdaa/dataops-project" in matched_names


def test_service_map_modules_are_preserved():
    """Union must not drop precise service->module mappings."""
    from app.tools.starter_kits import (
        _resolve_modules_for_requirement,
        _resolve_modules_for_services,
    )

    svc_only = _resolve_modules_for_services(["GLUE", "S3", "SAGEMAKER", "LAMBDA"])
    merged = _resolve_modules_for_requirement(
        SMUS_REQUIREMENT, aws_services=["GLUE", "S3", "SAGEMAKER", "LAMBDA"]
    )
    for mod in svc_only["resolved_modules"]:
        assert mod in merged["resolved_modules"]


def test_empty_requirement_falls_back_to_service_map():
    from app.tools.starter_kits import (
        _resolve_modules_for_requirement,
        _resolve_modules_for_services,
    )

    svc_only = _resolve_modules_for_services(["S3"])
    merged = _resolve_modules_for_requirement("", aws_services=["S3"])
    assert merged["resolved_modules"] == svc_only["resolved_modules"]
    assert merged["capability_matches"] == []
