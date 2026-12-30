# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Requirements Analysis Tool for Secure AI Foundations Configuration Server

This module provides a simplified tool for analyzing natural language requirements
and extracting structured information for Secure AI Foundations configuration recommendations.

AI Disclosure: When GenAI analysis is enabled, user-provided requirements text
is sent to Amazon Bedrock for processing. No prompt data is stored for model
training. Set MDAA_AI_OPT_OUT=true to disable all AI data processing.
"""

import os
from functools import lru_cache
from typing import Any

from fastmcp.exceptions import ToolError
from loguru import logger

from app.utils.genai_config import GenAIFeature, genai_config
from app.utils.genai_security import MAX_REQUIREMENTS_TEXT_LENGTH, sanitize_prompt_input
from app.utils.requirements_analyzer import RequirementsAnalysis, RequirementsAnalyzer


def _create_analyzer():
    """Create the appropriate requirements analyzer based on configuration.

    Respects the GenAI kill switch (MDAA_GENAI_ENABLED) and per-feature toggle
    (MDAA_GENAI_REQUIREMENTS_ANALYSIS_ENABLED). Falls back to deterministic
    analyzer when GenAI is disabled or opt-out is active.

    Set MDAA_USE_LLM_ANALYZER=true to use the LLM-based analyzer (default).
    Set MDAA_USE_LLM_ANALYZER=false to use the deterministic regex analyzer.
    """
    # Check global GenAI kill switch and AI opt-out
    if not genai_config.is_feature_enabled(GenAIFeature.REQUIREMENTS_ANALYSIS):
        logger.info(
            "GenAI requirements analysis disabled by configuration, using deterministic analyzer"
        )
        return RequirementsAnalyzer()

    if genai_config.is_ai_opt_out():
        logger.info("AI opt-out enabled, using deterministic analyzer")
        return RequirementsAnalyzer()

    use_llm = os.environ.get("MDAA_USE_LLM_ANALYZER", "true").lower() == "true"
    if use_llm:
        try:
            from app.utils.llm_requirements_analyzer import LLMRequirementsAnalyzer

            logger.info("Using LLM-based requirements analyzer")
            return LLMRequirementsAnalyzer()
        except Exception as e:
            logger.warning(f"Failed to initialize LLM analyzer: {e}. Falling back to regex.")
            return RequirementsAnalyzer()
    else:
        logger.info("Using deterministic regex requirements analyzer")
        return RequirementsAnalyzer()


def _analysis_config_signature() -> tuple[Any, ...]:
    """Config inputs that affect analyzer selection/behavior.

    Included in the memoization key so a runtime config change (kill switch,
    opt-out, LLM toggle, model swap) invalidates cached results instead of
    returning a stale analysis produced under different settings.
    """
    return (
        genai_config.is_feature_enabled(GenAIFeature.REQUIREMENTS_ANALYSIS),
        genai_config.is_ai_opt_out(),
        os.environ.get("MDAA_USE_LLM_ANALYZER", "true").lower(),
        genai_config.get_active_model(),
    )


@lru_cache(maxsize=64)
def _analyze_cached(
    requirements: str, _config_signature: tuple[Any, ...]
) -> tuple[Any, RequirementsAnalysis]:
    """Bounded, in-process memoization of a single analysis pass.

    Returns the analyzer (which may hold LLM-generated clarification questions)
    alongside its analysis so callers stay consistent. Keyed on the requirements
    text plus the config signature; bounded via lru_cache to stay leak-safe.
    """
    analyzer = _create_analyzer()
    analysis = analyzer.analyze_requirements(requirements)
    return analyzer, analysis


def get_or_create_analysis(requirements: str) -> tuple[Any, RequirementsAnalysis]:
    """Analyze requirements once per (text, config) within the process.

    Used by both ``analyze_requirements`` and ``get_starter_kits`` so the same
    requirements text is not analyzed twice per logical flow.

    The input is capped to ``MAX_REQUIREMENTS_TEXT_LENGTH`` via
    ``sanitize_prompt_input`` before analysis so an arbitrarily large string
    cannot force the regex-heavy analyzer into unbounded CPU work (and cannot
    be memoized under an unbounded cache key). This matches the cap already
    applied by the sibling intake tools.
    """
    requirements = sanitize_prompt_input(
        requirements, max_length=MAX_REQUIREMENTS_TEXT_LENGTH
    ).sanitized_text
    return _analyze_cached(requirements, _analysis_config_signature())


async def analyze_requirements(requirements: str) -> dict[str, Any]:
    """
    Analyze natural language infrastructure requirements and extract structured information.

    This tool analyzes user requirements described in natural language and extracts:
    - Key AWS services and components mentioned or inferred
    - Identified use cases (e.g., data lake, analytics platform, ML pipeline)
    - Complexity level of the requirements (low, medium, high)

    Use this tool when a user describes what they need in conversational language,
    and you need to understand the technical components and use cases involved.

    Args:
        requirements: Natural language description of infrastructure needs

    Returns:
        Dictionary containing:
        - components: List of AWS services identified (e.g., ["S3", "Glue", "Athena"])
        - use_case: Primary use case identified (e.g., "data lake with governance")
        - complexity: Complexity level ("low", "medium", or "high")

    Example:
        Input: "I want a data lake with S3 buckets and Glue crawler"
        Output: {
            "components": ["S3", "GLUE"],
            "use_case": "data_lake",
            "complexity": "medium"
        }
    """
    # Log only non-sensitive metadata (length). The raw requirements text is
    # customer-provided natural language that may contain PII or secrets, so it
    # must not be written verbatim to logs. This mirrors the LLM analyzer path,
    # which deliberately logs metadata only.
    logger.info(f"Analyzing requirements ({len(requirements)} chars)")

    try:
        # Use existing RequirementsAnalyzer (or LLM-based analyzer). Memoized so
        # a subsequent get_starter_kits call for the same text reuses this result.
        analyzer, analysis = get_or_create_analysis(requirements)

        response = _build_analysis_response(analyzer, analysis)

        logger.info(f"Requirements analysis complete. Confidence: {analysis.confidence_score:.2f}")
        return response

    except Exception as e:
        logger.error(f"Error analyzing requirements: {e}", exc_info=True)
        raise ToolError(
            "Failed to analyze requirements. Please retry or rephrase your request."
        ) from e


def _build_analysis_response(analyzer: Any, analysis: RequirementsAnalysis) -> dict[str, Any]:
    """Build the standard analysis response dict from an analyzer + analysis.

    Shared by the text (``analyze_requirements``) and diagram
    (``analyze_diagram_requirements``) paths so both return the identical shape
    that downstream recommend/generate tools expect. The provenance fields
    (``genai_used``, ``degraded``, ``analysis_method``) are derived from what the
    analyzer actually produced, so a diagram result tagged
    ``diagram_unavailable`` honestly reports ``genai_used=false``.
    """
    # Validate requirements
    validation_result = analyzer.validate_requirements(analysis)

    # Get confidence breakdown
    confidence_breakdown = analyzer.get_confidence_breakdown(analysis)

    # Generate clarification questions
    clarification_questions = analyzer.generate_clarification_questions(analysis)

    # Determine if clarification is needed
    needs_clarification = (
        analysis.confidence_score < 0.7
        or validation_result.confidence_level in ["low", "very_low"]
        or not validation_result.is_valid
    )

    # Determine analysis mode for disclosure from what ACTUALLY produced this
    # result (set by the analyzer), not merely whether a Bedrock client exists.
    analysis_method = getattr(analysis, "analysis_method", "regex")
    genai_used = analysis_method == "llm"
    # Any non-LLM result where the LLM path was expected is a degraded/unavailable
    # outcome callers should be able to observe (regex fallback or, for images,
    # diagram_unavailable — there is no deterministic fallback for a diagram).
    degraded = analysis_method in ("regex_fallback", "diagram_unavailable")
    fallback_reason = getattr(analysis, "fallback_reason", None)

    if degraded:
        logger.warning(
            f"Requirements analysis ran in degraded ({analysis_method}) mode: {fallback_reason}"
        )

    # Prepare response
    response = {
        "action_required": "clarify" if needs_clarification else "proceed",
        "message": (
            "⚠️ Low confidence in requirements analysis. Please answer the clarification questions below before proceeding."
            if needs_clarification
            else "Requirements analysis complete. You can proceed with getting starter kit recommendations."
        ),
        # Observable fallback signal: when the LLM path was expected but a
        # deterministic fallback produced the result, callers/users can tell
        # the analysis quality changed.
        "degraded": degraded,
        "fallback_reason": fallback_reason,
        "ai_disclosure": {
            "genai_used": genai_used,
            "model": genai_config.get_active_model() if genai_used else None,
            "data_usage": "Your requirements text was processed by Amazon Bedrock. No data is stored for model training."
            if genai_used
            else "Analysis performed using deterministic rules only. No data sent to AI services.",
            "degraded": degraded,
            "fallback_reason": fallback_reason,
            "opt_out_available": True,
            "opt_out_instruction": "Set environment variable MDAA_AI_OPT_OUT=true to disable AI processing.",
        },
        "analysis": {
            "original_text": analysis.original_text,
            "use_cases": analysis.use_cases,
            "aws_services": analysis.aws_services,
            "constraints": analysis.constraints,
            "complexity_level": analysis.complexity_level.value,
            "confidence_score": analysis.confidence_score,
            "extracted_keywords": analysis.extracted_keywords,
            "identified_patterns": analysis.identified_patterns,
            "business_requirements": analysis.business_requirements,
            "technical_requirements": analysis.technical_requirements,
            "analysis_method": analysis_method,
        },
        "validation": {
            "is_valid": validation_result.is_valid,
            "confidence_level": validation_result.confidence_level,
            "validation_score": validation_result.validation_score,
            "issues": validation_result.issues,
            "warnings": validation_result.warnings,
            "suggestions": validation_result.suggestions,
            "missing_components": validation_result.missing_components,
        },
        "confidence_breakdown": confidence_breakdown,
        "clarification_questions": [
            {
                "question": q.question,
                "category": q.category,
                "priority": q.priority,
                "context": q.context,
                "suggested_answers": q.suggested_answers,
                "reasoning": q.reasoning,
            }
            for q in clarification_questions[:5]  # Top 5 questions
        ],
    }

    return response


def _create_diagram_analyzer():
    """Create the analyzer used for architecture-diagram (vision) analysis.

    Diagram analysis is multimodal and has no deterministic (regex) fallback the
    way the text path does, so this always instantiates the LLM analyzer. The
    analyzer's ``analyze_diagram`` method itself honestly honors the GenAI kill
    switch and AI opt-out (returning a ``diagram_unavailable`` result rather than
    crashing), so no gating is duplicated here.
    """
    from app.utils.llm_requirements_analyzer import LLMRequirementsAnalyzer

    return LLMRequirementsAnalyzer()


async def analyze_diagram_requirements(
    image_bytes: bytes, media_type: str, hint_text: str = ""
) -> dict[str, Any]:
    """Analyze an architecture-diagram image into the standard analysis response.

    Constructs the LLM analyzer, calls ``analyze_diagram`` (which applies the same
    allowlist filtering and confidence clamping as the text path, and returns an
    honest ``diagram_unavailable`` result on any failure), and builds the SAME
    response shape as ``analyze_requirements`` so the recommend/generate workflow
    is unchanged.

    Args:
        image_bytes: Raw bytes of the diagram image.
        media_type: MIME type of the image (e.g. "image/png").
        hint_text: Optional free-text hint about the diagram.

    Returns:
        The standard analysis response dict (see ``_build_analysis_response``).
    """
    # Log only non-sensitive metadata (hint length). The hint is customer-provided
    # natural language that may contain PII or secrets, so it must not be logged.
    logger.info(
        f"Analyzing architecture diagram ({media_type}, {len(image_bytes)} bytes)"
        + (f" with hint ({len(hint_text)} chars)" if hint_text else "")
    )

    try:
        analyzer = _create_diagram_analyzer()
        analysis = analyzer.analyze_diagram(image_bytes, media_type, hint_text)
        return _build_analysis_response(analyzer, analysis)
    except Exception as e:
        logger.error(f"Error analyzing architecture diagram: {e}", exc_info=True)
        raise ToolError(
            "Failed to analyze the architecture diagram. Ensure the image is a valid PNG/JPEG/WebP and retry."
        ) from e
