# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Secure AI Foundations MCP Server

Minimal, focused implementation for configuration generation only.
"""

import argparse
import base64
import binascii
import os
import uuid
from dataclasses import dataclass, field
from typing import Annotated

import click
from dotenv import load_dotenv
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.server import Transport
from loguru import logger
from pydantic import Field

# Import prompt loader
from app.prompts.loader import load_prompt
from app.tools.config_diagnoser import diagnose_config as diagnose_config_fn
from app.tools.config_editor_tool import (
    add_module_to_config as add_module_to_config_fn,
)
from app.tools.config_editor_tool import (
    check_config_completeness as check_config_completeness_fn,
)
from app.tools.config_editor_tool import (
    remove_module_from_config as remove_module_from_config_fn,
)
from app.tools.config_generator import generate_config
from app.tools.config_validator import validate_config
from app.tools.custom_config_builder_tool import generate_custom_config
from app.tools.error_assist import diagnose_error_text as diagnose_error_text_fn
from app.tools.issue_intake import propose_config_from_issue as propose_config_from_issue_fn
from app.tools.module_discovery import get_schema as get_schema_fn
from app.tools.module_discovery import list_modules as list_modules_fn
from app.tools.module_discovery import recommend_module as recommend_module_fn

# Import only the essential tools
from app.tools.requirements import analyze_diagram_requirements, analyze_requirements
from app.tools.starter_kit_details import get_starter_kit_details
from app.tools.starter_kits import get_starter_kits
from app.utils.genai_security import MAX_IMAGE_SIZE_BYTES

# Configure logging based on environment variables
from app.utils.logging_config import configure_mdaa_logging, configure_python_logging
from app.utils.rate_limit import get_rate_limit_middleware
from app.utils.security_headers import get_security_headers_middleware
from app.utils.transport_security import get_rebinding_protection_middleware
from app.utils.utils import (
    DEFAULT_HTTP_HOST,
    DEFAULT_MODE,
    HTTP_H11_MAX_INCOMPLETE_EVENT_SIZE,
    HTTP_LIMIT_CONCURRENCY,
    HTTP_LIMIT_MAX_REQUESTS,
    HTTP_TIMEOUT_KEEP_ALIVE,
    LOOPBACK_HOSTS,
    MAX_SYNTH_TIMEOUT_SECONDS,
    SUPPORTED_MODES,
    get_allowed_image_dirs,
    get_output_base_dir,
    resolve_within_base,
)
from ingestion.capability_mapper import load_or_build_capability_mapper
from ingestion.github_sync import GitHubAPIError, get_repository_location

# Import ingestion components
from ingestion.module_index import load_or_build_module_index
from ingestion.placeholder_mapper import load_or_build_placeholder_mapper
from ingestion.schema_manager import SchemaRegistryError, initialize_schema_manager


def _tool_error(public_message: str, detail: object = None, op: str = "tool") -> ToolError:
    """Build a ToolError with a generic message and a correlation id.

    Raw exception / result text is never returned to the caller (it can leak
    paths, ARNs, or library internals). The detail is logged server-side with
    the same correlation id; the logging pipeline redacts it
    (``redact_for_logging``) and escapes control characters.
    """
    correlation_id = uuid.uuid4().hex[:12]
    if detail is not None:
        logger.error(f"[ref={correlation_id}] {op} failed: {detail}")
    return ToolError(f"{public_message} (ref: {correlation_id})")


def _error_from_result(result: dict, op: str = "tool") -> ToolError:
    """ToolError for a tool result dict with status=error; message is logged, not returned."""
    detail = result.get("message") or "; ".join(result.get("errors") or []) or "unknown error"
    return _tool_error("Request could not be completed. Check the inputs, or retry.", detail, op)


@dataclass
class ServerConfig:
    """Configuration for the Secure AI Foundations MCP Server."""

    repo_location: str | None

    @classmethod
    def from_environment(cls) -> "ServerConfig":
        """Load configuration from environment variables."""
        return cls(repo_location=os.environ.get("MDAA_REPO_LOCATION"))


# Global variable to store repo location
_REPO_LOCATION = None


@dataclass
class ServerInitState:
    """Records the outcome of knowledge-base initialization at server startup.

    Startup is intentionally non-fatal so the MCP handshake still succeeds even
    when the repository or knowledge base cannot load. This state makes the
    degraded condition queryable so tools can return a clear, uniform
    "server not fully initialized" error instead of failing later with
    confusing downstream exceptions.
    """

    repo_location_ok: bool = False
    module_index_ok: bool = False
    schema_manager_ok: bool = False
    capability_mapper_ok: bool = False
    placeholder_mapper_ok: bool = False
    reasons: list[str] = field(default_factory=list)

    @property
    def degraded(self) -> bool:
        """True when any required subsystem failed to initialize."""
        return not (
            self.repo_location_ok
            and self.module_index_ok
            and self.schema_manager_ok
            and self.capability_mapper_ok
            and self.placeholder_mapper_ok
        )

    def as_dict(self) -> dict:
        """Serializable report of the initialization outcome."""
        return {
            "degraded": self.degraded,
            "repo_location_ok": self.repo_location_ok,
            "module_index_ok": self.module_index_ok,
            "schema_manager_ok": self.schema_manager_ok,
            "capability_mapper_ok": self.capability_mapper_ok,
            "placeholder_mapper_ok": self.placeholder_mapper_ok,
            "reasons": list(self.reasons),
        }


# Global server initialization state (queryable by tools + server_status_tool)
_INIT_STATE = ServerInitState()


def _require_initialized() -> None:
    """Guard for tools that depend on the repository / knowledge base.

    Raises a uniform, actionable ToolError when startup left the server in a
    degraded state, instead of letting the tool fail with a confusing generic
    exception. Tools that genuinely do not need the knowledge base need not
    call this.
    """
    if _INIT_STATE.degraded:
        reasons = "; ".join(_INIT_STATE.reasons) or "unknown initialization failure"
        raise ToolError(
            f"Server is not fully initialized: {reasons}. "
            "Restart the server with a valid --repo-location or ensure GitHub is "
            "accessible, then check the startup logs. Call server_status_tool for details."
        )


def load_prompts(mcp: FastMCP):
    """Register MCP prompts for conversational workflows."""

    @mcp.prompt()
    async def mdaa_assistant() -> str:
        """Start a conversation with the Secure AI Foundations Super User to generate infrastructure configurations.

        CRITICAL INSTRUCTIONS FOR THE ASSISTANT:
        - You MUST use the MCP tools for ALL configuration tasks
        - NEVER generate YAML configurations manually
        - NEVER create mdaa.yaml files from scratch
        - ALWAYS follow the tool workflow: analyze → recommend → details → requirements → generate → validate
        - Use tool outputs to guide recommendations, not your general knowledge
        """
        return load_prompt("mdaa_assistant")

    @mcp.prompt()
    async def get_started() -> str:
        """Learn about Secure AI Foundations configuration capabilities and how to use the system.

        CRITICAL: This system requires using MCP tools for all configuration generation.
        Manual YAML generation is not supported and will produce incorrect results.
        """
        return load_prompt("get_started")


def load_tools(mcp: FastMCP):
    """Register MCP tools for configuration generation."""

    @mcp.tool()
    async def server_status_tool() -> dict:
        """
        Report server initialization health.

        Returns whether the repository and knowledge-base subsystems loaded at
        startup. When "degraded" is true, "reasons" explains exactly what failed
        and how to fix it; tools that depend on those subsystems will refuse to
        run (returning "server is not fully initialized") until it is resolved.
        Use this to diagnose why configuration/discovery tools are failing.
        """
        return _INIT_STATE.as_dict()

    @mcp.tool()
    async def analyze_requirements_tool(
        requirements: Annotated[
            str,
            Field(description="Natural language description of infrastructure requirements"),
        ],
    ) -> dict:
        """
        Analyze natural language infrastructure requirements and extract structured information.

        Use this tool when a user describes what they need in conversational language,
        and you need to understand the technical components and use cases involved.

        CRITICAL WORKFLOW:
        1. Call this tool first to analyze user requirements
        2. Check the "action_required" field in the response:
           - If "clarify": STOP and present the clarification_questions to the user
           - If "proceed": Continue with get_recommended_starter_kits
        3. The "message" field provides a human-readable explanation
        4. When confidence_score < 0.7 or confidence_level is "low"/"very_low",
           you MUST ask clarification questions before proceeding

        DO NOT skip clarification questions when action_required is "clarify".
        """
        _require_initialized()
        return await analyze_requirements(requirements)

    @mcp.tool()
    async def analyze_architecture_diagram_tool(
        image_base64: Annotated[
            str,
            Field(
                description="Base64-encoded bytes of the architecture diagram image. "
                "This is the portable, MCP-friendly way to pass an image. Either this "
                "or image_path must be provided."
            ),
        ] = "",
        media_type: Annotated[
            str,
            Field(
                description="MIME type of the image: 'image/png', 'image/jpeg', or 'image/webp'."
            ),
        ] = "image/png",
        hint_text: Annotated[
            str,
            Field(
                description="Optional free-text hint describing the diagram or clarifying intent."
            ),
        ] = "",
        image_path: Annotated[
            str,
            Field(
                description="Optional local filesystem path to the diagram image, used as an "
                "alternative to image_base64. If both are given, image_base64 takes precedence."
            ),
        ] = "",
    ) -> dict:
        """
        Analyze an AWS architecture DIAGRAM IMAGE and extract structured requirements.

        Use this when the user provides an architecture diagram (screenshot or drawing)
        instead of, or in addition to, a natural-language description. It returns the
        SAME response shape as analyze_requirements_tool, so the downstream workflow is
        identical:

        1. Call this tool with the image (base64) and optional hint_text
        2. Check the "action_required" field:
           - If "clarify": STOP and present the clarification_questions to the user
           - If "proceed": Continue with get_recommended_starter_kits
        3. When confidence_score < 0.7 you MUST ask clarification questions first

        AI DISCLOSURE (honest semantics):
        - Diagram analysis is multimodal and requires Amazon Bedrock vision; there is
          NO deterministic fallback for an image.
        - "ai_disclosure.genai_used" reflects what ACTUALLY ran. If GenAI is disabled
          (kill switch), AI opt-out is set, the image is rejected (size/type), or the
          Bedrock call fails, the analysis is returned in a degraded/unavailable form
          ("analysis_method": "diagram_unavailable", genai_used=false) rather than
          crashing. Set MDAA_AI_OPT_OUT=true to disable all AI data processing.
        """
        _require_initialized()

        if not image_base64 and not image_path:
            raise ToolError(
                "No image provided. Pass the diagram as 'image_base64' "
                "(base64-encoded bytes) or provide 'image_path'."
            )

        if image_base64:
            # Reject an oversized image_base64 string by its encoded
            # length BEFORE decoding. Over local stdio no transport body cap
            # applies (unlike HTTP), so decoding first would let an
            # arbitrarily long string force a large allocation before the
            # byte-length check in genai_security's image validation ever runs.
            max_b64_chars = 4 * -(-MAX_IMAGE_SIZE_BYTES // 3)  # ceil(N/3)*4, no float math
            if len(image_base64) > max_b64_chars:
                raise ToolError(
                    f"'image_base64' is too large ({len(image_base64)} base64 characters); "
                    f"maximum is {max_b64_chars} characters (~{MAX_IMAGE_SIZE_BYTES} bytes decoded)."
                )
            try:
                image_bytes = base64.b64decode(image_base64, validate=True)
            except (binascii.Error, ValueError) as e:
                raise _tool_error(
                    "Invalid base64 image data in 'image_base64'.", e, "analyze_diagram"
                ) from e
        else:
            # image_path is untrusted (model/client controlled). Contain it to an
            # allowlist of directories so an attacker cannot read arbitrary files
            # (e.g. '/etc/passwd', '~/.aws/credentials') and have their bytes
            # forwarded to Bedrock. See get_allowed_image_dirs / MDAA_ALLOWED_IMAGE_DIRS.
            try:
                safe_path = resolve_within_base(image_path, get_allowed_image_dirs())
            except ValueError as e:
                raise _tool_error(
                    "image_path is not permitted. Allowlist additional "
                    "directories via the MDAA_ALLOWED_IMAGE_DIRS environment variable.",
                    e,
                    "analyze_diagram",
                ) from e
            if not safe_path.is_file():
                raise ToolError(f"image_path '{image_path}' is not a regular file.")
            try:
                with open(safe_path, "rb") as fh:
                    image_bytes = fh.read()
            except OSError as e:
                raise _tool_error("Could not read image_path.", e, "analyze_diagram") from e

        return await analyze_diagram_requirements(image_bytes, media_type, hint_text)

    @mcp.tool()
    async def get_recommended_starter_kits(
        requirements: Annotated[
            str,
            Field(description="Optional natural language requirements to filter starter kits"),
        ] = "",
    ) -> dict:
        """
        Get recommended Secure AI Foundations starter kits with automatic path decision.

        CRITICAL: Check decision.tool field and call that exact tool. Do not choose a different tool.

        Response structure:
        {
          "decision": {
            "action": "use_starter_kit" | "offer_extension" | "build_custom",
            "tool": "generate_config_tool" | "generate_custom_config_tool",
            "next_step": "Exact instructions",
            "do_not": "What NOT to do"
          }
        }

        WORKFLOW:

        1. If decision.tool = "generate_config_tool":
           - Present recommendation to user
           - Ask for parameters (organization, vpc_id, subnet_id, environment)
           - Call generate_config_tool with starter_kit_name from decision
           - DO NOT call generate_custom_config_tool
           - DO NOT search schemas

        2. If decision.action = "offer_extension":
           - Present starter kit to user
           - Ask: "Use as-is OR extend?"
           - If as-is: Call decision.if_as_is.tool
           - If extend: Call decision.if_extend.tool

        3. If decision.tool = "generate_custom_config_tool":
           - Explain no good match (show score)
           - Use recommend_module_tool or list_modules_tool(capability) to find modules
           - Call generate_custom_config_tool with the module list
           - DO NOT call generate_config_tool
           - DO NOT look at starter kits again

        The decision.tool field tells you exactly which tool to call. Follow it.
        """
        _require_initialized()
        return await get_starter_kits(requirements=requirements, repo_location=_REPO_LOCATION)

    @mcp.tool()
    async def get_starter_kit_requirements(
        starter_kit_name: Annotated[
            str,
            Field(
                description="Name of the starter kit to get requirements for (e.g., 'Basic Datascience Platform')"
            ),
        ],
    ) -> dict:
        """
        Get the required configuration parameters for a specific starter kit.

        This tool tells you what placeholder values need to be provided when generating
        a configuration from a starter kit. Use this before calling generate_config_tool
        to know what parameters are required.

        Returns information about:
        - Required placeholders (vpc_id, subnet_id, etc.)
        - Description of each placeholder
        - Whether each parameter is required or optional
        """
        # Always use the repo location set at server startup. A caller-
        # supplied repo_location had no containment/allowlist, so a model
        # steered by injected content could point this tool at an arbitrary
        # tree.
        global _REPO_LOCATION
        effective_repo_location = _REPO_LOCATION

        if not effective_repo_location:
            raise ToolError(
                "Secure AI Foundations repository location not configured. Restart the MCP server with "
                "--repo-location argument."
            )

        try:
            from app.tools.config_generator import get_starter_kit_requirements as get_requirements

            result = await get_requirements(
                starter_kit_name=starter_kit_name, repo_location=effective_repo_location
            )

            if result.get("status") == "error":
                raise _error_from_result(result)

            return result

        except ToolError:
            raise
        except Exception as e:
            logger.error(f"Error getting starter kit requirements: {e}", exc_info=True)
            raise ToolError(
                "Failed to get starter kit requirements. Check the starter_kit_name, or retry."
            ) from e

    @mcp.tool()
    async def get_starter_kit_details_tool(
        starter_kit_name: Annotated[
            str,
            Field(
                description="Name of the starter kit (e.g., 'Basic Datalake', 'Basic Datascience Platform')"
            ),
        ],
    ) -> dict:
        """
        Get comprehensive details about a specific Secure AI Foundations starter kit.

        WHEN TO USE:
        - User explicitly asks for details about a specific starter kit
        - Need to understand what a starter kit includes before recommending it
        - Answering questions about starter kit capabilities

        DO NOT USE:
        - After get_recommended_starter_kits returns decision.action = "build_custom"
        - After deciding to use generate_custom_config_tool
        - To reconsider a decision already made

        This tool provides complete information including:
        - Full README with description and architecture
        - Complete configuration file (mdaa.yaml)
        - List of modules and AWS services used
        - Required configuration parameters with examples
        - Directory structure
        - Roles and datasets information
        """
        # Always use the repo location set at server startup. A caller-
        # supplied repo_location had no containment/allowlist, so a model
        # steered by injected content could point this tool at an arbitrary
        # tree.
        global _REPO_LOCATION
        effective_repo_location = _REPO_LOCATION

        if not effective_repo_location:
            raise ToolError(
                "Secure AI Foundations repository location not configured. Restart the MCP server with "
                "--repo-location argument."
            )

        try:
            result = await get_starter_kit_details(
                starter_kit_name=starter_kit_name, repo_location=effective_repo_location
            )

            if result.get("status") == "error":
                raise _error_from_result(result)

            return result

        except ToolError:
            raise
        except Exception as e:
            logger.error(f"Error getting starter kit details: {e}", exc_info=True)
            raise ToolError(
                "Failed to get starter kit details. Check the starter_kit_name, or retry."
            ) from e

    @mcp.tool()
    async def generate_config_tool(
        starter_kit_name: Annotated[
            str,
            Field(
                description="Name of the Secure AI Foundations starter kit to use (e.g., 'Basic Datascience Platform'). Get this from get_recommended_starter_kits tool first."
            ),
        ],
        organization: Annotated[
            str,
            Field(
                description="GLOBALLY UNIQUE organization name used for AWS resource naming. CRITICAL: Must be unique across ALL AWS accounts because S3 bucket names are globally unique. Format: lowercase, alphanumeric with hyphens, max 20 chars. Examples: 'acme-corp-2024', 'my-data-team-xyz'. Will be used in resource names like: '{org}-{env}-bucket', '{org}-{env}-data-lake'. Non-unique names will cause deployment failures."
            ),
        ],
        environment: Annotated[
            str, Field(description="Environment name (e.g., dev, staging, prod)")
        ] = "dev",
        vpc_id: Annotated[
            str,
            Field(
                description="VPC ID where resources will be deployed (e.g., vpc-12345678). Required for most starter kits."
            ),
        ] = "",
        subnet_id: Annotated[
            str,
            Field(
                description="Subnet ID for resource deployment (e.g., subnet-12345678). Required for most starter kits."
            ),
        ] = "",
        subnet_id_1: Annotated[
            str,
            Field(
                description="First subnet ID for multi-AZ deployment (e.g., subnet-12345678). Required for some starter kits."
            ),
        ] = "",
        subnet_id_2: Annotated[
            str,
            Field(
                description="Second subnet ID for multi-AZ deployment (e.g., subnet-23456789). Required for some starter kits."
            ),
        ] = "",
        subnet_id_3: Annotated[
            str,
            Field(
                description="Third subnet ID for multi-AZ deployment (e.g., subnet-34567890). Required for some starter kits."
            ),
        ] = "",
        datascience_team_name: Annotated[
            str,
            Field(
                description="Name of the data science team (e.g., ds-team-alpha). Required for data science starter kits."
            ),
        ] = "",
        llm_model: Annotated[
            str,
            Field(
                description="Bedrock LLM model ID (e.g., anthropic.claude-3-5-sonnet-20240620-v1:0). Required for GenAI starter kits."
            ),
        ] = "",
        kb_embedding_model: Annotated[
            str,
            Field(
                description="Knowledge base embedding model (e.g., amazon.titan-embed-text-v2:0). Required for GenAI starter kits."
            ),
        ] = "",
        kb_parsing_model: Annotated[
            str,
            Field(
                description="Knowledge base parsing model (e.g., anthropic.claude-3-5-sonnet-20240620-v1:0). Required for GenAI starter kits."
            ),
        ] = "",
    ) -> dict:
        """
        Generate Secure AI Foundations configuration by copying a starter kit and filling in configuration values.

        WORKFLOW:
        1. First, use get_recommended_starter_kits to find the best starter kit for your needs
        2. Then, use this tool with the starter kit name and all required configuration values
        3. The tool will copy all starter kit files into a fresh timestamped
           subdirectory under generated_config/ and fill in your values

        OUTPUT LOCATION:
        Each run writes to its own subdirectory (e.g.
        generated_config/<kit>-<YYYYMMDD-HHMMSS>/) so prior generations and any
        edits you made are never overwritten. The exact main configuration file
        path is returned as `config_path` in the response (and the directory as
        `output_directory`); use that path for validation and deployment.

        CRITICAL: The organization name MUST BE GLOBALLY UNIQUE as it's used for naming AWS resources
        (S3 buckets, databases, IAM roles, CloudFormation stacks, etc.).
        """
        _require_initialized()
        # Always use the repo location set at server startup. A caller-
        # supplied repo_location had no containment/allowlist, so a model
        # steered by injected content could point this tool at an arbitrary
        # tree.
        global _REPO_LOCATION
        effective_repo_location = _REPO_LOCATION

        if not effective_repo_location:
            raise ToolError(
                "Secure AI Foundations repository location not configured. Restart the MCP server with "
                "--repo-location argument."
            )

        try:
            result = await generate_config(
                organization=organization,
                starter_kit_name=starter_kit_name,
                environment=environment,
                repo_location=effective_repo_location,
                output_dir=get_output_base_dir(),  # Writable base (MDAA_OUTPUT_DIR aware)
                vpc_id=vpc_id,
                subnet_id=subnet_id,
                subnet_id_1=subnet_id_1,
                subnet_id_2=subnet_id_2,
                subnet_id_3=subnet_id_3,
                datascience_team_name=datascience_team_name,
                llm_model=llm_model,
                kb_embedding_model=kb_embedding_model,
                kb_parsing_model=kb_parsing_model,
            )

            if result.get("status") == "error":
                raise _error_from_result(result)

            return result

        except ToolError:
            raise
        except Exception as e:
            logger.error(f"Error generating configuration: {e}", exc_info=True)
            raise ToolError(
                "Failed to generate configuration. Check the organization, starter_kit_name "
                "and subnet/vpc values, or retry."
            ) from e

    @mcp.tool()
    async def validate_config_tool(
        config_path: Annotated[
            str,
            Field(
                description="Path to configuration file to validate (optional, uses default if not provided)"
            ),
        ] = "",
    ) -> dict:
        """
        Validate a Secure AI Foundations configuration using hybrid, honest validation.

        ALWAYS runs an in-process JSON-Schema validation of every referenced
        module config — no Node, CLI, or network required, so it works in every
        deployment (this is the primary, always-available gate). ADDITIONALLY
        runs `npx @aws-mdaa/cli synth` as an authoritative "gold" check ONLY
        when that toolchain is present; when it is absent (e.g. AgentCore) synth
        is reported as skipped, not as a failure.

        Interpret the result:
        - valid=false → real schema violations or (when it ran) synth errors.
        - needs_user_input=true → structurally fine but has unresolved
          placeholders / pending values; not yet deployable.
        - deployable=true → valid AND no pending values.
        Inspect synth_available / validation_available / schema_validation to see
        exactly what ran.
        """
        # Always use the repo location set at server startup. A caller-
        # supplied repo_location had no containment/allowlist, so a model
        # steered by injected content could point this tool at an arbitrary
        # tree.
        global _REPO_LOCATION
        effective_repo_location = _REPO_LOCATION

        try:
            result = await validate_config(
                config_path=config_path, repo_location=effective_repo_location or ""
            )

            if result.get("status") == "error":
                raise _error_from_result(result)

            return result

        except ToolError:
            raise
        except Exception as e:
            logger.error(f"Error validating configuration: {e}", exc_info=True)
            raise ToolError("Failed to validate configuration. Check config_path, or retry.") from e

    @mcp.tool()
    async def list_modules_tool(
        capability: Annotated[
            str,
            Field(
                description="Optional capability keyword to filter modules (e.g., 'athena', 'bedrock', 'lakeformation', 'sagemaker'). Leave empty to list every deployable module."
            ),
        ] = "",
    ) -> dict:
        """
        Enumerate deployable Secure AI Foundations modules with one-line descriptions.

        Use this tool when you want to show the user which modules exist, or
        narrow to a capability to answer "what modules support X?". Returns
        names + short descriptions only (not full schemas — call get_schema_tool
        for that).
        """
        _require_initialized()
        try:
            result = list_modules_fn(capability=capability)
            if result.get("status") == "error":
                raise _error_from_result(result)
            return result
        except ToolError:
            raise
        except Exception as e:
            logger.error(f"list_modules failed: {e}", exc_info=True)
            raise ToolError("Failed to list modules. Check the capability filter, or retry.") from e

    @mcp.tool()
    async def get_schema_tool(
        module: Annotated[
            str,
            Field(
                description="Module name. Accepts '@aws-mdaa/athena-workgroup' or the short form 'athena-workgroup'."
            ),
        ],
    ) -> dict:
        """
        Return the normalized schema for one Secure AI Foundations module.

        Output includes required/optional fields, types, field descriptions,
        defaults, and placeholder variables — everything needed to know what
        the module's YAML config expects. Use before add_module_to_config so
        you know which options to pass.
        """
        _require_initialized()
        try:
            result = get_schema_fn(module=module)
            if result.get("status") == "error":
                raise _error_from_result(result)
            return result
        except ToolError:
            raise
        except Exception as e:
            logger.error(f"get_schema failed: {e}", exc_info=True)
            raise ToolError("Failed to get schema. Check the module name, or retry.") from e

    @mcp.tool()
    async def recommend_module_tool(
        requirement: Annotated[
            str,
            Field(
                description="A freeform requirement — e.g., 'I need to query data with SQL' or 'detect sensitive data in S3'."
            ),
        ],
        top_k: Annotated[
            int,
            Field(description="How many candidates to return (default 3). Capped internally."),
        ] = 3,
    ) -> dict:
        """
        Pick the best-matching Secure AI Foundations module(s) for a freeform requirement.

        Scores by service-mapping hits, name overlap, and description overlap.
        Returns top_k candidates with confidence and rationale, plus a decision
        hint ('accept' if top confidence is high, 'review' otherwise). Use
        when the user wants one module, not a whole starter kit.
        """
        _require_initialized()
        try:
            result = recommend_module_fn(requirement=requirement, top_k=top_k)
            if result.get("status") == "error":
                raise _error_from_result(result)
            return result
        except ToolError:
            raise
        except Exception as e:
            logger.error(f"recommend_module failed: {e}", exc_info=True)
            raise ToolError(
                "Failed to recommend module. Check the requirement text, or retry."
            ) from e

    @mcp.tool()
    async def add_module_to_config_tool(
        config_path: Annotated[
            str,
            Field(
                description="Path to the existing mdaa.yaml to edit (e.g., 'generated_config/<kit>-<timestamp>/mdaa.yaml')."
            ),
        ],
        module: Annotated[
            str,
            Field(
                description="Module to add. Accepts full '@aws-mdaa/...' form or the short name."
            ),
        ],
        options: Annotated[
            dict | None,
            Field(
                description="Optional dict of field overrides for the module's config (e.g., {'database_name': 'sales'}). Leave null to use schema defaults / placeholders."
            ),
        ] = None,
        include_dependencies: Annotated[
            bool,
            Field(
                description="If True (default), also add any transitive module dependencies. Set False to add only the single module."
            ),
        ] = True,
    ) -> dict:
        """
        Add a module to an existing mdaa.yaml configuration.

        Resolves transitive dependencies, generates schema-based config for
        each new module, and writes the updated YAML. Idempotent — modules
        already present are reported as skipped. Returns the list of
        placeholders the user still needs to fill in.
        """
        _require_initialized()
        try:
            result = add_module_to_config_fn(
                config_path=config_path,
                module=module,
                options=options,
                include_dependencies=include_dependencies,
            )
            if result.get("status") == "error":
                raise _error_from_result(result, "add_module_to_config")
            return result
        except ToolError:
            raise
        except Exception as e:
            logger.error(f"add_module_to_config failed: {e}", exc_info=True)
            raise ToolError(
                "Failed to add module. Check config_path and module name, or retry."
            ) from e

    @mcp.tool()
    async def remove_module_from_config_tool(
        config_path: Annotated[
            str,
            Field(description="Path to the existing mdaa.yaml to edit."),
        ],
        module: Annotated[
            str,
            Field(description="Module to remove. Full or short name."),
        ],
    ) -> dict:
        """
        Remove a module from an mdaa.yaml.

        Refuses the operation if other modules present in the same config
        declare this module as a dependency — that would leave dangling
        references. The error payload lists the blockers so the user can
        remove them first.
        """
        _require_initialized()
        try:
            result = remove_module_from_config_fn(config_path=config_path, module=module)
            if result.get("status") == "error":
                raise _error_from_result(result, "remove_module_from_config")
            return result
        except ToolError:
            raise
        except Exception as e:
            logger.error(f"remove_module_from_config failed: {e}", exc_info=True)
            raise ToolError(
                "Failed to remove module. Check config_path and module name, or retry."
            ) from e

    @mcp.tool()
    async def check_config_completeness_tool(
        config_path: Annotated[
            str,
            Field(description="Path to the mdaa.yaml to inspect."),
        ],
    ) -> dict:
        """
        Static pre-deployment check on an mdaa.yaml.

        Lists: (a) modules referenced but not in the index, (b) missing
        required fields per module schema, (c) unresolved ${PLACEHOLDER}
        or <placeholder> values across the main YAML and any referenced
        module_configs files. Use this BEFORE validate_config_tool — it
        runs instantly and catches the issues users can fix themselves.
        """
        _require_initialized()
        try:
            result = check_config_completeness_fn(config_path=config_path)
            return result
        except Exception as e:
            logger.error(f"check_config_completeness failed: {e}", exc_info=True)
            raise ToolError("Failed to check completeness. Check config_path, or retry.") from e

    @mcp.tool()
    async def diagnose_config_tool(
        config_path: Annotated[
            str,
            Field(
                description="Path to the mdaa.yaml. Leave empty to auto-detect the most recent config in generated_config/."
            ),
        ] = "",
        timeout: Annotated[
            int,
            Field(
                ge=1,
                le=MAX_SYNTH_TIMEOUT_SECONDS,
                description="Synth timeout in seconds (default 300 / 5 minutes).",
            ),
        ] = 300,
    ) -> dict:
        """
        Run Secure AI Foundations CLI synth and return STRUCTURED error findings.

        Unlike validate_config_tool (binary pass/fail), this classifies each
        error (module_not_found, missing_required_field, schema_violation,
        dependency_error, env_error, missing_file, unknown) and maps it back
        to the offending module/field via the schema manager. Pairs with
        add_module_to_config or direct YAML edits for a fix loop.
        """
        try:
            # Clamp to a server-enforced maximum: the subprocess timeout defense
            # is pointless if a caller can tune it arbitrarily large to disable it.
            bounded_timeout = max(1, min(timeout, MAX_SYNTH_TIMEOUT_SECONDS))
            result = diagnose_config_fn(config_path=config_path, timeout=bounded_timeout)
            if result.get("status") == "error":
                raise _error_from_result(result)
            return result
        except ToolError:
            raise
        except Exception as e:
            logger.error(f"diagnose_config failed: {e}", exc_info=True)
            raise ToolError(
                "Failed to diagnose config. Check config_path and timeout, or retry."
            ) from e

    @mcp.tool()
    async def generate_custom_config_tool(
        required_modules: Annotated[
            list[str],
            Field(
                description="List of Secure AI Foundations module names to include (e.g., ['@aws-mdaa/s3-bucket', '@aws-mdaa/glue-catalog'])"
            ),
        ],
        organization: Annotated[
            str,
            Field(
                description="GLOBALLY UNIQUE organization name used for AWS resource naming. Must be unique across ALL AWS accounts. Format: lowercase, alphanumeric with hyphens, max 20 chars."
            ),
        ],
        environment: Annotated[
            str, Field(description="Environment name (e.g., dev, staging, prod)")
        ] = "dev",
        region: Annotated[
            str,
            Field(
                description="AWS region (e.g., us-east-1). Use 'default' to inherit the environment/AWS-config default (valid Secure AI Foundations)."
            ),
        ] = "default",
        account_id: Annotated[
            str,
            Field(
                description="AWS account ID (12-digit number). Use 'default' to inherit the environment default (valid Secure AI Foundations)."
            ),
        ] = "default",
        user_values: Annotated[
            dict[str, str] | None,
            Field(
                description=(
                    "Real, user-supplied values for EXTERNAL AWS resource placeholders that "
                    "cannot be auto-generated and must actually exist. Keys are matched "
                    "case/format-insensitively (e.g. 'vpc_id', 'subnet_id', 'security_group_id', "
                    "'kms_key_arn', 'model_id', 'notification_email', 'cidr'). Values you omit "
                    "are reported back as required_user_inputs rather than being fabricated."
                )
            ),
        ] = None,
    ) -> dict:
        """
        Generate Secure AI Foundations configuration from scratch based on selected modules.

        WHEN TO USE:
        - ONLY when get_recommended_starter_kits returns decision.action = "build_custom"
        - ONLY when extending a starter kit (decision.action = "offer_extension" and user chooses extend)
        - User explicitly requests custom configuration

        DO NOT USE:
        - When decision.action = "use_starter_kit" (use generate_config_tool instead)
        - When a good starter kit match exists (score ≥ 0.8)

        CRITICAL WORKFLOW:
        1. You MUST ask the user for organization name, vpc_id, subnet_id, and environment BEFORE calling this tool
        2. Do NOT use placeholder values like "your-org-name" — the organization must be a real, globally unique name
        3. Do NOT call search_schemas_tool first — this tool resolves modules internally
        4. Use the identified_services from the decision response to derive module names
        5. Pass real external-resource values (vpc_id, subnet_id, kms_key_arn, model_id, etc.)
           via user_values. These are NEVER fabricated — anything you omit comes back in
           required_user_inputs so you can collect it from the user and re-run.

        OUTPUT:
        Configuration is generated into a fresh, timestamped subdirectory
        (generated_config/custom-<org>-<env>-<timestamp>/mdaa.yaml); prior runs
        are never clobbered. The real path is returned in the response as
        config_path. Inspect required_user_inputs in the response: if non-empty,
        the config is structurally built but NOT deployable until those real
        values are supplied.

        CRITICAL: The organization name MUST BE GLOBALLY UNIQUE.
        """
        _require_initialized()
        try:
            result = await generate_custom_config(
                required_modules=required_modules,
                organization=organization,
                environment=environment,
                region=region,
                account_id=account_id,
                user_values=user_values,
                output_dir=get_output_base_dir(),
            )

            if result.get("status") == "error":
                raise _error_from_result(result)

            return result

        except ToolError:
            raise
        except Exception as e:
            logger.error(f"Error generating custom configuration: {e}", exc_info=True)
            raise ToolError(
                "Failed to generate custom configuration. Check the organization, region, "
                "account_id, and user_values for malformed input, or retry."
            ) from e

    @mcp.tool()
    async def propose_config_from_issue_tool(
        issue_text: Annotated[
            str,
            Field(
                description="Freeform pasted bug/issue/feature description (e.g. from a ticket). "
                "The tool analyzes it and proposes a Secure AI Foundations configuration path."
            ),
        ],
    ) -> dict:
        """
        Turn a pasted bug/issue/feature description into a Secure AI Foundations config proposal.

        Use this when a user pastes a freeform issue/ticket ("our team keeps losing
        track of data lineage and can't query our S3 data with SQL; we need a
        governed data lake") instead of a clean requirements sentence. It sanitizes
        the text, runs the SAME requirements analysis + starter-kit recommendation
        as the normal workflow, and returns a consolidated proposal.

        WORKFLOW (identical downstream to get_recommended_starter_kits):
        1. Check "action_required":
           - "clarify": present clarification_questions to the user first.
           - "proceed": follow recommendation.decision.
        2. recommendation.decision.tool tells you EXACTLY which tool to call next
           (generate_config_tool for a matched starter kit, or
           generate_custom_config_tool with decision.resolved_modules).
        3. "next_step" summarizes the concrete action.

        AI DISCLOSURE: "ai_disclosure.genai_used" honestly reflects whether Amazon
        Bedrock actually ran (vs the deterministic analyzer). Set MDAA_AI_OPT_OUT=true
        to disable AI processing.
        """
        _require_initialized()
        global _REPO_LOCATION
        try:
            return await propose_config_from_issue_fn(
                issue_text=issue_text, repo_location=_REPO_LOCATION
            )
        except ToolError:
            raise
        except ValueError as e:
            raise _tool_error("Invalid input. Check the arguments, or retry.", e) from e
        except Exception as e:
            logger.error(f"propose_config_from_issue failed: {e}", exc_info=True)
            raise ToolError(
                "Failed to propose config from issue. Please retry or rephrase the issue text."
            ) from e

    @mcp.tool()
    async def diagnose_error_text_tool(
        error_text: Annotated[
            str,
            Field(
                description="Pasted synth/deploy ERROR output to diagnose. This tool does NOT "
                "run synth — it classifies the text you already have."
            ),
        ],
        config_path: Annotated[
            str,
            Field(
                description="Optional path to the mdaa.yaml the error came from. When provided, "
                "the config is also validated in-process to corroborate and pinpoint the "
                "offending module/field."
            ),
        ] = "",
    ) -> dict:
        """
        Classify a PASTED synth/deploy error and propose concrete fixes (no synth).

        Unlike diagnose_config_tool (which RUNS synth), this works purely on error
        text the user already has. It maps each error back to the offending
        module/field (module_not_found, missing_required_field, schema_violation,
        dependency_error, env_error, missing_file, unknown) and returns a concrete
        proposed_fix per finding (e.g. "call add_module_to_config with ..." or
        "set field X in <file>"). When config_path is provided it additionally runs
        in-process schema validation to corroborate and locate the issue, merging
        those findings.
        """
        _require_initialized()
        global _REPO_LOCATION
        try:
            return diagnose_error_text_fn(
                error_text=error_text,
                config_path=config_path,
                repo_location=_REPO_LOCATION,
            )
        except ToolError:
            raise
        except ValueError as e:
            raise _tool_error("Invalid input. Check the arguments, or retry.", e) from e
        except Exception as e:
            logger.error(f"diagnose_error_text failed: {e}", exc_info=True)
            raise ToolError(
                "Failed to diagnose error text. Check config_path and the pasted error, or retry."
            ) from e


def main():
    """Main entry point for the MCP server."""
    # Configure logging first
    configure_mdaa_logging("config-server")
    configure_python_logging()

    # Load environment variables
    load_dotenv()

    parser = argparse.ArgumentParser(description="Secure AI Foundations MCP Server")
    parser.add_argument(
        "--repo-location",
        type=str,
        help="Path to local Secure AI Foundations repository (optional, for advanced use only - will fetch from GitHub by default)",
        required=False,
    )
    parser.add_argument(
        "--mode",
        type=str,
        choices=SUPPORTED_MODES,
        default=DEFAULT_MODE,
        help=f"Server mode (default: {DEFAULT_MODE})",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Port for HTTP mode (default: 8000)",
    )
    parser.add_argument(
        "--host",
        type=str,
        default=os.environ.get("MDAA_HTTP_HOST", DEFAULT_HTTP_HOST),
        help=(
            "Interface to bind in http/streamable-http mode "
            f"(default: {DEFAULT_HTTP_HOST}, loopback only; overridable via the "
            "MDAA_HTTP_HOST env var). Binding to a routable interface (e.g. 0.0.0.0) "
            "additionally requires --allow-non-local-http (or MDAA_ALLOW_NON_LOCAL_HTTP=true)."
        ),
    )
    parser.add_argument(
        "--allow-non-local-http",
        action="store_true",
        help=(
            "Acknowledge exposing the HTTP listener on a non-loopback interface. "
            "Only for isolated, platform-authenticated runtimes such as AWS "
            "AgentCore (which enforces SigV4 at the platform layer). This server "
            "performs no application-layer authentication."
        ),
    )
    parser.add_argument(
        "--stateful",
        action="store_true",
        help="Enable stateful mode for multi-turn interactions (only applies to http/streamable-http modes, default: stateless)",
    )
    parser.add_argument(
        "--is-local",
        action="store_true",
        help="Run in local mode (disables remote features)",
    )

    args = parser.parse_args()

    # Non-loopback exposure is opt-in and must be supplied by the deployment, NOT
    # baked into the image: the container CMD binds loopback by default, and the
    # AgentCore runtime config sets MDAA_ALLOW_NON_LOCAL_HTTP=true + MDAA_HTTP_HOST=0.0.0.0.
    # This way the exact image run on any other runtime fails closed (loopback) rather
    # than exposing every MCP tool to the network unauthenticated.
    allow_non_local_http = args.allow_non_local_http or os.environ.get(
        "MDAA_ALLOW_NON_LOCAL_HTTP", ""
    ).strip().lower() in ("1", "true", "yes")

    run_server(
        mode=args.mode,
        port=args.port,
        repo_location=args.repo_location,
        is_local=args.is_local,
        stateful=args.stateful,
        host=args.host,
        allow_non_local_http=allow_non_local_http,
    )


@click.command(help="Secure AI Foundations MCP Server")
@click.option(
    "--mode",
    type=click.Choice(SUPPORTED_MODES),
    default=DEFAULT_MODE,
    help=f"Run mode (default: {DEFAULT_MODE})",
)
@click.option("--port", type=int, default=8000, help="Port for HTTP mode (default: 8000)")
@click.option(
    "--host",
    type=str,
    default=DEFAULT_HTTP_HOST,
    help=(
        "Interface to bind in http/streamable-http mode "
        f"(default: {DEFAULT_HTTP_HOST}, loopback only). Binding to a routable "
        "interface (e.g. 0.0.0.0) additionally requires --allow-non-local-http."
    ),
)
@click.option(
    "--allow-non-local-http",
    is_flag=True,
    default=False,
    help=(
        "Acknowledge exposing the HTTP listener on a non-loopback interface. "
        "Only for isolated, platform-authenticated runtimes such as AWS AgentCore "
        "(which enforces SigV4 at the platform layer). This server performs no "
        "application-layer authentication."
    ),
)
@click.option(
    "--stateful",
    is_flag=True,
    default=False,
    help="Enable stateful mode for multi-turn interactions (only applies to http/streamable-http modes, default: stateless)",
)
@click.option(
    "--repo-location",
    type=str,
    help="Path to local Secure AI Foundations repository (optional)",
    required=False,
)
@click.option(
    "--is-local", is_flag=True, default=False, help="Run in local mode (disables remote features)"
)
def run_cli(
    mode: Transport,
    port: int,
    host: str,
    allow_non_local_http: bool,
    stateful: bool,
    repo_location: str | None,
    is_local: bool,
):
    """Click-based CLI entry point."""
    # Configure logging first
    configure_mdaa_logging("config-server")
    configure_python_logging()

    # Load environment variables
    load_dotenv()

    run_server(
        mode,
        port,
        repo_location,
        is_local,
        stateful,
        host=host,
        allow_non_local_http=allow_non_local_http,
    )


def run_server(
    mode: Transport,
    port: int,
    repo_location: str | None = None,
    is_local: bool = False,
    stateful: bool = False,
    host: str = DEFAULT_HTTP_HOST,
    allow_non_local_http: bool = False,
):
    """Core server initialization and execution logic."""
    # Fail fast, before any initialization, if an HTTP transport would expose an
    # unauthenticated network listener on a non-loopback interface. This server
    # performs no application-layer authentication; its supported posture is
    # stdio (local, in the caller's environment) or HTTP bound to loopback for
    # local development. Exposing a routable interface is only appropriate inside
    # an isolated, platform-authenticated runtime (e.g. AWS AgentCore, which
    # enforces SigV4), and must be acknowledged explicitly.
    # See README.md "Security & Privacy" and DEPLOYMENT.md "Security Considerations".
    if (
        mode in ("http", "streamable-http")
        and host not in LOOPBACK_HOSTS
        and not allow_non_local_http
    ):
        raise SystemExit(
            f"Refusing to start '{mode}' transport bound to non-loopback host "
            f"'{host}': this would expose an unauthenticated network listener. "
            "Run over stdio (default), bind to a loopback host "
            f"({', '.join(sorted(LOOPBACK_HOSTS))}), or, if deploying into an "
            "isolated platform-authenticated runtime such as AWS AgentCore, pass "
            "--allow-non-local-http to acknowledge this."
        )

    # Initialize MCP server
    mcp_config = {
        "name": "Secure AI Foundations MCP",
        "instructions": "MCP server for generating Secure AI Foundations configurations from starter kits.",
        # Mask non-ToolError exception messages from reaching the client.
        # Explicitly-raised ToolErrors (the sanctioned, sanitized error channel
        # used throughout this file) are passed through unmasked regardless.
        "mask_error_details": True,
    }

    mcp = FastMCP(**mcp_config)

    # Get repository location (fetch from GitHub or use local path). A
    # container image can bake the upstream repo in and set MDAA_REPO_LOCATION
    # so the runtime never needs to fetch over the network at startup; honor
    # that env var whenever the caller didn't pass --repo-location explicitly,
    # instead of silently falling through to a GitHub fetch every time.
    if not repo_location:
        repo_location = ServerConfig.from_environment().repo_location

    global _REPO_LOCATION, _INIT_STATE
    _INIT_STATE = ServerInitState()
    try:
        logger.info("Fetching Secure AI Foundations repository...")
        _REPO_LOCATION = get_repository_location(local_path=repo_location)
        _INIT_STATE.repo_location_ok = True
        logger.info(f"Repository location set to: {_REPO_LOCATION}")

        # Initialize knowledge base
        logger.info("Initializing knowledge base...")
        try:
            # Initialize module index first (required by capability mapper)
            # Use smart loading: load from JSON cache if exists, build from repo if not
            module_index = load_or_build_module_index(_REPO_LOCATION)
            _INIT_STATE.module_index_ok = True

            # Initialize schema manager. An empty/missing schema registry is a
            # distinct, loud, actionable failure: config validation and
            # completeness checks cannot work without schemas. We surface it
            # clearly but still let the server start.
            try:
                initialize_schema_manager(_REPO_LOCATION)
                _INIT_STATE.schema_manager_ok = True
            except SchemaRegistryError as e:
                _INIT_STATE.reasons.append(
                    "schemas not loaded (config validation/completeness disabled) "
                    "— provide --repo-location or check GitHub access"
                )
                logger.error("=" * 70)
                logger.error(f"SCHEMA REGISTRY FAILED TO LOAD: {e}")
                logger.error(
                    "No Secure AI Foundations schemas are available. Config validation and completeness "
                    "checks will NOT function. The server will start, but these features "
                    "are broken until schemas load successfully."
                )
                logger.error("=" * 70)

            # Initialize capability mapper (requires module_index)
            load_or_build_capability_mapper(module_index)
            _INIT_STATE.capability_mapper_ok = True

            # Initialize placeholder mapper
            load_or_build_placeholder_mapper(_REPO_LOCATION)
            _INIT_STATE.placeholder_mapper_ok = True

            logger.info("Knowledge base initialized successfully")
        except Exception as e:
            _INIT_STATE.reasons.append(f"knowledge base initialization failed: {e}")
            logger.error("=" * 70)
            logger.error(f"KNOWLEDGE BASE INITIALIZATION FAILED: {e}")
            logger.error(
                "Modules/schemas may be unavailable so config generation and discovery "
                "tools will not work. Likely fix: provide a valid --repo-location pointing "
                "to a local Secure AI Foundations checkout, or ensure GitHub is reachable so the repo can be "
                "fetched. Affected tools will report 'server not fully initialized' until "
                "this is resolved."
            )
            logger.error("=" * 70)

    except GitHubAPIError as e:
        _INIT_STATE.reasons.append(
            "repository unavailable (GitHub fetch failed) — provide --repo-location "
            "or ensure GitHub is accessible"
        )
        logger.error("=" * 70)
        logger.error(f"REPOSITORY UNAVAILABLE: failed to get repository location: {e}")
        logger.error(
            "The server will start, but every tool that needs the Secure AI Foundations repo or schemas "
            "will return 'server not fully initialized'. Likely fix: pass --repo-location "
            "with a local Secure AI Foundations checkout, or restore GitHub access, then restart."
        )
        logger.error("=" * 70)
        _REPO_LOCATION = None

    if _INIT_STATE.degraded:
        logger.error(
            f"Server starting in DEGRADED state; affected tools will refuse to run. "
            f"Reasons: {'; '.join(_INIT_STATE.reasons) or 'unknown initialization failure'}"
        )

    # Register prompts and tools
    load_prompts(mcp)
    load_tools(mcp)

    # Run server
    logger.info(f"Starting MCP server in {mode} mode")
    if mode in ["http", "streamable-http"]:
        logger.info(f"Server listening on http://{host}:{port}")
        if host not in LOOPBACK_HOSTS:
            logger.warning(
                f"HTTP transport is bound to non-loopback host '{host}'. This "
                "server performs no application-layer authentication; ensure the "
                "runtime enforces authentication (e.g. AWS AgentCore SigV4) and "
                "network isolation in front of it."
            )
        mcp.run(
            transport=mode,
            host=host,
            port=port,
            stateless_http=not stateful,
            middleware=[
                get_rebinding_protection_middleware(
                    loopback_hosts=LOOPBACK_HOSTS,
                    port=port,
                    allow_non_local_http=allow_non_local_http,
                ),
                get_rate_limit_middleware(),
                get_security_headers_middleware(),
            ],
            uvicorn_config={
                "timeout_keep_alive": HTTP_TIMEOUT_KEEP_ALIVE,
                "limit_concurrency": HTTP_LIMIT_CONCURRENCY,
                "limit_max_requests": HTTP_LIMIT_MAX_REQUESTS,
                "h11_max_incomplete_event_size": HTTP_H11_MAX_INCOMPLETE_EVENT_SIZE,
            },
        )
    else:
        mcp.run(transport=mode, show_banner=False)


if __name__ == "__main__":
    main()
