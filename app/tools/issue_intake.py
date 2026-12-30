# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Issue/bug/feature intake → Secure AI Foundations config proposal.

Thin orchestration for the "a user pastes a freeform bug/issue/feature
description; propose a Secure AI Foundations config path for it" modality. It reuses the
existing requirements analysis (:func:`app.tools.requirements.analyze_requirements`)
and starter-kit recommendation (:func:`app.tools.starter_kits.get_starter_kits`)
machinery, so the result plugs directly into the existing
recommend → generate workflow rather than inventing a divergent schema.

AI Disclosure: When GenAI analysis is enabled the pasted text is analyzed by the
same path as ``analyze_requirements`` (Amazon Bedrock); the ``ai_disclosure``
block reports honestly what actually ran. Set MDAA_AI_OPT_OUT=true to disable.
"""

from typing import Any

from loguru import logger

from app.tools.requirements import analyze_requirements
from app.tools.starter_kits import get_starter_kits
from app.utils.genai_security import (
    MAX_REQUIREMENTS_TEXT_LENGTH,
    sanitize_prompt_input,
)


def _next_step_for_decision(action_required: str, decision: dict[str, Any]) -> str:
    """Human-readable next step tying the analysis + decision to a concrete tool call."""
    if action_required == "clarify":
        return (
            "Confidence is low. Present the clarification_questions to the user and "
            "collect answers BEFORE generating anything. Then re-run this tool (or "
            "get_recommended_starter_kits) with the refined description."
        )

    action = decision.get("action")
    if action == "use_starter_kit":
        return (
            f"Strong starter-kit match ('{decision.get('starter_kit_name')}'). Ask the user "
            "for parameters (organization, vpc_id, subnet_id, environment), then call "
            "generate_config_tool with that starter_kit_name."
        )
    if action == "offer_extension":
        return (
            f"Partial match ('{decision.get('starter_kit_name')}'). Ask the user whether to "
            "use it as-is (generate_config_tool) or extend it (generate_custom_config_tool "
            "with the additional modules)."
        )
    if action == "build_custom":
        return (
            "No good starter-kit match. Present the decision.resolved_modules list to the "
            "user, collect organization/vpc_id/subnet_id/environment, then call "
            "generate_custom_config_tool with those EXACT module names."
        )
    return "Review the recommendation and decision, then proceed with the indicated tool."


async def propose_config_from_issue(
    issue_text: str, repo_location: str | None = None
) -> dict[str, Any]:
    """Turn a pasted freeform issue/bug/feature description into a config proposal.

    Sanitizes the text, runs the shared requirements analysis and starter-kit
    recommendation, and returns a consolidated proposal (analysis summary +
    decision + recommended kit/modules + next-step instructions) that reuses the
    existing response structures.

    Args:
        issue_text: Freeform pasted bug/issue/feature description.
        repo_location: Optional Secure AI Foundations repo path; defaults to the initialized index.

    Returns:
        Consolidated proposal dict. Raises ``ValueError`` on empty/blocked input.
    """
    if not issue_text or not issue_text.strip():
        raise ValueError("Issue text is empty. Paste the bug/issue/feature description.")

    sanitized = sanitize_prompt_input(issue_text, MAX_REQUIREMENTS_TEXT_LENGTH)
    if sanitized.blocked:
        raise ValueError(f"Issue text rejected: {sanitized.block_reason}")

    text = sanitized.sanitized_text
    logger.info(f"Proposing config from issue text ({len(text)} chars)")

    analysis_response = await analyze_requirements(text)
    kits = await get_starter_kits(requirements=text, repo_location=repo_location)

    decision = kits.get("decision", {})
    action_required = analysis_response.get("action_required", "proceed")

    return {
        "status": "success",
        "input_modality": "issue_text",
        "sanitization": {
            "was_modified": sanitized.was_modified,
            "warnings": sanitized.warnings,
        },
        "action_required": action_required,
        "message": analysis_response.get("message"),
        "analysis": analysis_response.get("analysis", {}),
        "clarification_questions": analysis_response.get("clarification_questions", []),
        "recommendation": {
            "requirements_summary": kits.get("requirements_summary", {}),
            "recommendations": kits.get("recommendations", []),
            "decision": decision,
            "top_match_score": kits.get("top_match_score"),
        },
        "next_step": _next_step_for_decision(action_required, decision),
        "ai_disclosure": analysis_response.get("ai_disclosure", {}),
    }
