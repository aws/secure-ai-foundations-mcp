# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Placeholder Examples and Recommendations

This module provides example values and recommendations for placeholders
instead of auto-generating them. Users should provide actual values.
"""

import ipaddress
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from loguru import logger

from app.utils.config import is_valid_organization_name
from app.utils.yaml_placeholders import contains_control_chars


class PlaceholderType(Enum):
    """Types of placeholders that can be detected"""

    BUCKET = "bucket"
    ROLE = "role"
    ARN = "arn"
    VPC = "vpc"
    SUBNET = "subnet"
    SECURITY_GROUP = "security_group"
    KMS = "kms"
    ACCOUNT = "account"
    REGION = "region"
    SSO = "sso"
    EMAIL = "email"
    CIDR = "cidr"
    TEAM_NAME = "team_name"
    MODEL = "model"
    SECRET = "secret"  # pragma: allowlist secret
    GENERIC = "generic"


@dataclass
class Placeholder:
    """Represents a detected placeholder in configuration"""

    name: str
    placeholder_type: PlaceholderType
    original_text: str
    file_path: Path | None = None
    line_number: int | None = None


@dataclass
class PlaceholderRecommendation:
    """Recommendation for a placeholder value"""

    placeholder_text: str
    parameter_name: str
    placeholder_type: str
    description: str
    example_value: str
    format_rules: list[str]
    required: bool = True


class PlaceholderExampleProvider:
    """
    Provides example values and recommendations for placeholders.

    This class helps users understand what values they need to provide
    by showing examples and explaining format requirements.
    """

    def __init__(self, organization: str = "my-org", environment: str = "dev"):
        """
        Initialize the example provider

        Args:
            organization: Example organization name
            environment: Example environment name
        """
        self.organization = organization
        self.environment = environment

    def get_recommendation(self, placeholder: Placeholder) -> PlaceholderRecommendation:
        """
        Get a recommendation for a placeholder

        Args:
            placeholder: Placeholder to get recommendation for

        Returns:
            PlaceholderRecommendation with example and guidance
        """
        ptype = placeholder.placeholder_type

        if ptype == PlaceholderType.BUCKET:
            return self._bucket_recommendation(placeholder)
        elif ptype == PlaceholderType.ROLE:
            return self._role_recommendation(placeholder)
        elif ptype == PlaceholderType.ARN:
            return self._arn_recommendation(placeholder)
        elif ptype == PlaceholderType.VPC:
            return self._vpc_recommendation(placeholder)
        elif ptype == PlaceholderType.SUBNET:
            return self._subnet_recommendation(placeholder)
        elif ptype == PlaceholderType.TEAM_NAME:
            return self._team_recommendation(placeholder)
        elif ptype == PlaceholderType.MODEL:
            return self._model_recommendation(placeholder)
        elif ptype == PlaceholderType.SECRET:
            return self._secret_recommendation(placeholder)
        else:
            return self._generic_recommendation(placeholder)

    def _bucket_recommendation(self, placeholder: Placeholder) -> PlaceholderRecommendation:
        """Recommendation for S3 bucket names"""
        return PlaceholderRecommendation(
            placeholder_text=placeholder.original_text,
            parameter_name=placeholder.name,
            placeholder_type="S3 Bucket",
            description="S3 bucket name for data storage",
            example_value=f"{self.organization}-{self.environment}-data",
            format_rules=[
                "Must be globally unique across all AWS accounts",
                "3-63 characters long",
                "Lowercase letters, numbers, hyphens, and periods only",
                "Must start and end with letter or number",
                "Recommended format: {org}-{env}-{purpose}",
            ],
        )

    def _role_recommendation(self, placeholder: Placeholder) -> PlaceholderRecommendation:
        """Recommendation for IAM role names"""
        return PlaceholderRecommendation(
            placeholder_text=placeholder.original_text,
            parameter_name=placeholder.name,
            placeholder_type="IAM Role",
            description="IAM role name for AWS permissions",
            example_value=f"{self.organization.title()}{self.environment.title()}ExecutionRole",
            format_rules=[
                "Up to 64 characters",
                "Alphanumeric and +=,.@_- characters allowed",
                "Recommended format: {Org}{Env}{Purpose}Role (PascalCase)",
            ],
        )

    def _arn_recommendation(self, placeholder: Placeholder) -> PlaceholderRecommendation:
        """Recommendation for ARNs"""
        name_lower = placeholder.name.lower()

        if "s3" in name_lower or "bucket" in name_lower:
            example = f"arn:aws:s3:::{self.organization}-{self.environment}-data"
            desc = "ARN for S3 bucket"
        elif "role" in name_lower or "iam" in name_lower:
            example = f"arn:aws:iam::123456789012:role/{self.organization}-{self.environment}-role"
            desc = "ARN for IAM role"
        else:
            example = "arn:aws:service:region:account-id:resource"
            desc = "Amazon Resource Name (ARN)"

        return PlaceholderRecommendation(
            placeholder_text=placeholder.original_text,
            parameter_name=placeholder.name,
            placeholder_type="ARN",
            description=desc,
            example_value=example,
            format_rules=[
                "Format: arn:aws:{service}:{region}:{account}:{resource}",
                "S3 ARNs don't include region or account",
                "IAM ARNs don't include region",
            ],
        )

    def _vpc_recommendation(self, placeholder: Placeholder) -> PlaceholderRecommendation:
        """Recommendation for VPC IDs"""
        return PlaceholderRecommendation(
            placeholder_text=placeholder.original_text,
            parameter_name=placeholder.name,
            placeholder_type="VPC ID",
            description="VPC ID where resources will be deployed",
            example_value="vpc-0123456789abcdef0",
            format_rules=[
                "Format: vpc-{17 hexadecimal characters}",
                "Must be an existing VPC in your AWS account",
                "Find in AWS Console → VPC → Your VPCs",
            ],
        )

    def _subnet_recommendation(self, placeholder: Placeholder) -> PlaceholderRecommendation:
        """Recommendation for Subnet IDs"""
        return PlaceholderRecommendation(
            placeholder_text=placeholder.original_text,
            parameter_name=placeholder.name,
            placeholder_type="Subnet ID",
            description="Subnet ID for resource deployment",
            example_value="subnet-0123456789abcdef0",
            format_rules=[
                "Format: subnet-{17 hexadecimal characters}",
                "Must be an existing subnet in your VPC",
                "Find in AWS Console → VPC → Subnets",
                "For multi-AZ deployments, use subnets in different availability zones",
            ],
        )

    def _team_recommendation(self, placeholder: Placeholder) -> PlaceholderRecommendation:
        """Recommendation for team names"""
        return PlaceholderRecommendation(
            placeholder_text=placeholder.original_text,
            parameter_name=placeholder.name,
            placeholder_type="Team Name",
            description="Name of the team or group",
            example_value=f"{self.organization}-data-team",
            format_rules=[
                "Lowercase with hyphens recommended",
                "Should be descriptive of the team's purpose",
                "Example formats: {org}-{purpose}-team, {dept}-{function}",
            ],
        )

    def _model_recommendation(self, placeholder: Placeholder) -> PlaceholderRecommendation:
        """Recommendation for model IDs"""
        name_lower = placeholder.name.lower()

        if "embedding" in name_lower:
            example = "amazon.titan-embed-text-v2:0"
            desc = "Bedrock embedding model for vector representations"
        elif "parsing" in name_lower:
            example = "anthropic.claude-3-5-sonnet-20240620-v1:0"
            desc = "Bedrock model for parsing and understanding text"
        else:
            example = "anthropic.claude-3-5-sonnet-20240620-v1:0"
            desc = "Bedrock LLM model ID"

        return PlaceholderRecommendation(
            placeholder_text=placeholder.original_text,
            parameter_name=placeholder.name,
            placeholder_type="Model ID",
            description=desc,
            example_value=example,
            format_rules=[
                "Format: {provider}.{model-name}:{version}",
                "Common providers: anthropic, amazon, meta, cohere",
                "Find available models in AWS Console → Bedrock → Model access",
                "Ensure model is enabled in your AWS account",
            ],
        )

    def _secret_recommendation(self, placeholder: Placeholder) -> PlaceholderRecommendation:
        """Recommendation for secrets"""
        return PlaceholderRecommendation(
            placeholder_text=placeholder.original_text,
            parameter_name=placeholder.name,
            placeholder_type="Secret",
            description="Secure secret value (password, API key, token)",
            example_value="<generate-secure-random-value>",
            format_rules=[
                "Use a strong, randomly generated value",
                "Minimum 32 characters recommended",
                "Include uppercase, lowercase, numbers, and special characters",
                "Never commit secrets to version control",
                "Consider using AWS Secrets Manager",
            ],
        )

    def _generic_recommendation(self, placeholder: Placeholder) -> PlaceholderRecommendation:
        """Recommendation for generic placeholders"""
        return PlaceholderRecommendation(
            placeholder_text=placeholder.original_text,
            parameter_name=placeholder.name,
            placeholder_type="Value",
            description=f"Value for {placeholder.name.replace('_', ' ')}",
            example_value=f"{self.organization}-{placeholder.name.lower().replace('_', '-')}",
            format_rules=[
                "Provide a value appropriate for this configuration",
                "Follow AWS naming conventions if applicable",
            ],
        )

    def get_all_recommendations(
        self, placeholders: list[Placeholder]
    ) -> list[PlaceholderRecommendation]:
        """
        Get recommendations for all placeholders

        Args:
            placeholders: List of placeholders

        Returns:
            List of recommendations
        """
        return [self.get_recommendation(p) for p in placeholders]

    def format_recommendation_for_user(self, recommendation: PlaceholderRecommendation) -> str:
        """
        Format a recommendation as a user-friendly string

        Args:
            recommendation: Recommendation to format

        Returns:
            Formatted string
        """
        lines = [
            f"📝 {recommendation.placeholder_text}",
            f"   Type: {recommendation.placeholder_type}",
            f"   Description: {recommendation.description}",
            f"   Example: {recommendation.example_value}",
            "",
            "   Format Requirements:",
        ]

        for rule in recommendation.format_rules:
            lines.append(f"   • {rule}")

        return "\n".join(lines)

    def format_all_recommendations(self, recommendations: list[PlaceholderRecommendation]) -> str:
        """
        Format all recommendations as a user-friendly guide

        Args:
            recommendations: List of recommendations

        Returns:
            Formatted guide string
        """
        lines = [
            "=" * 70,
            "PLACEHOLDER VALUES REQUIRED",
            "=" * 70,
            "",
            "The following placeholders need values. Please provide them when",
            "calling the configuration generation tool.",
            "",
        ]

        for i, rec in enumerate(recommendations, 1):
            lines.append(f"{i}. {self.format_recommendation_for_user(rec)}")
            lines.append("")

        lines.extend(
            [
                "=" * 70,
                "HOW TO PROVIDE VALUES",
                "=" * 70,
                "",
                "When calling generate_config, provide values like this:",
                "",
                "generate_config(",
                "    organization='my-org',",
                "    starter_kit_name='Basic Datalake',",
                "    environment='dev',",
            ]
        )

        for rec in recommendations[:3]:  # Show first 3 as examples
            param = rec.parameter_name.lower()
            example = rec.example_value
            lines.append(f"    {param}='{example}',")

        if len(recommendations) > 3:
            lines.append("    # ... and other parameters")

        lines.extend(
            [
                ")",
                "",
            ]
        )

        return "\n".join(lines)


def get_placeholder_recommendations(
    placeholders: list[Placeholder], organization: str = "my-org", environment: str = "dev"
) -> list[PlaceholderRecommendation]:
    """
    Get recommendations for a list of placeholders

    Args:
        placeholders: List of placeholders
        organization: Example organization name
        environment: Example environment name

    Returns:
        List of recommendations
    """
    provider = PlaceholderExampleProvider(organization, environment)
    return provider.get_all_recommendations(placeholders)


class PlaceholderDetector:
    """
    Detects placeholders in configuration files and categorizes them by type.

    Supports multiple placeholder formats:
    - ${VARIABLE_NAME} - Standard format
    - <variable name> - Angle bracket format
    - <variable-name> - Angle bracket with hyphens
    """

    # Pattern to match ${VARIABLE_NAME} format
    DOLLAR_BRACE_PATTERN = re.compile(r"\$\{([A-Z_][A-Z0-9_]*)\}")

    # Pattern to match <variable name> or <variable-name> format
    ANGLE_BRACKET_PATTERN = re.compile(r"<([^>]+)>")

    # Keywords for categorizing placeholders
    BUCKET_KEYWORDS = ["bucket", "data", "storage", "s3"]
    ROLE_KEYWORDS = ["role", "execution", "iam"]
    ARN_KEYWORDS = ["arn", "resource"]
    VPC_KEYWORDS = ["vpc"]
    SUBNET_KEYWORDS = ["subnet"]
    SECURITY_GROUP_KEYWORDS = ["securitygroup", "security_group", "security"]
    KMS_KEYWORDS = ["kms"]
    ACCOUNT_KEYWORDS = ["account"]
    REGION_KEYWORDS = ["region"]
    SSO_KEYWORDS = [
        "sso",
        "identity_store",
        "identitystore",
        "identity_center",
        "permission_set",
        "permissionset",
    ]
    EMAIL_KEYWORDS = ["email", "notification"]
    CIDR_KEYWORDS = ["cidr"]
    TEAM_KEYWORDS = ["team", "group"]
    MODEL_KEYWORDS = ["model", "llm", "embedding", "parsing", "bedrock"]
    SECRET_KEYWORDS = ["secret", "password", "token", "apikey", "api_key"]

    def __init__(self):
        """Initialize the placeholder detector"""
        self.detected_placeholders: list[Placeholder] = []

    def detect_in_content(self, content: str) -> list[Placeholder]:
        """Detect placeholders in a string content."""
        placeholders = []

        # Detect ${VARIABLE} format
        for match in self.DOLLAR_BRACE_PATTERN.finditer(content):
            placeholder_name = match.group(1)
            placeholder_type = self._categorize_placeholder(placeholder_name)

            placeholders.append(
                Placeholder(
                    name=placeholder_name,
                    placeholder_type=placeholder_type,
                    original_text=match.group(0),
                )
            )

        # Detect <variable> format
        for match in self.ANGLE_BRACKET_PATTERN.finditer(content):
            placeholder_name = match.group(1).strip()

            # Skip if it looks like HTML/XML tag
            if self._is_html_tag(placeholder_name):
                continue

            # Normalize the name
            normalized_name = placeholder_name.replace(" ", "_").replace("-", "_").upper()
            placeholder_type = self._categorize_placeholder(normalized_name)

            placeholders.append(
                Placeholder(
                    name=normalized_name,
                    placeholder_type=placeholder_type,
                    original_text=match.group(0),
                )
            )

        return placeholders

    def _categorize_placeholder(self, name: str) -> PlaceholderType:
        """Categorize a placeholder by its name."""
        name_lower = name.lower()

        # NOTE: ordering matters. More specific external-resource categories are
        # checked before the broader/derived ones (e.g. KMS before ARN/SECRET,
        # SECURITY_GROUP before TEAM_NAME which also matches "group").
        if any(keyword in name_lower for keyword in self.BUCKET_KEYWORDS):
            return PlaceholderType.BUCKET
        if any(keyword in name_lower for keyword in self.ROLE_KEYWORDS):
            return PlaceholderType.ROLE
        if any(keyword in name_lower for keyword in self.KMS_KEYWORDS):
            return PlaceholderType.KMS
        if any(keyword in name_lower for keyword in self.SECURITY_GROUP_KEYWORDS):
            return PlaceholderType.SECURITY_GROUP
        if any(keyword in name_lower for keyword in self.VPC_KEYWORDS):
            return PlaceholderType.VPC
        if any(keyword in name_lower for keyword in self.SUBNET_KEYWORDS):
            return PlaceholderType.SUBNET
        if any(keyword in name_lower for keyword in self.CIDR_KEYWORDS):
            return PlaceholderType.CIDR
        if any(keyword in name_lower for keyword in self.ACCOUNT_KEYWORDS):
            return PlaceholderType.ACCOUNT
        if any(keyword in name_lower for keyword in self.REGION_KEYWORDS):
            return PlaceholderType.REGION
        if any(keyword in name_lower for keyword in self.SSO_KEYWORDS):
            return PlaceholderType.SSO
        if any(keyword in name_lower for keyword in self.EMAIL_KEYWORDS):
            return PlaceholderType.EMAIL
        if any(keyword in name_lower for keyword in self.ARN_KEYWORDS):
            return PlaceholderType.ARN
        if any(keyword in name_lower for keyword in self.TEAM_KEYWORDS):
            return PlaceholderType.TEAM_NAME
        if any(keyword in name_lower for keyword in self.MODEL_KEYWORDS):
            return PlaceholderType.MODEL
        if any(keyword in name_lower for keyword in self.SECRET_KEYWORDS):
            return PlaceholderType.SECRET

        return PlaceholderType.GENERIC

    def _is_html_tag(self, text: str) -> bool:
        """Check if text looks like an HTML/XML tag."""
        html_tags = ["br", "hr", "img", "input", "meta", "link"]
        return text.lower() in html_tags or text.startswith("/")

    def detect_in_file(self, file_path: Path) -> list[Placeholder]:
        """
        Detect placeholders in a file

        Args:
            file_path: Path to the file to scan

        Returns:
            List of detected placeholders with file location information
        """
        try:
            with open(file_path, encoding="utf-8") as f:
                content = f.read()

            placeholders = self.detect_in_content(content)

            # Add file path information to each placeholder
            for placeholder in placeholders:
                placeholder.file_path = file_path

            return placeholders
        except Exception:
            # Return empty list if file cannot be read
            return []

    def scan_directory(self, directory: Path, pattern: str = "*.yaml") -> list[Placeholder]:
        """
        Scan a directory for placeholders in matching files

        Args:
            directory: Directory to scan
            pattern: File pattern to match (default: *.yaml)

        Returns:
            List of all detected placeholders across all files
        """
        all_placeholders = []

        for file_path in directory.rglob(pattern):
            if file_path.is_file():
                placeholders = self.detect_in_file(file_path)
                all_placeholders.extend(placeholders)

        return all_placeholders


# per-parameter format for user-supplied (custom) placeholder values.
# Each placeholder category is validated against its OWN format before it is
# substituted, so a value valid for one parameter (e.g. a free-form string)
# cannot be smuggled into another (e.g. a VPC id or ARN).
_ID_SUFFIX = r"[0-9a-f]{8}(?:[0-9a-f]{9})?"
_CUSTOM_VALUE_PATTERNS: dict[PlaceholderType, tuple[re.Pattern[str], str]] = {
    PlaceholderType.VPC: (re.compile(rf"^vpc-{_ID_SUFFIX}$"), "a VPC id like 'vpc-0abc1234'"),
    PlaceholderType.SUBNET: (
        re.compile(rf"^subnet-{_ID_SUFFIX}(?:,\s*subnet-{_ID_SUFFIX})*$"),
        "subnet id(s) like 'subnet-0abc1234' (comma-separated)",
    ),
    PlaceholderType.SECURITY_GROUP: (
        re.compile(rf"^sg-{_ID_SUFFIX}$"),
        "a security group id like 'sg-0abc1234'",
    ),
    PlaceholderType.ACCOUNT: (re.compile(r"^\d{12}$"), "a 12-digit AWS account id"),
    PlaceholderType.REGION: (
        re.compile(r"^[a-z]{2}(?:-[a-z]+){1,2}-\d+$"),
        "an AWS region like 'us-east-1'",
    ),
    PlaceholderType.EMAIL: (
        re.compile(r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$"),
        "an email address",
    ),
    PlaceholderType.ARN: (
        re.compile(r"^arn:aws[a-z-]*:[a-z0-9-]+:[a-z0-9-]*:\d{0,12}:[A-Za-z0-9_/:.*+=,@-]+$"),
        "an ARN like 'arn:aws:service:region:account:resource'",
    ),
    PlaceholderType.KMS: (
        re.compile(
            r"^(?:[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}|mrk-[0-9a-f]{32}|alias/[A-Za-z0-9/_-]{1,250}"
            r"|arn:aws[a-z-]*:kms:[a-z0-9-]+:\d{12}:(?:key|alias)/[A-Za-z0-9/_-]+)$"
        ),
        "a KMS key id, alias, or KMS ARN",
    ),
    PlaceholderType.BUCKET: (
        re.compile(r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$"),
        "an S3 bucket name (3-63 chars, lowercase letters, digits, '.' and '-')",
    ),
    PlaceholderType.ROLE: (
        re.compile(r"^[A-Za-z0-9+=,.@_-]{1,64}$"),
        "an IAM role name (max 64 chars)",
    ),
    PlaceholderType.TEAM_NAME: (
        re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$"),
        "a team name (letters, digits, '-' and '_')",
    ),
    PlaceholderType.MODEL: (
        re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,255}$"),
        "a model id like 'anthropic.claude-3-sonnet-20240229-v1:0'",
    ),
}
_GENERIC_VALUE_MAX_LENGTH = 1024


def validate_custom_value(placeholder: "Placeholder", value: Any) -> str:
    """Validate a user-supplied value against the format of its own parameter.

    Rejects non-scalar values, control/line-break characters, and anything not
    matching the placeholder category's format. Returns the value as ``str``.

    Raises:
        ValueError: with a message naming the parameter (never echoing the value).
    """
    name = placeholder.name
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValueError(f"Custom value for placeholder '{name}' must be a string or number.")
    text = str(value)
    if contains_control_chars(text):
        raise ValueError(
            f"Custom value for placeholder '{name}' contains a control or line-break "
            "character (newline, carriage return, null, ...), which could inject "
            "unintended YAML keys; rejecting it."
        )
    if not text.strip() or len(text) > _GENERIC_VALUE_MAX_LENGTH:
        raise ValueError(
            f"Custom value for placeholder '{name}' must be non-empty and at most "
            f"{_GENERIC_VALUE_MAX_LENGTH} characters."
        )
    ptype = placeholder.placeholder_type
    if ptype == PlaceholderType.CIDR:
        try:
            ipaddress.ip_network(text, strict=False)
        except ValueError:
            raise ValueError(
                f"Custom value for placeholder '{name}' is not a valid CIDR range."
            ) from None
        return text
    rule = _CUSTOM_VALUE_PATTERNS.get(ptype)
    if rule is not None and not rule[0].match(text):
        raise ValueError(
            f"Custom value for placeholder '{name}' is not in the expected format: {rule[1]}."
        )
    return text


class PlaceholderResolver:
    """
    Resolves placeholders in configuration files with deterministic values

    This class generates values for placeholders based on:
    - Organization and environment context
    - AWS naming conventions
    - Placeholder type (bucket, role, ARN, etc.)
    - User-provided custom values
    """

    # Placeholder categories that represent REAL, external AWS resources or
    # identifiers the user must supply. We never fabricate values for these -
    # a well-formatted but non-existent value (e.g. vpc-0123456789abcdef0) would
    # pass token validation yet fail at deploy time. Instead we leave the token
    # in place and surface it as a required user input.
    #
    # Categories intentionally EXCLUDED (they are legitimately derived from the
    # org/environment naming convention): BUCKET, ROLE, TEAM_NAME, GENERIC and
    # S3/IAM ARNs (see _requires_user_input for the ARN special-case).
    REQUIRED_INFRA_TYPES: frozenset[PlaceholderType] = frozenset(
        {
            PlaceholderType.VPC,
            PlaceholderType.SUBNET,
            PlaceholderType.SECURITY_GROUP,
            PlaceholderType.KMS,
            PlaceholderType.ACCOUNT,
            PlaceholderType.REGION,
            PlaceholderType.SSO,
            PlaceholderType.EMAIL,
            PlaceholderType.CIDR,
            PlaceholderType.MODEL,
            PlaceholderType.SECRET,
        }
    )

    # self.region / self.account_id / self.organization / self.environment are
    # all interpolated directly into fabricated ARN strings (see
    # _generate_arn / _generate_role_name). All four arrive from untrusted MCP
    # tool parameters with no upstream @pattern constraint, so a value
    # containing ARN-significant characters (':' '/' '*') could inject extra
    # ARN segments or reshape the resource the ARN points at (CWE-20/CWE-74).
    # Validate against the real AWS/naming formats up front and reject
    # anything else.
    _VALID_REGION_PATTERN = re.compile(r"^[a-z]{2}(?:-[a-z]+){1,2}-\d+$")
    _VALID_ACCOUNT_ID_PATTERN = re.compile(r"^\d{12}$")
    _VALID_ENVIRONMENT_PATTERN = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")
    _ENVIRONMENT_MAX_LENGTH = 32

    def __init__(
        self,
        organization: str,
        environment: str = "dev",
        region: str = "default",
        account_id: str | None = None,
    ):
        """
        Initialize the placeholder resolver

        Args:
            organization: Organization name (used in resource naming)
            environment: Environment name (dev, staging, prod, etc.)
            region: AWS region (``default`` means "use the environment default",
                which is valid Secure AI Foundations and is left as-is)
            account_id: AWS account ID (for ARN construction). When not provided
                (None / empty / ``default``), ARNs that require a real account are
                reported as required user inputs instead of being fabricated.

        Raises:
            ValueError: If ``organization``, ``environment``, ``region``, or
                ``account_id`` does not match the expected format.
        """
        self.organization = self._validate_organization(organization)
        self.environment = self._validate_environment(environment)
        self.region = self._validate_region(region)
        self.account_id = self._validate_account_id(account_id)
        self.detector = PlaceholderDetector()

    @staticmethod
    def _validate_organization(organization: str) -> str:
        """Reject an organization value that isn't a safe naming identifier."""
        if not is_valid_organization_name(organization):
            raise ValueError(
                f"Invalid organization name '{organization}'. Expected lowercase "
                "letters, numbers, and hyphens only (max 20 chars), starting with "
                "a letter."
            )
        return organization

    @classmethod
    def _validate_environment(cls, environment: str) -> str:
        """Reject an environment value that isn't a safe naming identifier."""
        if (
            not environment
            or len(environment) > cls._ENVIRONMENT_MAX_LENGTH
            or not cls._VALID_ENVIRONMENT_PATTERN.match(environment)
        ):
            raise ValueError(
                f"Invalid environment name '{environment}'. Expected lowercase "
                f"letters, numbers, and hyphens only (max {cls._ENVIRONMENT_MAX_LENGTH} "
                "chars), starting with a letter."
            )
        return environment

    @classmethod
    def _validate_region(cls, region: str) -> str:
        """Reject a region value that isn't ``default`` or a real AWS region."""
        if not region or region == "default":
            return region
        if not cls._VALID_REGION_PATTERN.match(region):
            raise ValueError(
                f"Invalid AWS region '{region}'. Expected a real AWS region "
                "(e.g. 'us-east-1') or 'default'."
            )
        return region

    @classmethod
    def _validate_account_id(cls, account_id: str | None) -> str | None:
        """Reject an account_id value that isn't ``default``/empty or 12 digits."""
        if not account_id or account_id == "default":
            return account_id
        if not cls._VALID_ACCOUNT_ID_PATTERN.match(account_id):
            raise ValueError(
                f"Invalid AWS account ID '{account_id}'. Expected a 12-digit "
                "account number or 'default'."
            )
        return account_id

    def _has_real_account(self) -> bool:
        """Return True if a concrete AWS account id was supplied."""
        return bool(self.account_id) and self.account_id not in ("default", "")

    @staticmethod
    def _normalize_key(key: str) -> str:
        """Normalize a key for case/format-insensitive matching."""
        return re.sub(r"[^a-z0-9]", "", key.lower())

    def _match_custom_value(
        self, placeholder: Placeholder, custom_values: dict[Any, Any] | None
    ) -> str | None:
        """
        Look up a user-provided value for a placeholder.

        Matches on the exact placeholder name first, then falls back to a
        normalized comparison so that user keys like ``vpc_id`` match a
        ``${VPCID}`` placeholder.
        """
        if not custom_values:
            return None
        if placeholder.name in custom_values:
            return custom_values[placeholder.name]
        target = self._normalize_key(placeholder.name)
        for key, value in custom_values.items():
            if self._normalize_key(str(key)) == target:
                return value
        return None

    def _requires_user_input(self, placeholder: Placeholder) -> bool:
        """
        Determine whether a placeholder must be supplied by the user.

        Returns True for external AWS resource identifiers that cannot be
        derived from org/environment naming and must actually exist.
        """
        ptype = placeholder.placeholder_type
        if ptype in self.REQUIRED_INFRA_TYPES:
            return True
        if ptype == PlaceholderType.ARN:
            name_lower = placeholder.name.lower()
            # S3 ARNs are derived from bucket names and need no account id.
            if "s3" in name_lower or "bucket" in name_lower:
                return False
            # All other ARNs embed an account id; require a real one.
            return not self._has_real_account()
        return False

    def _required_input_description(self, placeholder: Placeholder) -> str:
        """Human-friendly hint describing what the user needs to provide."""
        hints = {
            PlaceholderType.VPC: "Existing VPC ID (e.g. vpc-0abc...)",
            PlaceholderType.SUBNET: "Existing subnet ID(s) (e.g. subnet-0abc...)",
            PlaceholderType.SECURITY_GROUP: "Existing security group ID (e.g. sg-0abc...)",
            PlaceholderType.KMS: "KMS key ARN or id for an existing key",
            PlaceholderType.ACCOUNT: "AWS account id (12-digit)",
            PlaceholderType.REGION: "AWS region (e.g. us-east-1)",
            PlaceholderType.SSO: "SSO / IAM Identity Center identifier",
            PlaceholderType.EMAIL: "Notification email address",
            PlaceholderType.CIDR: "CIDR range (e.g. 10.0.0.0/16)",
            PlaceholderType.MODEL: "Bedrock/LLM model id enabled in your account",
            PlaceholderType.SECRET: "Secret value or Secrets Manager ARN",  # pragma: allowlist secret
            PlaceholderType.ARN: "ARN of an existing resource (requires real account id)",
        }
        return hints.get(placeholder.placeholder_type, "Real value required")

    def generate_value(
        self, placeholder: Placeholder, custom_values: dict[Any, Any] | None = None
    ) -> str:
        """
        Generate a value for a placeholder

        Args:
            placeholder: Placeholder to generate value for
            custom_values: Optional dictionary of custom values (key: placeholder name)

        Returns:
            Generated value string
        """
        # Check if a user-provided value is available (exact or normalized match)
        custom = self._match_custom_value(placeholder, custom_values)
        if custom is not None:
            # this value is substituted into YAML text, so it
            # must be validated against ITS OWN parameter's format and must not
            # contain control/line-break characters that could add or override
            # YAML keys. Callers treat a raised error as a reportable
            # per-file failure, not a crash.
            return validate_custom_value(placeholder, custom)

        # External AWS resources / identifiers must be user-supplied. We do NOT
        # fabricate well-formatted-but-fake values here; instead we leave the
        # original token in place so it is surfaced as a required user input.
        if self._requires_user_input(placeholder):
            logger.debug(
                f"Leaving placeholder {placeholder.original_text} unresolved "
                f"(requires real user-provided value; type: {placeholder.placeholder_type.value})"
            )
            return placeholder.original_text

        # Generate DERIVED values from org/environment naming conventions
        ptype = placeholder.placeholder_type

        if ptype == PlaceholderType.BUCKET:
            return self._generate_bucket_name(placeholder)
        elif ptype == PlaceholderType.ROLE:
            return self._generate_role_name(placeholder)
        elif ptype == PlaceholderType.ARN:
            return self._generate_arn(placeholder)
        elif ptype == PlaceholderType.TEAM_NAME:
            return self._generate_team_name(placeholder)
        else:
            return self._generate_generic_value(placeholder)

    def _generate_bucket_name(self, placeholder: Placeholder) -> str:
        """
        Generate deterministic S3 bucket name

        Format: {organization}-{environment}-{purpose}

        Args:
            placeholder: Placeholder object

        Returns:
            S3 bucket name
        """
        # Extract purpose from placeholder name
        name_lower = placeholder.name.lower()

        # Common bucket purposes
        if "data" in name_lower:
            purpose = "data"
        elif "log" in name_lower:
            purpose = "logs"
        elif "artifact" in name_lower:
            purpose = "artifacts"
        elif "backup" in name_lower:
            purpose = "backup"
        elif "raw" in name_lower:
            purpose = "raw"
        elif "processed" in name_lower:
            purpose = "processed"
        elif "curated" in name_lower:
            purpose = "curated"
        else:
            # Use sanitized placeholder name
            purpose = name_lower.replace("_bucket", "").replace("_name", "").replace("_", "-")

        # Ensure bucket name meets AWS requirements
        bucket_name = f"{self.organization}-{self.environment}-{purpose}"
        bucket_name = bucket_name.lower()
        bucket_name = bucket_name.replace("_", "-")

        # Truncate if too long (max 63 chars)
        if len(bucket_name) > 63:
            bucket_name = bucket_name[:63]

        return bucket_name

    def _generate_role_name(self, placeholder: Placeholder) -> str:
        """
        Generate deterministic IAM role name

        Format: {Org}{Env}{Purpose}Role (PascalCase)

        Args:
            placeholder: Placeholder object

        Returns:
            IAM role name
        """
        # Extract purpose from placeholder name
        name_lower = placeholder.name.lower()

        # Common role purposes
        if "execution" in name_lower:
            purpose = "Execution"
        elif "lambda" in name_lower:
            purpose = "Lambda"
        elif "glue" in name_lower:
            purpose = "Glue"
        elif "bedrock" in name_lower:
            purpose = "Bedrock"
        elif "sagemaker" in name_lower:
            purpose = "SageMaker"
        elif "admin" in name_lower:
            purpose = "Admin"
        else:
            # Use title case of placeholder name
            purpose = (
                placeholder.name.replace("_ROLE", "").replace("_", " ").title().replace(" ", "")
            )

        # Build role name in PascalCase
        org_pascal = self.organization.replace("-", " ").title().replace(" ", "")
        env_pascal = self.environment.title()

        role_name = f"{org_pascal}{env_pascal}{purpose}Role"

        # Truncate if too long (max 64 chars)
        if len(role_name) > 64:
            role_name = role_name[:64]

        return role_name

    def _generate_arn(self, placeholder: Placeholder) -> str:
        """
        Construct ARN based on context

        Format: arn:aws:{service}:{region}:{account}:{resource}

        Args:
            placeholder: Placeholder object

        Returns:
            ARN string
        """
        name_lower = placeholder.name.lower()

        # Determine service and resource from placeholder name
        if "s3" in name_lower or "bucket" in name_lower:
            # S3 ARNs don't include region or account
            bucket_name = self._generate_bucket_name(placeholder)
            return f"arn:aws:s3:::{bucket_name}"

        elif "role" in name_lower or "iam" in name_lower:
            # IAM ARNs don't include region
            role_name = self._generate_role_name(placeholder)
            return f"arn:aws:iam::{self.account_id}:role/{role_name}"

        elif "lambda" in name_lower:
            function_name = f"{self.organization}-{self.environment}-function"
            return f"arn:aws:lambda:{self.region}:{self.account_id}:function:{function_name}"

        elif "glue" in name_lower:
            resource_name = f"{self.organization}-{self.environment}-glue"
            return f"arn:aws:glue:{self.region}:{self.account_id}:catalog"

        else:
            # Generic ARN. placeholder.name comes from placeholder detection
            # over config content, not a validated identifier, so strip
            # anything outside a safe allowlist before interpolating it into
            # the resource portion of the ARN — otherwise a name containing
            # ':' '/' '*' could inject extra ARN segments or a wildcard
            # (CWE-20/CWE-74).
            resource_name = re.sub(r"[^a-z0-9-]", "", placeholder.name.lower().replace("_", "-"))
            return f"arn:aws:service:{self.region}:{self.account_id}:resource/{resource_name}"

    def _generate_team_name(self, placeholder: Placeholder) -> str:
        """
        Generate team name

        Format: {organization}-{purpose}-team

        Args:
            placeholder: Placeholder object

        Returns:
            Team name
        """
        name_lower = placeholder.name.lower()

        if "datascience" in name_lower or "ds" in name_lower:
            purpose = "datascience"
        elif "data" in name_lower:
            purpose = "data"
        elif "ml" in name_lower or "machine" in name_lower:
            purpose = "ml"
        elif "analytics" in name_lower:
            purpose = "analytics"
        else:
            purpose = name_lower.replace("_team", "").replace("_name", "").replace("_", "-")

        return f"{self.organization}-{purpose}-team"

    def _generate_generic_value(self, placeholder: Placeholder) -> str:
        """
        Generate generic value for unknown placeholder types

        Args:
            placeholder: Placeholder object

        Returns:
            Generic value
        """
        name_lower = placeholder.name.lower().replace("_", "-")
        return f"{self.organization}-{self.environment}-{name_lower}"

    def resolve_in_content(
        self, content: str, custom_values: dict[Any, Any] | None = None
    ) -> tuple[str, list[Placeholder]]:
        """
        Resolve placeholders in content string

        Args:
            content: Content string with placeholders
            custom_values: Optional dictionary of custom values

        Returns:
            Tuple of (resolved_content, list_of_placeholders)
        """
        placeholders = self.detector.detect_in_content(content)
        resolved_content = content

        for placeholder in placeholders:
            value = self.generate_value(placeholder, custom_values)
            resolved_content = resolved_content.replace(placeholder.original_text, value)

        return resolved_content, placeholders

    def resolve_in_file(
        self, file_path: Path, custom_values: dict[Any, Any] | None = None, dry_run: bool = False
    ) -> dict:
        """
        Resolve placeholders in a file

        Args:
            file_path: Path to file
            custom_values: Optional dictionary of custom values
            dry_run: If True, don't modify the file, just return what would be done

        Returns:
            Dictionary with resolution results
        """
        try:
            with open(file_path, encoding="utf-8") as f:
                original_content = f.read()

            resolved_content, placeholders = self.resolve_in_content(
                original_content, custom_values
            )

            result = {
                "file": str(file_path),
                "placeholders_detected": len(placeholders),
                "status": "dry_run" if dry_run else "success",
            }

            if dry_run:
                # Return placeholder information without modifying file
                result["placeholder_values"] = {
                    p.original_text: self.generate_value(p, custom_values) for p in placeholders
                }
            else:
                # Write resolved content back to file
                with open(file_path, "w", encoding="utf-8") as f:
                    f.write(resolved_content)

                result["placeholders_resolved"] = len(placeholders)

            return result

        except Exception as e:
            return {"file": str(file_path), "status": "error", "error": str(e)}

    def resolve_in_directory(
        self, directory: Path, custom_values: dict[Any, Any] | None = None, pattern: str = "*.yaml"
    ) -> dict:
        """
        Resolve placeholders in all matching files in a directory

        Args:
            directory: Directory to scan
            custom_values: Optional dictionary of custom values
            pattern: File pattern to match (default: *.yaml)

        Returns:
            Dictionary with resolution results
        """
        logger.info(f"Resolving placeholders in directory: {directory} (pattern: {pattern})")

        # First, detect all placeholders before resolution
        all_placeholders_before = []
        for file_path in directory.rglob(pattern):
            if file_path.is_file():
                placeholders = self.detector.detect_in_file(file_path)
                all_placeholders_before.extend(placeholders)

        logger.info(f"Detected {len(all_placeholders_before)} placeholders before resolution")

        # Log placeholder types
        placeholder_types: dict[str, int] = {}
        for p in all_placeholders_before:
            ptype = p.placeholder_type.value
            placeholder_types[ptype] = placeholder_types.get(ptype, 0) + 1

        for ptype, count in placeholder_types.items():
            logger.info(f"  {ptype}: {count} placeholder(s)")

        # Now resolve placeholders in files
        files_processed = 0
        files_modified = 0
        errors = []

        for file_path in directory.rglob(pattern):
            if file_path.is_file():
                logger.debug(f"Processing file: {file_path}")
                result = self.resolve_in_file(file_path, custom_values, dry_run=False)
                files_processed += 1

                if result["status"] == "success":
                    files_modified += 1
                    placeholders_in_file = result.get("placeholders_resolved", 0)
                    if placeholders_in_file > 0:
                        logger.info(
                            f"Resolved {placeholders_in_file} placeholder(s) in: {file_path.name}"
                        )
                elif result["status"] == "error":
                    errors.append(result)
                    logger.error(f"Error processing {file_path}: {result.get('error')}")

        # Check for unresolved placeholders after resolution, and classify each
        # into "required user input" (external AWS resource we intentionally left
        # in place) vs. any other leftover token.
        unresolved = []
        required_user_inputs: list[dict[str, str]] = []
        seen_required: set[str] = set()
        for file_path in directory.rglob(pattern):
            if file_path.is_file():
                remaining = self.detector.detect_in_file(file_path)
                for p in remaining:
                    unresolved.append(p.original_text)
                    if self._requires_user_input(p) and p.original_text not in seen_required:
                        seen_required.add(p.original_text)
                        required_user_inputs.append(
                            {
                                "placeholder": p.original_text,
                                "type": p.placeholder_type.value,
                                "description": self._required_input_description(p),
                            }
                        )

        placeholders_resolved = len(all_placeholders_before) - len(unresolved)

        logger.info(
            f"Placeholder resolution complete: "
            f"files processed: {files_processed}, "
            f"files modified: {files_modified}, "
            f"placeholders resolved: {placeholders_resolved}, "
            f"unresolved: {len(unresolved)}, "
            f"required user inputs: {len(required_user_inputs)}"
        )

        if required_user_inputs:
            logger.warning(
                "Configuration needs real user-provided values for: "
                f"{[r['placeholder'] for r in required_user_inputs]}"
            )
        if unresolved:
            logger.warning(f"Unresolved placeholders: {list(set(unresolved))}")
        else:
            logger.info("✓ All placeholders resolved successfully")

        return {
            "status": "success" if not errors else "partial",
            "files_processed": files_processed,
            "files_modified": files_modified,
            "placeholders_detected": len(all_placeholders_before),
            "placeholders_resolved": placeholders_resolved,
            "unresolved_placeholders": list(set(unresolved)),
            "required_user_inputs": required_user_inputs,
            "needs_user_input": len(required_user_inputs) > 0,
            "errors": errors,
        }

    def validate_resolution(self, directory: Path, pattern: str = "*.yaml") -> dict:
        """
        Validate that all placeholders have been resolved in a directory

        Args:
            directory: Directory to validate
            pattern: File pattern to match (default: *.yaml)

        Returns:
            Dictionary with validation results
        """
        logger.info(f"Validating placeholder resolution in: {directory}")

        unresolved_placeholders = []
        required_user_inputs: list[dict[str, str]] = []
        seen_required: set[str] = set()
        files_checked = 0

        for file_path in directory.rglob(pattern):
            if file_path.is_file():
                files_checked += 1
                placeholders = self.detector.detect_in_file(file_path)

                for p in placeholders:
                    needs_input = self._requires_user_input(p)
                    unresolved_placeholders.append(
                        {
                            "file": str(file_path.relative_to(directory)),
                            "placeholder": p.original_text,
                            "type": p.placeholder_type.value,
                            "needs_user_input": needs_input,
                        }
                    )
                    if needs_input and p.original_text not in seen_required:
                        seen_required.add(p.original_text)
                        required_user_inputs.append(
                            {
                                "file": str(file_path.relative_to(directory)),
                                "placeholder": p.original_text,
                                "type": p.placeholder_type.value,
                                "description": self._required_input_description(p),
                            }
                        )
                    logger.warning(
                        f"Unresolved placeholder in {file_path.name}: "
                        f"{p.original_text} (type: {p.placeholder_type.value}, "
                        f"needs_user_input: {needs_input})"
                    )

        # "is_valid" keeps its original meaning: no tokens remain at all.
        # "structurally_resolved" is True when the ONLY remaining tokens are
        # external identifiers we intentionally left for the user to supply.
        is_valid = len(unresolved_placeholders) == 0
        non_required = [p for p in unresolved_placeholders if not p["needs_user_input"]]
        structurally_resolved = len(non_required) == 0
        needs_user_input = len(required_user_inputs) > 0

        logger.info(
            f"Validation complete: "
            f"files checked: {files_checked}, "
            f"unresolved placeholders: {len(unresolved_placeholders)}, "
            f"required user inputs: {len(required_user_inputs)}, "
            f"valid: {is_valid}, structurally_resolved: {structurally_resolved}"
        )

        if is_valid:
            logger.info("✓ All placeholders resolved")
        elif structurally_resolved:
            logger.info(
                f"✓ Structurally resolved; {len(required_user_inputs)} value(s) "
                "must be supplied by the user before deploy"
            )
        else:
            logger.warning(f"✗ Found {len(non_required)} unresolved placeholders")

        if is_valid:
            message = "All placeholders resolved"
        elif structurally_resolved:
            message = (
                f"Config structurally built; {len(required_user_inputs)} real "
                "value(s) must be provided by the user before deployment"
            )
        else:
            message = f"Found {len(non_required)} unresolved placeholders"

        return {
            "is_valid": is_valid,
            "structurally_resolved": structurally_resolved,
            "needs_user_input": needs_user_input,
            "files_checked": files_checked,
            "unresolved_placeholders": [p["placeholder"] for p in unresolved_placeholders],
            "unresolved_details": unresolved_placeholders,
            "required_user_inputs": required_user_inputs,
            "message": message,
        }

    def validate_aws_naming(self, value: str, resource_type: str) -> dict:
        """
        Validate that a generated value meets AWS naming requirements

        Args:
            value: Value to validate
            resource_type: Type of AWS resource (bucket, role, etc.)

        Returns:
            Dictionary with validation results
        """
        errors = []

        if resource_type == "bucket":
            # S3 bucket naming rules
            if len(value) < 3 or len(value) > 63:
                errors.append(f"Bucket name must be 3-63 characters (got {len(value)})")

            if not value.islower():
                errors.append("Bucket name must be lowercase")

            if not value[0].isalnum() or not value[-1].isalnum():
                errors.append("Bucket name must start and end with letter or number")

            if not all(c.isalnum() or c in ["-", "."] for c in value):
                errors.append(
                    "Bucket name can only contain lowercase letters, numbers, hyphens, and periods"
                )

        elif resource_type == "role":
            # IAM role naming rules
            if len(value) > 64:
                errors.append(f"Role name must be max 64 characters (got {len(value)})")

            allowed_chars = set(
                "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789+=,.@_-"
            )
            if not all(c in allowed_chars for c in value):
                errors.append("Role name contains invalid characters")

        elif resource_type == "vpc":
            # VPC ID format: vpc-{17 hex chars}
            if not value.startswith("vpc-"):
                errors.append("VPC ID must start with 'vpc-'")

            if len(value) != 21:  # vpc- + 17 chars
                errors.append(f"VPC ID must be 21 characters (got {len(value)})")

        elif resource_type == "subnet":
            # Subnet ID format: subnet-{17 hex chars}
            if not value.startswith("subnet-"):
                errors.append("Subnet ID must start with 'subnet-'")

            if len(value) != 24:  # subnet- + 17 chars
                errors.append(f"Subnet ID must be 24 characters (got {len(value)})")

        is_valid = len(errors) == 0

        return {
            "is_valid": is_valid,
            "value": value,
            "resource_type": resource_type,
            "errors": errors,
            "message": "Valid" if is_valid else f"Invalid {resource_type} name",
        }

    def apply_naming_conventions(
        self, placeholders: list[Placeholder], custom_values: dict[Any, Any] | None = None
    ) -> dict:
        """
        Apply consistent naming conventions across all placeholders

        Args:
            placeholders: List of placeholders to process
            custom_values: Optional dictionary of custom values

        Returns:
            Dictionary mapping placeholder names to generated values
        """
        naming_map = {}

        for placeholder in placeholders:
            value = self.generate_value(placeholder, custom_values)

            # Validate the generated value
            resource_type = self._get_resource_type_for_validation(placeholder.placeholder_type)
            if resource_type:
                validation = self.validate_aws_naming(value, resource_type)
                if not validation["is_valid"]:
                    # Try to fix common issues
                    value = self._fix_naming_issues(value, resource_type)

            naming_map[placeholder.name] = value

        return naming_map

    def _get_resource_type_for_validation(self, placeholder_type: PlaceholderType) -> str | None:
        """
        Map placeholder type to AWS resource type for validation

        Args:
            placeholder_type: Placeholder type

        Returns:
            Resource type string or None
        """
        mapping = {
            PlaceholderType.BUCKET: "bucket",
            PlaceholderType.ROLE: "role",
            PlaceholderType.VPC: "vpc",
            PlaceholderType.SUBNET: "subnet",
        }
        return mapping.get(placeholder_type)

    def _fix_naming_issues(self, value: str, resource_type: str) -> str:
        """
        Attempt to fix common naming issues

        Args:
            value: Value to fix
            resource_type: Type of resource

        Returns:
            Fixed value
        """
        if resource_type == "bucket":
            # Convert to lowercase
            value = value.lower()

            # Replace invalid characters with hyphens
            value = "".join(c if c.isalnum() or c in ["-", "."] else "-" for c in value)

            # Ensure starts and ends with alphanumeric
            value = value.strip("-.")

            # Truncate if too long
            if len(value) > 63:
                value = value[:63].rstrip("-.")

            # Ensure minimum length
            if len(value) < 3:
                value = value + "-bucket"

        elif resource_type == "role":
            # Remove invalid characters
            allowed_chars = set(
                "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789+=,.@_-"
            )
            value = "".join(c if c in allowed_chars else "" for c in value)

            # Truncate if too long
            if len(value) > 64:
                value = value[:64]

        return value
