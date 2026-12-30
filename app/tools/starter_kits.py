# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Starter kits tool for Secure AI Foundations MCP.

This module recommends Secure AI Foundations starter kits for a natural-language requirement and
returns an explicit path decision (use_starter_kit / offer_extension /
build_custom) that downstream tooling follows.

Scoring reads the REAL starter kits from the repository — it does NOT parse the
human-facing ``list_starter_kits.md`` prompt. For each kit we parse its
``mdaa.yaml`` (via the shared repo locator) to get its module set, then derive:

  * a **service profile** — the AWS services those modules implement, obtained by
    inverting the CapabilityMapper's service->module map; and
  * a **keyword profile** — distinctive identity tokens from the kit's directory
    name, module short-names, and the README's title / Use Cases / Capabilities
    sections (deliberately NOT the whole README, to avoid boilerplate noise).

A requirement (already analyzed into ``aws_services`` + free text) is scored
against every kit. See ``_score_kit`` for the exact, documented metric.
"""

import math
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from loguru import logger

from app.tools.module_discovery import _GENERIC_TOKENS, _tokenize, recommend_module
from app.utils.repo_utils import get_starter_kits_root, list_starter_kit_dirs
from ingestion.capability_mapper import get_capability_mapper
from ingestion.module_index import get_module_index

# ---------------------------------------------------------------------------
# Decision thresholds (tuned to the metric below; see module docstring).
#
# The metric tops out at 1.0 for a full, tight service match. Calibrated so the
# canonical "S3 + Glue + Athena data lake" request (Basic Datalake covers all
# three requested services) lands well above USE_STARTER_KIT_THRESHOLD, while a
# request with no meaningful kit overlap (score 0) falls to build_custom.
#   score >= 0.80  -> use_starter_kit  (strong match, use the kit directly)
#   score >= 0.40  -> offer_extension  (kit covers the core; user may want more)
#   otherwise      -> build_custom     (no kit meaningfully covers the request)
# ---------------------------------------------------------------------------
USE_STARTER_KIT_THRESHOLD = 0.80
OFFER_EXTENSION_THRESHOLD = 0.40

# Service-score shaping: a kit that covers all requested services scores between
# SERVICE_COVERAGE_BASE and 1.0, scaled by how *precise* the kit is (what
# fraction of the kit's own services the request actually asked for). This
# rewards a tight match (Basic Datalake) over an over-provisioned one
# (Lakehouse Analytics) at equal coverage. Keyword overlap adds a small,
# capped bonus that also breaks ties between service-equivalent kits.
SERVICE_COVERAGE_BASE = 0.6
SERVICE_PRECISION_WEIGHT = 0.4
KEYWORD_BONUS = 0.15

# README sections that carry a kit's distinctive identity (lowercased headers).
_PROFILE_README_SECTIONS = {
    "use cases",
    "capabilities",
    "overview",
    "description",
    "what's included",
}

# Generic domain-synonym expansions applied to the raw requirement text before
# keyword scoring, so requirement vocabulary matches kit vocabulary even when the
# exact words differ (e.g. a user's "medical/HIPAA" vs a kit's "healthcare /
# compliance", or "RAG chatbot" vs "Bedrock knowledge base"). This is generic
# normalization, not per-kit scoring logic.
_REQUIREMENT_SYNONYMS = {
    "smus": "sagemaker unified studio",
    "genai": "generative ai bedrock",
    "gen ai": "generative ai bedrock",
    "generative ai": "bedrock genai",
    "rag": "bedrock knowledge generative retrieval",
    "chatbot": "genai bedrock generative chat",
    "llm": "bedrock generative",
    "machine learning": "sagemaker",
    "hipaa": "healthcare compliance governance",
    "medical": "healthcare clinical",
    "clinical": "healthcare",
    "patient": "healthcare clinical",
    "phi": "healthcare compliance",
}

# Module resolution tuning for the build_custom path. Capability-driven matches
# from recommend_module are keyed on the full requirement text and complement the
# narrow service->primary-module map, which alone misses requirement-specific
# modules (e.g. dataops-project / dataops-job / datazone for a SMUS requirement).
CAPABILITY_TOP_K = 10
# Confidence is relative to the top match in a given recommend_module call.
# 0.5 keeps genuinely relevant modules (e.g. dataops-job ~0.58 for a SMUS/dataops
# requirement) while excluding the loosely-related tail (unrelated dataops-* at
# ~0.37), which sit below a clear natural gap.
CAPABILITY_MIN_CONFIDENCE = 0.5


@dataclass
class KitProfile:
    """Repo-derived profile of a single starter kit.

    Everything here comes from the kit's own files (``mdaa.yaml`` + README), so
    it is stable for a given repository checkout and is memoized. AWS service
    resolution is applied separately at score time using the *current*
    CapabilityMapper, so a rebuilt module/service map is always reflected.
    """

    name: str  # friendly display name (resolves via repo_utils)
    kit_id: str  # snake_case directory name
    path: str
    description: str = ""
    module_paths: list[str] = field(default_factory=list)
    tokens: set[str] = field(default_factory=set)


# ---------------------------------------------------------------------------
# Requirement text helpers
# ---------------------------------------------------------------------------
def _expand_requirement_text(requirements: str) -> str:
    """Append generic domain-synonym expansions found in the requirement text."""
    lowered = requirements.lower()
    extra = [exp for key, exp in _REQUIREMENT_SYNONYMS.items() if key in lowered]
    return f"{requirements} {' '.join(extra)}" if extra else requirements


def _requirement_tokens(requirements: str) -> set[str]:
    """Distinctive requirement tokens for keyword scoring (synonym-expanded)."""
    return _tokenize(_expand_requirement_text(requirements)) - _GENERIC_TOKENS


# ---------------------------------------------------------------------------
# Kit profile construction (repo-derived, memoized)
# ---------------------------------------------------------------------------
def _extract_description(readme_content: str) -> str:
    """Extract the first descriptive paragraph after the README title."""
    lines = readme_content.split("\n")
    found_title = False
    parts: list[str] = []
    for raw in lines:
        line = raw.strip()
        if not found_title:
            if line.startswith("# "):
                found_title = True
            continue
        if not line:
            if parts:
                break
            continue
        if line.startswith("#") or line.startswith(">"):
            if parts:
                break
            continue
        parts.append(line)
        if len(" ".join(parts)) > 300:
            break
    return " ".join(parts)


def _focused_readme_text(readme_content: str) -> str:
    """Return only the README's title + identity sections (Use Cases, etc.).

    Avoids indexing the whole README (deployment steps, prerequisites, ...) which
    would flood the keyword profile with boilerplate shared across every kit.
    """
    kept: list[str] = []
    capturing = False
    for raw in readme_content.split("\n"):
        line = raw.strip()
        if line.startswith("# ") and not line.startswith("##"):
            kept.append(line[2:])
            continue
        if line.startswith("## "):
            capturing = line[3:].strip().lower() in _PROFILE_README_SECTIONS
            continue
        if capturing:
            kept.append(line)
    return " ".join(kept)


def _parse_kit_module_paths(config_data: dict[str, Any]) -> list[str]:
    """Collect every ``module_path`` declared across all domains/environments."""
    module_paths: list[str] = []
    seen: set[str] = set()
    for domain in (config_data.get("domains") or {}).values():
        if not isinstance(domain, dict):
            continue
        for environment in (domain.get("environments") or {}).values():
            if not isinstance(environment, dict):
                continue
            for module in (environment.get("modules") or {}).values():
                if isinstance(module, dict):
                    path = module.get("module_path")
                    if isinstance(path, str) and path and path not in seen:
                        seen.add(path)
                        module_paths.append(path)
    return module_paths


def _build_kit_profile(kit_dir: Path) -> KitProfile | None:
    """Build a repo-derived profile for a single starter-kit directory."""
    config_path = kit_dir / "mdaa.yaml"
    if not config_path.exists():
        return None
    try:
        config_data = yaml.safe_load(config_path.read_text()) or {}
    except Exception as e:  # noqa: BLE001 - malformed kit should not crash scoring
        logger.warning(f"Could not parse {config_path}: {e}")
        return None

    module_paths = _parse_kit_module_paths(config_data)

    readme_content = ""
    readme_path = kit_dir / "README.md"
    if readme_path.exists():
        readme_content = readme_path.read_text()

    short_names = " ".join(m.replace("@aws-mdaa/", "").replace("-", " ") for m in module_paths)
    token_text = " ".join(
        [
            kit_dir.name.replace("_", " "),
            short_names,
            _focused_readme_text(readme_content),
        ]
    )
    tokens = _tokenize(token_text) - _GENERIC_TOKENS

    return KitProfile(
        name=kit_dir.name.replace("_", " ").title(),
        kit_id=kit_dir.name,
        path=str(kit_dir),
        description=_extract_description(readme_content),
        module_paths=module_paths,
        tokens=tokens,
    )


@lru_cache(maxsize=8)
def _kit_profiles_and_idf(
    repo_location: str,
) -> tuple[dict[str, KitProfile], dict[str, float]]:
    """Memoized: build all kit profiles and the corpus IDF table.

    IDF is computed over the kit corpus so distinctive tokens (e.g. "healthcare",
    "bedrock") outweigh boilerplate ones (e.g. "platform", "encrypted") shared
    across many kits. Keyed on ``repo_location`` — profiles are repo-derived.
    """
    root = get_starter_kits_root(repo_location)
    if root is None:
        logger.warning(f"No starter kits root found under {repo_location}")
        return {}, {}

    profiles: dict[str, KitProfile] = {}
    for kit_id in list_starter_kit_dirs(root):
        profile = _build_kit_profile(root / kit_id)
        if profile is not None:
            profiles[kit_id] = profile

    n = len(profiles)
    doc_freq: dict[str, int] = {}
    for profile in profiles.values():
        for token in profile.tokens:
            doc_freq[token] = doc_freq.get(token, 0) + 1
    idf = {t: math.log((n + 1) / (df + 1)) + 1.0 for t, df in doc_freq.items()}

    logger.info(f"Built {n} starter-kit profiles for scoring from {root}")
    return profiles, idf


def _module_to_services() -> dict[str, set[str]]:
    """Invert the CapabilityMapper service->module map into module->services."""
    mapper = get_capability_mapper()
    if not mapper or not mapper.is_initialized():
        logger.warning("CapabilityMapper not initialized — kit service profiles empty")
        return {}
    mod2svc: dict[str, set[str]] = {}
    for service, modules in mapper.get_service_mapping().items():
        for module in modules:
            mod2svc.setdefault(module, set()).add(service)
    return mod2svc


def _kit_services(module_paths: list[str], mod2svc: dict[str, set[str]]) -> set[str]:
    services: set[str] = set()
    for module in module_paths:
        services |= mod2svc.get(module, set())
    return services


def _score_kit(
    req_services: set[str],
    req_tokens: set[str],
    kit_services: set[str],
    kit_tokens: set[str],
    idf: dict[str, float],
) -> dict[str, Any]:
    """Score one kit against a requirement. Returns score + component breakdown.

    Two signals, combined in [0, 1]:

    * **service coverage** — fraction of the requested AWS services the kit
      provides. When services were identified, this is the primary signal:
        service_score = coverage * (BASE + PRECISION_WEIGHT * precision)
      where precision = |requested ∩ kit| / |kit services| rewards a kit that is
      not over-provisioned relative to the request.
    * **keyword overlap** — IDF-weighted fraction of the requirement's
      corpus-known tokens that appear in the kit's keyword profile. Distinctive
      terms dominate; tokens no kit uses are ignored (they are not discriminative).

    If the analysis identified services, the score is service-driven with keyword
    overlap as a small capped bonus/tiebreaker. If NO services were identified
    (the analyzer's weak spot on pure-domain requests), the score is the keyword
    overlap alone — this is what lets a "Bedrock RAG chatbot" or
    "HIPAA medical records" request still surface the right genai / health kit.
    """
    matched_services = req_services & kit_services
    coverage = len(matched_services) / len(req_services) if req_services else 0.0
    precision = (
        len(matched_services) / len(kit_services) if (req_services and kit_services) else 0.0
    )
    service_score = coverage * (SERVICE_COVERAGE_BASE + SERVICE_PRECISION_WEIGHT * precision)

    known = [t for t in req_tokens if t in idf]
    denom = sum(idf[t] for t in known)
    matched_tokens = set(known) & kit_tokens
    keyword = (sum(idf[t] for t in matched_tokens) / denom) if denom else 0.0

    if req_services:
        score = min(1.0, service_score + KEYWORD_BONUS * keyword)
    else:
        score = keyword

    return {
        "score": round(score, 3),
        "coverage": round(coverage, 3),
        "precision": round(precision, 3),
        "keyword": round(keyword, 3),
        "matched_services": sorted(matched_services),
    }


# ---------------------------------------------------------------------------
# build_custom module resolution (unchanged behavior)
# ---------------------------------------------------------------------------
def _resolve_modules_for_services(aws_services: list[str]) -> dict[str, Any]:
    """
    Resolve AWS service names to actual Secure AI Foundations module names using the
    service_mapping from the CapabilityMapper (stored in capability_mapping.json).

    This uses the primary/focused mapping (service -> implementing module),
    not the broad capability map (which includes every module that mentions a service).

    Returns a dict with:
      - resolved_modules: list of valid module names from the registry
      - unmapped_services: services with no Secure AI Foundations module equivalent
      - service_to_module_map: mapping showing which service maps to which modules
      - module_descriptions: mapping of module name to its description
    """
    mapper = get_capability_mapper()

    if not mapper or not mapper.is_initialized():
        logger.warning("CapabilityMapper not initialized — cannot resolve services to modules")
        return {
            "resolved_modules": [],
            "unmapped_services": aws_services,
            "service_to_module_map": {},
            "module_descriptions": {},
        }

    service_mapping = mapper.get_service_mapping()
    if not service_mapping:
        logger.warning("Service mapping empty in CapabilityMapper")
        return {
            "resolved_modules": [],
            "unmapped_services": aws_services,
            "service_to_module_map": {},
            "module_descriptions": {},
        }

    resolved = []
    unmapped = []
    mapping = {}

    for service in aws_services:
        modules = service_mapping.get(service, [])
        if modules:
            mapping[service] = modules
            resolved.extend(modules)
        else:
            unmapped.append(service)

    # Deduplicate while preserving order
    seen = set()
    unique_resolved = []
    for mod in resolved:
        if mod not in seen:
            seen.add(mod)
            unique_resolved.append(mod)

    # Fetch module descriptions from the module index so the LLM can
    # accurately describe what each module deploys
    module_descriptions = {}
    module_index = mapper.module_index
    for mod_name in unique_resolved:
        mod = module_index.get_module(mod_name)
        if mod and mod.description:
            module_descriptions[mod_name] = mod.description

    return {
        "resolved_modules": unique_resolved,
        "unmapped_services": unmapped,
        "service_to_module_map": mapping,
        "module_descriptions": module_descriptions,
    }


def _resolve_modules_for_requirement(requirements: str, aws_services: list[str]) -> dict[str, Any]:
    """
    Resolve modules for the build_custom path using BOTH the requirement text and
    the identified AWS services.

    The narrow service->primary-module map (``_resolve_modules_for_services``) is
    precise but misses requirement-specific modules that don't surface as a top
    AWS service (e.g. a "dataops jobs in a DataZone/SMUS project" requirement needs
    dataops-project / dataops-job / datazone, none of which the service map returns
    for GLUE/S3/SAGEMAKER). ``recommend_module`` scores every module against the
    full requirement text via the capability map, so we union its high-confidence
    matches with the service-map result.

    Returns the same shape as ``_resolve_modules_for_services`` plus a
    ``capability_matches`` list for transparency. Capability matches lead the
    ``resolved_modules`` order (they reflect requirement intent); precise
    service-map modules not already present are appended.
    """
    svc = _resolve_modules_for_services(aws_services)

    capability_matches: list[dict[str, Any]] = []
    capability_modules: list[str] = []
    if requirements:
        rec = recommend_module(requirements, top_k=CAPABILITY_TOP_K)
        if rec.get("status") == "success":
            for candidate in rec.get("recommendations", []):
                if candidate.get("confidence", 0) < CAPABILITY_MIN_CONFIDENCE:
                    continue
                name = candidate["module_name"]
                capability_modules.append(name)
                capability_matches.append(
                    {
                        "module_name": name,
                        "confidence": candidate.get("confidence"),
                        "rationale": candidate.get("rationale", []),
                    }
                )

    # Merge: capability matches first (requirement-driven), then service-map
    # modules not already present. Dedup while preserving order.
    seen: set[str] = set()
    merged: list[str] = []
    for name in capability_modules + svc["resolved_modules"]:
        if name not in seen:
            seen.add(name)
            merged.append(name)

    # Merge descriptions from both sources (pull any missing from the index).
    module_descriptions = dict(svc["module_descriptions"])
    if merged:
        module_index = get_module_index()
        for name in merged:
            if name in module_descriptions:
                continue
            mod = module_index.get_module(name) if module_index else None
            if mod and mod.description:
                module_descriptions[name] = mod.description

    return {
        "resolved_modules": merged,
        "unmapped_services": svc["unmapped_services"],
        "service_to_module_map": svc["service_to_module_map"],
        "module_descriptions": module_descriptions,
        "capability_matches": capability_matches,
    }


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------
def _resolve_repo_location(repo_location: str | None) -> str | None:
    """Prefer an explicit repo path; otherwise use the initialized module index."""
    if repo_location:
        return repo_location
    module_index = get_module_index()
    return module_index.repo_location if module_index else None


def _recommendation_entry(profile: KitProfile, scored: dict[str, Any] | None) -> dict[str, Any]:
    """Build a single recommendation dict (with or without a match score)."""
    entry: dict[str, Any] = {
        "name": profile.name,
        "kit_id": profile.kit_id,
        "description": profile.description,
        "modules": profile.module_paths,
        "module_count": len(profile.module_paths),
    }
    if scored is not None:
        entry["match_score"] = scored["score"]
        entry["matched_services"] = scored["matched_services"]
        entry["service_coverage"] = scored["coverage"]
        entry["keyword_score"] = scored["keyword"]
    return entry


async def get_starter_kits(
    requirements: str = "", repo_location: str | None = None
) -> dict[str, Any]:
    """
    Recommend Secure AI Foundations starter kits for a requirement, with an explicit path decision.

    Scores each real starter kit (parsed from its ``mdaa.yaml`` + README) against
    the analyzed requirement and returns a ``decision`` telling downstream tooling
    exactly which tool to call (generate_config_tool vs generate_custom_config_tool).

    Args:
        requirements: Optional natural-language description of infrastructure needs.
            When empty, all available kits are returned without scoring.
        repo_location: Optional path to the Secure AI Foundations repo. Defaults to the location of
            the initialized module index (as configured at server startup).

    Returns:
        Dictionary containing ``requirements_summary``, ``recommendations`` (top 5,
        with ``match_score``), ``decision`` (action/tool/next steps) and
        ``top_match_score``. When called with no requirements, returns all kits and
        ``next_steps`` instead of a decision.
    """
    try:
        effective_repo = _resolve_repo_location(repo_location)
        profiles, idf = _kit_profiles_and_idf(effective_repo) if effective_repo else ({}, {})

        # No requirements: return the full catalog without scoring.
        if not requirements:
            return {
                "requirements_summary": {
                    "use_cases": [],
                    "aws_services": [],
                    "complexity_level": "unknown",
                },
                "recommendations": [_recommendation_entry(p, None) for p in profiles.values()],
                "next_steps": [
                    "Review available starter kits and select one that matches your needs"
                ],
            }

        # Analyze requirements. Reuse the shared, memoized entry point so an earlier
        # analyze_requirements call for the same text is not re-run here.
        from app.tools.requirements import get_or_create_analysis

        _analyzer, analysis = get_or_create_analysis(requirements)
        logger.info(
            f"Requirements analysis: confidence={analysis.confidence_score:.2f}, "
            f"use_cases={analysis.use_cases}, complexity={analysis.complexity_level.value}"
        )

        req_services = set(analysis.aws_services)
        req_tokens = _requirement_tokens(requirements)
        mod2svc = _module_to_services()

        scored_kits: list[tuple[dict[str, Any], KitProfile, dict[str, Any]]] = []
        for profile in profiles.values():
            kit_services = _kit_services(profile.module_paths, mod2svc)
            scored = _score_kit(req_services, req_tokens, kit_services, profile.tokens, idf)
            entry = _recommendation_entry(profile, scored)
            scored_kits.append((entry, profile, scored))
            logger.debug(
                f"Kit '{profile.kit_id}': score={scored['score']:.3f} "
                f"(coverage={scored['coverage']:.2f}, precision={scored['precision']:.2f}, "
                f"keyword={scored['keyword']:.2f})"
            )

        scored_kits.sort(key=lambda x: x[0]["match_score"], reverse=True)

        recommendations = [entry for entry, _profile, _scored in scored_kits]

        if scored_kits:
            top_entry, top_profile, _top_scored = scored_kits[0]
            top_score = top_entry["match_score"]
        else:
            top_entry, top_profile, top_score = None, None, 0.0

        decision = _build_decision(top_profile, top_score, requirements, analysis)

        return {
            "requirements_summary": {
                "use_cases": analysis.use_cases,
                "aws_services": analysis.aws_services,
                "complexity_level": analysis.complexity_level.value,
            },
            "recommendations": recommendations[:5],
            "decision": decision,
            "top_match_score": round(top_score, 2),
        }

    except Exception as e:
        logger.error(f"Error getting starter kits: {e}")
        raise ValueError(f"Failed to retrieve starter kits: {str(e)}") from e


def _build_decision(
    top_profile: KitProfile | None,
    top_score: float,
    requirements: str,
    analysis: Any,
) -> dict[str, Any]:
    """Map the top match score to the path decision contract downstream relies on."""
    if top_profile is not None and top_score >= USE_STARTER_KIT_THRESHOLD:
        return {
            "action": "use_starter_kit",
            "tool": "generate_config_tool",
            "starter_kit_name": top_profile.name,
            "reason": (
                f"Excellent match (score: {top_score:.2f}). This starter kit "
                "covers the required capabilities."
            ),
            "next_step": (
                "Ask user for parameters (organization, vpc_id, subnet_id, environment), "
                "then call generate_config_tool with starter_kit_name"
            ),
            "do_not": "Do NOT search for schemas or use generate_custom_config_tool",
        }

    if top_profile is not None and top_score >= OFFER_EXTENSION_THRESHOLD:
        return {
            "action": "offer_extension",
            "starter_kit_name": top_profile.name,
            "reason": (
                f"Partial match (score: {top_score:.2f}). Starter kit covers most "
                "requirements but may need additional modules."
            ),
            "next_step": (
                "Present starter kit to user and ask: 'Use this starter kit as-is OR "
                "extend with additional modules?'"
            ),
            "if_as_is": {
                "tool": "generate_config_tool",
                "action": "Use generate_config_tool with this starter kit",
            },
            "if_extend": {
                "tool": "generate_custom_config_tool",
                "action": (
                    "Use search_schemas_tool to find additional modules, then "
                    "generate_custom_config_tool with combined module list"
                ),
            },
        }

    # build_custom: resolve modules from BOTH the requirement text (capability-aware
    # matcher) and the identified AWS services (precise service map).
    module_resolution = _resolve_modules_for_requirement(requirements, analysis.aws_services)
    return {
        "action": "build_custom",
        "tool": "generate_custom_config_tool",
        "reason": (
            f"No good starter kit match (best score: {top_score:.2f}). Build custom "
            "configuration from the requirement and identified services."
        ),
        "identified_services": analysis.aws_services,
        "resolved_modules": module_resolution["resolved_modules"],
        "unmapped_services": module_resolution["unmapped_services"],
        "service_to_module_map": module_resolution["service_to_module_map"],
        "capability_matches": module_resolution["capability_matches"],
        "module_descriptions": module_resolution["module_descriptions"],
        "next_step": (
            "1. Tell the user no starter kit matched well and you will build a custom config. "
            "2. Show the user the resolved_modules list — these are the EXACT module names to use. "
            "3. Use module_descriptions to accurately describe what each module deploys — do NOT guess or speculate about module capabilities. "
            "4. If unmapped_services is non-empty, tell the user those AWS services don't have Secure AI Foundations modules. "
            "5. BEFORE generating, ASK the user for: organization name (globally unique, lowercase, max 20 chars), "
            "vpc_id, subnet_id, and environment. "
            "6. Call generate_custom_config_tool with the EXACT module names from resolved_modules. "
            "Do NOT invent or guess module names — use ONLY the names in resolved_modules."
        ),
        "do_not": (
            "Do NOT guess module names, do NOT use generate_config_tool, do NOT search "
            "schemas individually, do NOT use placeholder values like 'your-org-name'"
        ),
    }
