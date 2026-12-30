# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Module discovery tools for the Secure AI Foundations MCP.

Provides deterministic lookups over the pre-built ModuleIndex, SchemaManager,
and CapabilityMapper built at server startup. These tools are read-only and
run in-memory (no file I/O, no LLM calls).
"""

from typing import Any

from loguru import logger

from app.utils.module_constants import is_internal_module
from ingestion.capability_mapper import get_capability_mapper
from ingestion.module_index import get_module_index
from ingestion.schema_manager import get_schema_manager


def list_modules(capability: str = "") -> dict[str, Any]:
    """
    Enumerate deployable Secure AI Foundations modules, optionally filtered by capability keyword.

    Without a capability filter, returns every non-internal module from the index
    with a one-line description. With a capability filter, narrows to modules
    tagged for that capability by CapabilityMapper (e.g., 'athena', 'bedrock',
    'lakeformation', 'quicksight').
    """
    module_index = get_module_index()
    if not module_index or not module_index.is_initialized():
        return {
            "status": "error",
            "message": "Module index not initialized. Restart the MCP server with --repo-location.",
        }

    if capability:
        mapper = get_capability_mapper()
        if not mapper or not mapper.is_initialized():
            return {
                "status": "error",
                "message": "Capability mapper not initialized.",
            }

        module_names = mapper.resolve_capability(capability, semantic=True)
        modules = [m for name in module_names if (m := module_index.get_module(name)) is not None]
    else:
        modules = module_index.get_all_modules()

    deployable = [m for m in modules if not is_internal_module(m.package_name)]

    formatted = [
        {
            "name": m.package_name,
            "short_name": m.package_name.replace("@aws-mdaa/", ""),
            "description": m.description or "",
        }
        for m in sorted(deployable, key=lambda x: x.package_name)
    ]

    return {
        "status": "success",
        "count": len(formatted),
        "capability_filter": capability or None,
        "modules": formatted,
    }


def get_schema(module: str) -> dict[str, Any]:
    """
    Return the normalized schema for one module.

    Accepts either the full name ('@aws-mdaa/athena-workgroup') or the short
    name ('athena-workgroup'). Returns required/optional fields, field types,
    descriptions, defaults, and placeholder variables — all resolved in memory.
    """
    schema_manager = get_schema_manager()
    if not schema_manager or not schema_manager.is_initialized():
        return {
            "status": "error",
            "message": "Schema manager not initialized. Restart the MCP server with --repo-location.",
        }

    full_name = module if module.startswith("@aws-mdaa/") else f"@aws-mdaa/{module}"
    schema = schema_manager.get_schema(full_name)

    if schema is None:
        candidates = schema_manager.search_by_module_name(module, fuzzy=True)
        candidate_names = [s.module_name for s in candidates[:5]]
        return {
            "status": "error",
            "message": f"Schema not found for module '{module}'.",
            "candidates": candidate_names,
        }

    return {
        "status": "success",
        "module_name": schema.module_name,
        "required_fields": schema.required_fields,
        "optional_fields": schema.optional_fields,
        "field_types": schema.field_types,
        "field_descriptions": schema.field_descriptions,
        "defaults": schema.defaults,
        "placeholders": sorted(schema.placeholders),
        "schema_path": schema.schema_path,
    }


def recommend_module(requirement: str, top_k: int = 3) -> dict[str, Any]:
    """
    Pick the best-matching Secure AI Foundations module(s) for a freeform requirement.

    Scores modules by: CapabilityMapper service-mapping hits (highest weight),
    capability keyword overlap, and name/description token overlap. Returns the
    top_k modules with scores and a short rationale so the caller can decide
    whether to accept the top pick or review alternatives.
    """
    module_index = get_module_index()
    mapper = get_capability_mapper()

    if not module_index or not module_index.is_initialized():
        return {
            "status": "error",
            "message": "Module index not initialized. Restart the MCP server with --repo-location.",
        }
    if not mapper or not mapper.is_initialized():
        return {
            "status": "error",
            "message": "Capability mapper not initialized.",
        }

    tokens = _tokenize(requirement)
    if not tokens:
        return {
            "status": "error",
            "message": "Requirement text produced no searchable tokens.",
        }

    service_mapping = mapper.get_service_mapping()
    service_hits: dict[str, list[str]] = {}
    for service_name, module_names in service_mapping.items():
        service_tokens = _tokenize(service_name)
        matched = tokens & service_tokens
        if matched:
            for module_name in module_names:
                service_hits.setdefault(module_name, []).extend(sorted(matched))

    capability_hits: dict[str, list[str]] = {}
    for token in tokens:
        if token in _GENERIC_TOKENS:
            continue
        exact = mapper.resolve_capability(token, semantic=False)
        if exact:
            for module_name in exact:
                capability_hits.setdefault(module_name, []).append(token)
        else:
            for module_name in mapper.resolve_capability(token, semantic=True):
                capability_hits.setdefault(module_name, []).append(token)

    scores: dict[str, tuple[float, list[str]]] = {}
    for module in module_index.get_all_modules():
        if is_internal_module(module.package_name):
            continue

        rationale: list[str] = []
        score = 0.0

        if module.package_name in service_hits:
            hits = service_hits[module.package_name]
            score += 100 * len(hits)
            rationale.append(f"service map: {', '.join(sorted(set(hits)))}")

        if module.package_name in capability_hits:
            hits = capability_hits[module.package_name]
            score += 15 * len(set(hits))
            rationale.append(f"capability map: {', '.join(sorted(set(hits)))}")

        short = module.package_name.replace("@aws-mdaa/", "")
        name_tokens = _tokenize(short)
        name_overlap = (tokens & name_tokens) - _GENERIC_TOKENS
        if name_overlap:
            score += 20 * len(name_overlap)
            rationale.append(f"name match: {', '.join(sorted(name_overlap))}")

        desc_tokens = _tokenize(module.description or "")
        desc_overlap = (tokens & desc_tokens) - _GENERIC_TOKENS
        if desc_overlap:
            score += 2 * len(desc_overlap)
            rationale.append(f"description match: {len(desc_overlap)} term(s)")

        if score > 0:
            scores[module.package_name] = (score, rationale)

    if not scores:
        return {
            "status": "no_match",
            "message": f"No module matched the requirement: {requirement!r}",
            "recommendations": [],
        }

    ranked = sorted(scores.items(), key=lambda kv: kv[1][0], reverse=True)[:top_k]

    recommendations = []
    max_score = ranked[0][1][0]
    for name, (score, rationale) in ranked:
        module = module_index.get_module(name)
        confidence = round(score / max_score, 3) if max_score > 0 else 0.0
        recommendations.append(
            {
                "module_name": name,
                "score": round(score, 1),
                "confidence": confidence,
                "description": module.description if module else "",
                "rationale": rationale,
            }
        )

    top = recommendations[0]
    decision = "accept" if top["confidence"] >= 0.8 and top["score"] >= 100 else "review"

    return {
        "status": "success",
        "requirement": requirement,
        "decision": decision,
        "top_pick": top["module_name"],
        "recommendations": recommendations,
    }


_STOP_WORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "but",
    "by",
    "for",
    "from",
    "has",
    "have",
    "i",
    "in",
    "is",
    "it",
    "its",
    "my",
    "need",
    "needed",
    "needs",
    "of",
    "on",
    "or",
    "our",
    "should",
    "that",
    "the",
    "this",
    "to",
    "up",
    "want",
    "was",
    "we",
    "will",
    "with",
    "you",
    "your",
}

# Tokens that appear in almost every module description — too generic to
# contribute meaningful capability-map scoring. Still used for name/desc overlap.
_GENERIC_TOKENS = {
    "data",
    "application",
    "resources",
    "deploy",
    "configure",
    "used",
    "service",
    "services",
    "aws",
    "cdk",
    "app",
}


_SHORT_VALID_TOKENS = {"s3", "ai", "ml", "bi", "ec2", "rds", "sql", "kms", "vpc", "sns", "sqs"}


def _tokenize(text: str) -> set[str]:
    if not text:
        return set()
    lowered = text.lower()
    cleaned = "".join(c if c.isalnum() or c.isspace() else " " for c in lowered)
    tokens = {
        t
        for t in cleaned.split()
        if (len(t) > 2 or t in _SHORT_VALID_TOKENS) and t not in _STOP_WORDS
    }
    logger.debug(f"Tokenized {text!r} -> {tokens}")
    return tokens
