# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Unit tests for the real-kit starter-kit scoring metric.

Scoring reads each kit's actual module set (from ``mdaa.yaml``) plus a focused
keyword profile, and scores a requirement by service coverage (primary, when the
analyzer identified services) with an IDF-weighted keyword signal that also
carries pure-domain requests where no services were extracted.
"""

import math

from app.tools.starter_kits import (
    _expand_requirement_text,
    _focused_readme_text,
    _parse_kit_module_paths,
    _requirement_tokens,
    _score_kit,
)

# A small IDF table: distinctive tokens weigh more than boilerplate ones.
IDF = {
    "athena": math.log(6) + 1,
    "glue": math.log(6) + 1,
    "healthcare": math.log(6) + 1,
    "bedrock": math.log(6) + 1,
    "platform": 1.0,  # common -> low weight
}


def test_expand_requirement_text_adds_domain_synonyms():
    expanded = _expand_requirement_text("deploy a SMUS project").lower()
    assert "sagemaker unified studio" in expanded

    health = _expand_requirement_text("HIPAA-compliant medical records").lower()
    assert "healthcare" in health


def test_requirement_tokens_strip_generic():
    tokens = _requirement_tokens("S3 + Glue data lake")
    assert "glue" in tokens
    # "data" is a generic token and is dropped.
    assert "data" not in tokens


def test_score_kit_full_coverage_scores_high():
    """All requested services provided -> strong, use_starter_kit-worthy score."""
    scored = _score_kit(
        req_services={"S3", "GLUE", "ATHENA"},
        req_tokens={"glue", "athena"},
        kit_services={"S3", "GLUE", "ATHENA", "IAM"},
        kit_tokens={"glue", "athena", "datalake"},
        idf=IDF,
    )
    assert scored["coverage"] == 1.0
    assert scored["score"] >= 0.8


def test_score_kit_precision_prefers_tight_kit():
    """At equal coverage, a kit with fewer extra services scores higher."""
    req = {"S3", "GLUE", "ATHENA"}
    tokens: set[str] = set()
    tight = _score_kit(req, tokens, {"S3", "GLUE", "ATHENA"}, set(), IDF)
    broad = _score_kit(
        req, tokens, {"S3", "GLUE", "ATHENA", "REDSHIFT", "QUICKSIGHT", "EC2"}, set(), IDF
    )
    assert tight["score"] > broad["score"]


def test_score_kit_no_services_uses_keyword():
    """No services identified -> distinctive keyword overlap drives the score."""
    scored = _score_kit(
        req_services=set(),
        req_tokens={"healthcare", "platform"},
        kit_services=set(),
        kit_tokens={"healthcare", "clinical"},
        idf=IDF,
    )
    # Matching the distinctive "healthcare" token dominates the low-weight
    # "platform" token, so the signal is high.
    assert scored["score"] > 0.5


def test_score_kit_no_overlap_is_zero():
    scored = _score_kit(
        req_services=set(),
        req_tokens={"pigeon", "telegraph"},
        kit_services=set(),
        kit_tokens={"healthcare", "bedrock"},
        idf=IDF,
    )
    assert scored["score"] == 0.0


def test_parse_kit_module_paths_traverses_domains():
    config = {
        "domains": {
            "shared": {
                "environments": {
                    "dev": {
                        "modules": {
                            "datalake": {"module_path": "@aws-mdaa/datalake"},
                            "glue-catalog": {"module_path": "@aws-mdaa/glue-catalog"},
                        }
                    }
                }
            },
            "dataops": {
                "environments": {
                    "dev": {
                        "modules": {
                            "proj": {"module_path": "@aws-mdaa/dataops-project"},
                        }
                    }
                }
            },
        }
    }
    paths = _parse_kit_module_paths(config)
    assert paths == [
        "@aws-mdaa/datalake",
        "@aws-mdaa/glue-catalog",
        "@aws-mdaa/dataops-project",
    ]


def test_focused_readme_text_excludes_boilerplate():
    readme = (
        "# Health Data Accelerator\n\n"
        "## Use Cases\n- Healthcare data lake\n\n"
        "## Deployment\n- Bootstrap CDK in your account\n"
    )
    focused = _focused_readme_text(readme).lower()
    assert "healthcare" in focused
    # Deployment boilerplate is excluded.
    assert "bootstrap" not in focused
