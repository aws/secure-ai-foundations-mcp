# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Calibration tests for real-kit starter-kit recommendation scoring.

These assert the end-to-end ``get_starter_kits`` behavior against the real Secure AI Foundations
starter kits: the canonical "S3 + Glue + Athena data lake" request MUST resolve
to Basic Datalake with ``use_starter_kit`` (the bug this scoring rewrite fixed —
it previously scored ~0.225 and fell to build_custom), domain requests surface
the right kit, and a nonsense request falls to build_custom.

Requires the registry cache (built at server startup). The real repo path is
read from the cached module index metadata; the test skips if it is unavailable.
The deterministic regex analyzer is forced for reproducibility.
"""

import json
from pathlib import Path

import pytest

from ingestion.capability_mapper import load_or_build_capability_mapper
from ingestion.module_index import load_or_build_module_index

REPO_ROOT = Path(__file__).resolve().parents[2]
REGISTRY_DIR = REPO_ROOT / ".cache" / "registry_data"


@pytest.fixture(scope="module")
def real_repo() -> str:
    """Load module index + capability mapper against the real Secure AI Foundations repo."""
    index_json = REGISTRY_DIR / "module_index.json"
    if not index_json.exists():
        pytest.skip("registry cache not present; run the server/ingestion once")

    meta = json.loads(index_json.read_text()).get("metadata", {})
    repo_location = meta.get("repo_location")
    if not repo_location or not (Path(repo_location) / "starter_kits").is_dir():
        pytest.skip(
            "real Secure AI Foundations repo (with starter_kits) not available at cached path"
        )

    module_index = load_or_build_module_index(
        repo_location=repo_location, registry_dir=str(REGISTRY_DIR)
    )
    load_or_build_capability_mapper(
        module_index, json_path=str(REGISTRY_DIR / "capability_mapping.json")
    )
    return repo_location


@pytest.fixture(autouse=True)
def _force_regex_analyzer(monkeypatch):
    """Force the deterministic regex analyzer so scoring is reproducible."""
    monkeypatch.setenv("MDAA_USE_LLM_ANALYZER", "false")
    from app.tools.requirements import _analyze_cached

    _analyze_cached.cache_clear()


async def _recommend(repo: str, requirements: str):
    from app.tools.starter_kits import get_starter_kits

    return await get_starter_kits(requirements=requirements, repo_location=repo)


@pytest.mark.asyncio
async def test_canonical_datalake_uses_starter_kit(real_repo):
    result = await _recommend(real_repo, "S3 + Glue + Athena data lake for analytics")
    top = result["recommendations"][0]
    assert top["name"] == "Basic Datalake"
    assert result["decision"]["action"] == "use_starter_kit"
    assert top["match_score"] >= 0.80


@pytest.mark.asyncio
async def test_sagemaker_selects_datascience_kit(real_repo):
    result = await _recommend(real_repo, "SageMaker platform for ML model development")
    top = result["recommendations"][0]
    assert top["name"] in {
        "Smus Research Environment",
        "Smus Data Mesh",
        "Basic Datascience Platform",
        "Mlops Platform",
    }
    assert result["decision"]["action"] in {"use_starter_kit", "offer_extension"}


@pytest.mark.asyncio
async def test_bedrock_rag_selects_genai_kit(real_repo):
    result = await _recommend(real_repo, "Bedrock knowledge base RAG chatbot")
    top = result["recommendations"][0]
    assert "Genai" in top["name"]
    assert result["decision"]["action"] in {"use_starter_kit", "offer_extension"}


@pytest.mark.asyncio
async def test_hipaa_selects_health_kit(real_repo):
    result = await _recommend(real_repo, "HIPAA-compliant medical records platform")
    top = result["recommendations"][0]
    assert top["name"] == "Health Data Accelerator"
    assert result["decision"]["action"] in {"use_starter_kit", "offer_extension"}


@pytest.mark.asyncio
async def test_nonsense_request_builds_custom(real_repo):
    result = await _recommend(
        real_repo, "a carrier pigeon message routing system with brass telegraph relays"
    )
    assert result["decision"]["action"] == "build_custom"
    assert result["decision"]["tool"] == "generate_custom_config_tool"
