# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
IAM roles dependency handler for Secure AI Foundations configurations.

This module orchestrates automatic IAM role detection, generation, and
reference population for Secure AI Foundations custom configurations.
"""

from dataclasses import dataclass, field
from typing import Any

# ============================================================================
# Data Models
# ============================================================================


@dataclass
class RoleRequirement:
    """Specification for a required IAM role."""

    role_name: str
    required_by_module: str
    required_services: list[str]
    field_name: str | None = None
    reference_type: str = "id"  # "arn" or "id"


@dataclass
class ValidationResult:
    """Result of role configuration validation."""

    is_valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class RoleProcessingResult:
    """Result of complete role processing."""

    roles_yaml: dict[str, Any]
    updated_configs: list[Any]
    required_roles: list[RoleRequirement]
    validation: ValidationResult


# ============================================================================
# Exception Classes
# ============================================================================


class RoleHandlingError(Exception):
    """Base exception for role handling errors."""

    pass


class SchemaAnalysisError(RoleHandlingError):
    """Raised when schema analysis fails."""

    pass


class RoleDetectionError(RoleHandlingError):
    """Raised when role detection fails."""

    pass


class RoleGenerationError(RoleHandlingError):
    """Raised when role generation fails."""

    pass


class ReferencePopulationError(RoleHandlingError):
    """Raised when reference population fails."""

    pass


class ValidationError(RoleHandlingError):
    """Raised when validation fails."""

    pass


# ============================================================================
# Component Classes (Stubs)
# ============================================================================


class RoleDetector:
    """
    Detects required IAM roles from module configurations and schemas.
    """

    def __init__(self, schema_manager: Any):
        """Initialize with schema manager for schema access."""
        self.schema_manager = schema_manager
        self.role_field_patterns = self._build_role_field_patterns()

    def _build_role_field_patterns(self) -> dict[str, Any]:
        """
        Build patterns for identifying role fields.

        Returns:
            Dictionary of role field patterns and indicators
        """
        return {
            "field_name_indicators": [
                "role",
                "rolearn",
                "executionrole",
                "dataadminroles",
                "athenauserroles",
                "datauserroles",
                "executionrolearn",
                "servicerole",
                "iamrole",
            ],
            "arn_indicators": ["arn", "rolearn"],
        }

    def _find_role_fields(self, schema: Any) -> dict[str, str]:
        """
        Find fields in schema that require role references.

        Args:
            schema: SchemaMetadata object from schema manager

        Returns:
            Dictionary mapping field names to their types
        """
        role_fields = {}

        # Get all fields from schema
        all_fields = schema.required_fields + schema.optional_fields

        for field_name in all_fields:
            if self._is_role_field(field_name, schema):
                role_fields[field_name] = self._determine_reference_type(field_name)

        return role_fields

    def _is_role_field(self, field_name: str, schema: Any) -> bool:
        """
        Check if a field is a role reference field.

        Args:
            field_name: Name of the field to check
            schema: SchemaMetadata object

        Returns:
            True if field is a role reference field
        """
        field_lower = field_name.lower()

        # Check against role field indicators
        indicators = self.role_field_patterns["field_name_indicators"]
        for indicator in indicators:
            if indicator in field_lower:
                return True

        return False

    def _determine_reference_type(self, field_name: str) -> str:
        """
        Determine if field requires ARN or ID reference.

        Args:
            field_name: Name of the field

        Returns:
            "arn" or "id"
        """
        field_lower = field_name.lower()

        # Check for ARN indicators
        arn_indicators = self.role_field_patterns["arn_indicators"]
        for indicator in arn_indicators:
            if indicator in field_lower:
                return "arn"

        return "id"

    def _determine_role_specs(
        self, module_name: str, role_fields: dict[str, str]
    ) -> list[dict[str, Any]]:
        """
        Determine specific role types and required services for a module.

        This method returns role specifications for each module. Common roles
        like 'data-admin', 'data-user', and 'glue-etl' are reused across
        multiple modules. The _deduplicate_roles method will merge duplicate
        role names and combine their required services, ensuring a single
        role definition serves all modules that need it.

        Args:
            module_name: Name of the module
            role_fields: Dictionary of role fields found in schema

        Returns:
            List of dicts with role_type and services
        """
        # Module-to-role-and-services mapping
        module_role_mapping = {
            "@aws-mdaa/datalake": [
                {
                    "role_type": "data-admin",
                    "services": ["s3", "kms", "glue", "lakeformation", "athena"],
                },
                {"role_type": "data-user", "services": ["glue", "lakeformation", "athena"]},
                {"role_type": "glue-etl", "services": ["glue", "s3", "kms", "logs"]},
            ],
            "@aws-mdaa/athena-workgroup": [
                {"role_type": "data-admin", "services": ["athena", "s3", "glue"]},
                {"role_type": "data-user", "services": ["athena", "s3", "glue"]},
            ],
            "@aws-mdaa/crawler": [
                {"role_type": "glue-etl", "services": ["glue", "s3", "kms", "logs"]}
            ],
            "@aws-mdaa/sagemaker-domain": [
                {
                    "role_type": "data-scientist",
                    "services": ["sagemaker", "s3", "kms", "glue", "athena"],
                },
                {"role_type": "team-execution", "services": ["sagemaker", "s3", "kms"]},
            ],
            "@aws-mdaa/bedrock-agent": [
                {"role_type": "agent-execution-role", "services": ["bedrock", "s3", "lambda"]},
                {"role_type": "agent-lambda-role", "services": ["lambda", "bedrock", "logs"]},
            ],
            "@aws-mdaa/bedrock-knowledge-base": [
                {"role_type": "kb-execution-role", "services": ["bedrock", "s3", "opensearch"]}
            ],
        }

        return module_role_mapping.get(module_name, [])

    def _deduplicate_roles(self, roles: list[RoleRequirement]) -> list[RoleRequirement]:
        """
        Deduplicate roles while merging required services.

        Args:
            roles: List of role requirements (may contain duplicates)

        Returns:
            Deduplicated list with merged services
        """
        role_map = {}

        for role in roles:
            key = role.role_name
            if key in role_map:
                # Merge services
                existing_services = set(role_map[key].required_services)
                new_services = set(role.required_services)
                role_map[key].required_services = list(existing_services | new_services)
            else:
                role_map[key] = role

        return list(role_map.values())

    def detect_required_roles(self, module_configs: list[Any]) -> list[RoleRequirement]:
        """
        Detect all required roles from module configurations.

        Args:
            module_configs: List of module configurations

        Returns:
            List of RoleRequirement objects
        """
        required_roles = []

        for module_config in module_configs:
            # Get module schema
            schema = self.schema_manager.get_schema(module_config.module_name)
            if not schema:
                continue

            # Analyze schema for role fields
            role_fields = self._find_role_fields(schema)

            # Determine required role types and services
            role_specs = self._determine_role_specs(module_config.module_name, role_fields)

            for role_spec in role_specs:
                # Find matching field for this role type
                matched_field_name = None
                reference_type = "id"

                # Try to match role type to field name
                for field_name, ref_type in role_fields.items():
                    field_lower = field_name.lower()
                    role_type_normalized = role_spec["role_type"].replace("-", "").lower()

                    if role_type_normalized in field_lower:
                        matched_field_name = field_name
                        reference_type = ref_type
                        break

                # If no specific match, use first available role field
                if not matched_field_name and role_fields:
                    matched_field_name = list(role_fields.keys())[0]
                    reference_type = role_fields[matched_field_name]

                required_roles.append(
                    RoleRequirement(
                        role_name=role_spec["role_type"],
                        required_by_module=module_config.module_name,
                        required_services=role_spec["services"],
                        field_name=matched_field_name,
                        reference_type=reference_type,
                    )
                )

        # Return the per-module requirements WITHOUT deduplicating.
        # A role name shared by several modules (e.g. data-admin used by both
        # @aws-mdaa/datalake and @aws-mdaa/athena-workgroup) must keep one
        # RoleRequirement per module so RoleReferencePopulator can match each
        # module and fill its OWN field_name/reference_type. Dedup-by-name here
        # would drop all but the first module's record, leaving later modules
        # with empty role references. generate_roles_yaml aggregates duplicate
        # role names (unique role types + unioned services) on its own, so
        # roles.yaml stays correct without pre-deduplication.
        return required_roles


class RoleDefinitionGenerator:
    """
    Generates IAM role definitions for roles.yaml.
    """

    def __init__(self, llm_policy_generator: Any):
        """Initialize with LLM policy generator."""
        self.llm_generator = llm_policy_generator
        self.trust_principal_mapping = self._build_trust_principal_mapping()

    def _build_trust_principal_mapping(self) -> dict[str, str]:
        """
        Build mapping of role types to trust principals.

        Returns:
            Dictionary mapping role types to trust principal strings
        """
        return {
            "glue-etl": "service:glue.amazonaws.com",
            "data-admin": "this_account",
            "data-user": "this_account",
            "data-scientist": "this_account",
            "team-execution": "service:sagemaker.amazonaws.com",
            "agent-execution-role": "service:bedrock.amazonaws.com",
            "kb-execution-role": "service:bedrock.amazonaws.com",
            "agent-lambda-role": "service:lambda.amazonaws.com",
        }

    def _get_assume_role_trust_conditions(self, trust_principal: str) -> dict[str, Any] | None:
        """
        Build a confused-deputy condition for a service-principal trust.

        A bare ``service:<svc>.amazonaws.com`` trust (used for glue-etl,
        team-execution, agent-execution-role, kb-execution-role,
        agent-lambda-role) lets that AWS service assume this role on behalf of
        ANY account's resource unless scoped — the classic confused-deputy
        weakness (mirrors the ``aws:SourceAccount``/``aws:SourceArn``
        conditions already applied to every service trust in
        infra/bedrock-model-invocation-logging.yaml and
        infra/bedrock-guardrail.yaml). The specific invoking resource (which
        Glue job, SageMaker domain, Bedrock agent, or Lambda function) isn't
        known to this generic role generator, so only the account-level
        condition — the part that is always determinable — is applied here.
        ``{{account}}`` is Secure AI Foundations' own config-reference token, resolved to the
        deploying account at CLI config-transform time.

        Args:
            trust_principal: The role's primary trusted principal string.

        Returns:
            An ``assumeRoleTrustConditions`` dict, or None if the principal
            isn't a bare AWS service principal.
        """
        if not trust_principal.startswith("service:"):
            return None
        return {"StringEquals": {"aws:SourceAccount": "{{account}}"}}

    def _get_aws_managed_policies(self, role_type: str) -> list[str]:
        """
        Get AWS managed policies for a role type.

        Only a scoped AWS service-role policy (not an account-wide
        job-function policy or a *FullAccess policy) may be hardcoded here.
        "data-admin"/"team-execution" used to carry ReadOnlyAccess/
        AmazonSageMakerFullAccess; both fail that bar, so those roles now rely
        solely on their generated/fallback least-privilege policy instead.

        Args:
            role_type: Role type name

        Returns:
            List of AWS managed policy names
        """
        managed_policies_map = {
            "glue-etl": ["service-role/AWSGlueServiceRole"],
        }

        return managed_policies_map.get(role_type, [])

    def _get_role_suppressions(self, _role_type: str) -> list[dict[str, str]]:
        """
        Get CDK NAG suppressions for a role.

        Args:
            _role_type: Role type name (currently unused: no role hardcodes
                an AWS-managed-policy attachment that would need a suppression)

        Returns:
            List of suppression dictionaries
        """
        return []

    def generate_roles_yaml(self, required_roles: list[RoleRequirement]) -> dict[str, Any]:
        """
        Generate complete roles.yaml structure.

        Args:
            required_roles: List of required role specifications

        Returns:
            Dictionary representing roles.yaml content
        """
        # Collect unique role types
        role_types = list({req.role_name for req in required_roles})

        # Build role requirements map for service aggregation
        role_requirements_map = {}
        for req in required_roles:
            if req.role_name not in role_requirements_map:
                role_requirements_map[req.role_name] = {"services": set(), "modules": []}
            role_requirements_map[req.role_name]["services"].update(req.required_services)
            role_requirements_map[req.role_name]["modules"].append(req.required_by_module)

        # Generate policies section using LLM. The returned role_policy_map
        # explicitly links each role type to the policy names generated FOR it,
        # so we never rely on fuzzy name-substring matching to attach policies.
        policies, role_policy_map = self._generate_policies(role_types, role_requirements_map)

        # Generate roles section
        roles = self._generate_roles(role_types, policies, role_policy_map)

        return {"generatePolicies": policies, "generateRoles": roles}

    def _generate_policies(
        self, role_types: list[str], role_requirements_map: dict[str, dict[str, Any]]
    ) -> tuple[dict[str, Any], dict[str, list[str]]]:
        """
        Generate policy definitions for role types using LLM.

        Args:
            role_types: List of role type names
            role_requirements_map: Map of role names to their requirements

        Returns:
            Tuple of (policy definitions dict, role_policy_map). The
            role_policy_map explicitly links each role type to the list of
            policy names generated FOR it. This is the authoritative source of
            truth for attaching policies to roles - the LLM-chosen policy name
            is NOT used to infer the owning role.
        """
        from app.engines.llm_policy_generator import PolicyGenerationError, PolicyGenerationRequest
        from app.utils.logger import logger

        policies = {}
        role_policy_map: dict[str, list[str]] = {}

        for role_type in role_types:
            requirements = role_requirements_map.get(role_type, {})
            services = list(requirements.get("services", []))
            modules = requirements.get("modules", [])

            # Determine trust principal for context
            trust_principal = self.trust_principal_mapping.get(role_type, "this_account")

            # Build context for LLM
            context = f"Role used by modules: {', '.join(modules)}"

            # Generate policy using LLM
            try:
                generated_policy = self.llm_generator.generate_policy(
                    PolicyGenerationRequest(
                        role_type=role_type,
                        required_services=services,
                        trust_principal=trust_principal,
                        context=context,
                    )
                )

                # Add to policies dict
                policies[generated_policy.policy_name] = {
                    "policyDocument": generated_policy.policy_document,
                    "suppressions": generated_policy.suppressions,
                    "review_items": list(getattr(generated_policy, "review_items", [])),
                }

                # Link the policy to its owning role via the explicit role_type,
                # NOT by matching the LLM-chosen policy name.
                role_policy_map.setdefault(role_type, []).append(generated_policy.policy_name)

                logger.info(
                    f"Generated policy '{generated_policy.policy_name}' for role '{role_type}'",
                    extra={"reasoning": generated_policy.reasoning},
                )

            except PolicyGenerationError as e:
                logger.error(f"Failed to generate policy for role '{role_type}': {e}")
                # Fall back to basic policy template, linked via the same
                # explicit mechanism so the role always gets its policy.
                fallback_name = f"{role_type.title().replace('-', '')}Policy"
                policies[fallback_name] = self._get_fallback_policy(role_type, services)
                role_policy_map.setdefault(role_type, []).append(fallback_name)

        return policies, role_policy_map

    def _get_fallback_policy(self, role_type: str, services: list[str]) -> dict[str, Any]:
        """Fail-closed fallback used when LLM policy generation fails.

        Delegates to ``build_fallback_policy``: explicit per-service control-plane
        read allowlist, no wildcard verbs, no automatic IAM5 suppression, and an
        empty review-marker policy if nothing safe can be granted.
        """
        from app.utils.genai_security import build_fallback_policy
        from app.utils.logger import logger

        result = build_fallback_policy(role_type, services)
        if result.excluded_services:
            logger.warning(
                f"Fallback policy for role '{role_type}': excluded services "
                f"{result.excluded_services}; they need a reviewed policy."
            )
        return {
            "policyDocument": result.policy_document,
            "suppressions": [],
            "review_required": result.review_required,
            "review_marker": result.review_marker,
            "excluded_services": result.excluded_services,
        }

    def _generate_roles(
        self,
        role_types: list[str],
        policies: dict[str, Any],
        role_policy_map: dict[str, list[str]],
    ) -> dict[str, Any]:
        """
        Generate role definitions.

        Args:
            role_types: List of role type names
            policies: Generated policies dictionary
            role_policy_map: Explicit mapping of role type to the policy names
                generated for it (authoritative link, not name-substring based)

        Returns:
            Dictionary of role definitions

        Raises:
            RoleGenerationError: If a role that should have generated policies
                ends up with none attached (see _verify_role_policy_linkage).
        """
        roles = {}

        for role_type in role_types:
            # Determine trust principal
            trust_principal = self.trust_principal_mapping.get(role_type, "this_account")

            # Attach policies for this role via the explicit role->policy map.
            role_policies = role_policy_map.get(role_type, [])

            # Get AWS managed policies if applicable
            aws_managed = self._get_aws_managed_policies(role_type)

            # Build role definition
            role_def: dict[str, Any] = {"trustedPrincipal": trust_principal}

            trust_conditions = self._get_assume_role_trust_conditions(trust_principal)
            if trust_conditions:
                role_def["assumeRoleTrustConditions"] = trust_conditions

            if aws_managed:
                role_def["awsManagedPolicies"] = aws_managed

            if role_policies:
                role_def["generatedPolicies"] = role_policies

            # Add suppressions if needed
            suppressions = self._get_role_suppressions(role_type)
            if suppressions:
                role_def["suppressions"] = suppressions

            roles[role_type] = role_def

        # Hard post-condition: every role that was supposed to receive generated
        # policies must have at least one attached. Fail loudly otherwise.
        self._verify_role_policy_linkage(role_types, role_policy_map)

        return roles

    def _verify_role_policy_linkage(
        self, role_types: list[str], role_policy_map: dict[str, list[str]]
    ) -> None:
        """
        Assert every role type has at least one generated policy attached.

        Because _generate_policies always produces a policy per role type
        (LLM success or deterministic fallback), any role ending up with zero
        attached policies indicates a linkage bug and MUST fail loudly rather
        than silently shipping a role with no permissions.

        Args:
            role_types: List of role type names
            role_policy_map: Explicit mapping of role type to its policy names

        Raises:
            RoleGenerationError: If any role type has zero attached policies
        """
        from app.utils.logger import logger

        roles_without_policies = [
            role_type for role_type in role_types if not role_policy_map.get(role_type)
        ]

        if roles_without_policies:
            error_msg = (
                "Role policy linkage failed: the following roles were generated with "
                f"no attached policies: {', '.join(sorted(roles_without_policies))}. "
                "Every role must have at least one generated policy."
            )
            logger.error(error_msg, extra={"roles_without_policies": roles_without_policies})
            raise RoleGenerationError(error_msg)


class RoleReferencePopulator:
    """
    Populates role reference fields in module configurations.
    """

    def populate_references(
        self,
        module_configs: list[Any],
        required_roles: list[RoleRequirement],
        organization: str,
        domain: str = "shared",
    ) -> list[Any]:
        """
        Populate role references in module configurations.

        Args:
            module_configs: List of module configurations
            required_roles: List of required roles
            organization: Organization name
            domain: Domain for role references

        Returns:
            Updated list of module configurations
        """

        updated_configs = []

        for module_config in module_configs:
            # Find roles required by this module
            module_roles = [
                r for r in required_roles if r.required_by_module == module_config.module_name
            ]

            if not module_roles:
                updated_configs.append(module_config)
                continue

            # Update configuration with role references
            updated_config = self._populate_module_config(
                module_config, module_roles, organization, domain
            )

            updated_configs.append(updated_config)

        return updated_configs

    def _populate_module_config(
        self, module_config: Any, roles: list[RoleRequirement], organization: str, domain: str
    ) -> Any:
        """
        Populate role references in a single module config.

        Args:
            module_config: Module configuration object
            roles: List of role requirements for this module
            organization: Organization name
            domain: Domain for role references

        Returns:
            Updated module configuration
        """
        from copy import deepcopy

        # Create a deep copy of the config to avoid modifying the original
        config = deepcopy(module_config.config)

        for role_req in roles:
            if not role_req.field_name:
                continue

            # Generate appropriate reference based on actual Secure AI Foundations patterns
            reference = self._generate_reference(
                role_req, organization, domain, module_config.module_name
            )

            # Set reference in config
            self._set_field_value(config, role_req.field_name, reference)

        # Create new module config with updated config
        from dataclasses import replace

        return replace(module_config, config=config)

    def _generate_reference(
        self, role_req: RoleRequirement, organization: str, domain: str, module_name: str
    ) -> Any:
        """
        Generate role reference based on actual Secure AI Foundations patterns.

        Based on sample configs analysis:
        - Same-domain ID references: {"id": "generated-role-id:{role-name}"}
        - Same-domain ARN references: "ssm:/{org}/{domain}/generated-role/{role-name}/arn"
        - Cross-domain references: "ssm:/{org}/{domain}/generated-role/{role-name}/{attribute}"
        - List fields (dataAdminRoles, etc.): ["generated-role-id:{role-name}"]

        Args:
            role_req: Role requirement specification
            organization: Organization name
            domain: Domain for role references
            module_name: Name of the module requiring the role

        Returns:
            Role reference in appropriate format (str, dict, or list)
        """
        # Determine if this is a list field
        is_list_field = self._is_list_field(role_req.field_name)

        # Determine if same-domain or cross-domain
        # For now, default to same-domain (roles in shared domain)
        use_same_domain = True

        if use_same_domain:
            if role_req.reference_type == "id":
                # Same-domain ID reference
                if is_list_field:
                    # List of role IDs
                    return [f"generated-role-id:{role_req.role_name}"]
                else:
                    # Single role ID as object
                    return {"id": f"generated-role-id:{role_req.role_name}"}
            else:
                # Same-domain ARN reference using SSM
                return (
                    f"ssm:/{{{{{organization}}}}}/{domain}/generated-role/{role_req.role_name}/arn"
                )
        else:
            # Cross-domain reference always uses SSM
            attribute = "arn" if role_req.reference_type == "arn" else "id"
            return f"ssm:/{{{{{organization}}}}}/{domain}/generated-role/{role_req.role_name}/{attribute}"

    def _is_list_field(self, field_name: str) -> bool:
        """
        Determine if a field expects a list of role references.

        Args:
            field_name: Field name to check

        Returns:
            True if field expects a list
        """
        list_field_patterns = [
            "dataAdminRoles",
            "athenaUserRoles",
            "dataUserRoles",
            "roles",  # Generic plural
        ]

        return any(pattern in field_name for pattern in list_field_patterns)

    def _set_field_value(self, config: dict, field_path: str, value: Any) -> None:
        """
        Set a field value in config, handling nested paths.

        Args:
            config: Configuration dictionary
            field_path: Field path (supports dot notation for nested fields)
            value: Value to set
        """
        # Handle nested paths with dot notation
        if "." in field_path:
            parts = field_path.split(".")
            current = config

            # Navigate to parent
            for part in parts[:-1]:
                if part not in current:
                    current[part] = {}
                current = current[part]

            # Set final value
            current[parts[-1]] = value
        else:
            # Simple field
            config[field_path] = value


class RoleValidator:
    """
    Validates role references and definitions for consistency.
    """

    def __init__(self):
        """Initialize the role validator."""
        pass

    def validate(self, module_configs: list[Any], roles_yaml: dict[str, Any]) -> ValidationResult:
        """
        Validate role configuration consistency.

        Args:
            module_configs: List of module configurations
            roles_yaml: Generated roles.yaml content

        Returns:
            Validation result with errors and warnings
        """
        errors = []
        warnings = []

        # Extract all role references from module configs
        references = self._extract_references(module_configs)

        # Extract all role definitions from roles.yaml
        generate_roles = roles_yaml.get("generateRoles", {})
        defined_roles = set(generate_roles.keys())

        # Validate reference patterns
        pattern_errors = self._validate_reference_patterns(references)
        errors.extend(pattern_errors)

        # Check that all references have definitions
        for ref in references:
            role_name = self._extract_role_name(ref)
            if role_name and role_name not in defined_roles:
                errors.append(f"Role reference '{ref}' references undefined role '{role_name}'")

        # Check that all definitions are used (warning only)
        referenced_roles = set()
        for ref in references:
            role_name = self._extract_role_name(ref)
            if role_name:
                referenced_roles.add(role_name)

        unused_roles = defined_roles - referenced_roles
        for unused_role in unused_roles:
            warnings.append(f"Role '{unused_role}' is defined but not referenced by any module")

        # Flag generated roles with no attached policies. This is the same
        # condition the generation-time hard guard (#8) prevents, but the
        # validator must also catch it for configs it did not generate.
        empty_policy_warnings = self._validate_generated_policies(generate_roles)
        warnings.extend(empty_policy_warnings)

        # Validate policy security
        security_warnings = self._validate_policy_security(roles_yaml)
        warnings.extend(security_warnings)

        return ValidationResult(is_valid=len(errors) == 0, errors=errors, warnings=warnings)

    def _extract_references(self, module_configs: list[Any]) -> list[str]:
        """
        Extract all role references from module configurations.

        Args:
            module_configs: List of module configurations

        Returns:
            List of role reference strings
        """
        references = []

        for module_config in module_configs:
            config = module_config.config
            refs = self._find_references_in_config(config)
            references.extend(refs)

        return references

    def _find_references_in_config(self, config: Any) -> list[str]:
        """
        Recursively find role references in a configuration.

        Args:
            config: Configuration dictionary or value

        Returns:
            List of role reference strings
        """
        references = []

        if isinstance(config, dict):
            # Check for ID-based reference pattern: {"id": "generated-role-id:..."}
            if "id" in config and isinstance(config["id"], str):
                if config["id"].startswith("generated-role-id:"):
                    references.append(config["id"])

            # Recursively search all values
            for value in config.values():
                references.extend(self._find_references_in_config(value))

        elif isinstance(config, list):
            # Search all list items
            for item in config:
                if isinstance(item, str):
                    # Check for direct string references
                    if item.startswith("generated-role-id:") or item.startswith("ssm:"):
                        references.append(item)
                else:
                    # Recursively search complex items
                    references.extend(self._find_references_in_config(item))

        elif isinstance(config, str):
            # Check for SSM-based reference pattern: "ssm:/{{org}}/{domain}/generated-role/..."
            if config.startswith("ssm:") and "/generated-role/" in config:
                references.append(config)

        return references

    def _extract_role_name(self, reference: str) -> str | None:
        """
        Extract role name from a role reference.

        Args:
            reference: Role reference string

        Returns:
            Role name or None if extraction fails
        """
        # Handle ID-based references: "generated-role-id:role-name"
        if reference.startswith("generated-role-id:"):
            return reference.replace("generated-role-id:", "")

        # Handle SSM-based references: "ssm:/{{org}}/{domain}/generated-role/{role-name}/{attribute}"
        if reference.startswith("ssm:") and "/generated-role/" in reference:
            parts = reference.split("/generated-role/")
            if len(parts) == 2:
                # Extract role name (before the attribute suffix)
                role_part = parts[1]
                # Remove attribute suffix (/arn or /id)
                if "/" in role_part:
                    return role_part.split("/")[0]
                return role_part

        return None

    def _validate_reference_patterns(self, references: list[str]) -> list[str]:
        """
        Validate that role reference patterns are syntactically correct.

        Args:
            references: List of role reference strings

        Returns:
            List of error messages
        """
        errors = []

        for ref in references:
            # Validate ID-based references
            if ref.startswith("generated-role-id:"):
                role_name = ref.replace("generated-role-id:", "")
                if not role_name:
                    errors.append(f"Invalid ID reference '{ref}': missing role name")
                elif not role_name.replace("-", "").replace("_", "").isalnum():
                    errors.append(
                        f"Invalid ID reference '{ref}': role name contains invalid characters"
                    )

            # Validate SSM-based references
            elif ref.startswith("ssm:"):
                if "/generated-role/" not in ref:
                    errors.append(
                        f"Invalid SSM reference '{ref}': missing '/generated-role/' path component"
                    )
                else:
                    # Check for attribute suffix
                    if ref.endswith("/arn") or ref.endswith("/id"):
                        # Valid ARN or ID reference
                        pass
                    else:
                        # Check if it's missing the attribute suffix
                        parts = ref.split("/generated-role/")
                        if len(parts) == 2 and "/" not in parts[1]:
                            errors.append(
                                f"Invalid SSM reference '{ref}': missing attribute suffix (/arn or /id)"
                            )

            else:
                # Unknown reference pattern
                if "role" in ref.lower():
                    errors.append(f"Unknown role reference pattern '{ref}'")

        return errors

    def _validate_policy_security(self, roles_yaml: dict[str, Any]) -> list[str]:
        """
        Validate policy security best practices.

        Args:
            roles_yaml: Generated roles.yaml content

        Returns:
            List of warning messages
        """
        from app.utils.genai_security import (
            DANGEROUS_RESOURCE_PATTERNS,
            PRIVILEGED_WILDCARD_SERVICES,
        )

        warnings = []

        policies = roles_yaml.get("generatePolicies", {})

        for policy_name, policy_def in policies.items():
            policy_doc = policy_def.get("policyDocument", {})
            statements = policy_doc.get("Statement", [])

            for idx, statement in enumerate(statements):
                # Check for wildcard resources without suppressions
                resources = statement.get("Resource", [])
                if isinstance(resources, str):
                    resources = [resources]

                has_wildcard = any("*" in str(r) for r in resources)

                # Does this statement touch a privileged, escalation-prone service
                # (iam/sts/kms/secretsmanager/organizations/account/lambda) on a
                # dangerously-broad resource pattern? An LLM-authored cdk-nag
                # suppression resolves cdk-nag's *synth-time* finding, not this
                # app's own re-check: a suppression id attached to a
                # privileged-service wildcard must not silently clear this warning,
                # or any suppression id -- however unrelated -- could wave through
                # an account-wide grant on a privileged service with no review.
                stmt_actions = statement.get("Action", [])
                if isinstance(stmt_actions, str):
                    stmt_actions = [stmt_actions]
                services_in_stmt = {
                    str(a).split(":")[0].lower() for a in stmt_actions if isinstance(a, str)
                }
                # Use search(), not match(): these patterns are not anchored at the
                # start, so match() silently never fires against a real ARN like
                # "arn:aws:secretsmanager:...:secret:*".
                is_privileged_broad = bool(services_in_stmt & PRIVILEGED_WILDCARD_SERVICES) and any(
                    p.search(str(r)) for r in resources for p in DANGEROUS_RESOURCE_PATTERNS
                )

                if has_wildcard:
                    if is_privileged_broad:
                        offending = ", ".join(
                            sorted(services_in_stmt & PRIVILEGED_WILDCARD_SERVICES)
                        )
                        warnings.append(
                            f"Policy '{policy_name}' statement {idx} grants a wildcard "
                            f"resource on privileged service(s) [{offending}] -- this is not "
                            "resolved by any AwsSolutions-IAM5 suppression, which only "
                            "silences cdk-nag at synth time, not this review"
                        )
                        continue

                    # Check if there's a suppression for IAM5
                    suppressions = policy_def.get("suppressions", [])
                    has_iam5_suppression = any(
                        s.get("id") == "AwsSolutions-IAM5" for s in suppressions
                    )

                    if not has_iam5_suppression:
                        warnings.append(
                            f"Policy '{policy_name}' statement {idx} uses wildcard resources "
                            f"without AwsSolutions-IAM5 suppression"
                        )

                # Check for overly permissive actions
                actions = statement.get("Action", [])
                if isinstance(actions, str):
                    actions = [actions]

                for action in actions:
                    if action == "*" or action.endswith(":*"):
                        warnings.append(
                            f"Policy '{policy_name}' statement {idx} uses overly permissive action '{action}'"
                        )

        return warnings

    def _validate_generated_policies(self, generate_roles: dict[str, Any]) -> list[str]:
        """
        Flag generated roles that have NO permissions attached at all.

        A role with no ``generatedPolicies`` AND no ``awsManagedPolicies`` has no
        permissions and is almost certainly a linkage/generation defect (the exact
        condition the generation-time hard guard prevents). A role that carries
        only ``awsManagedPolicies`` is legitimate and is not flagged.

        Args:
            generate_roles: The ``generateRoles`` mapping from roles.yaml

        Returns:
            List of warning messages
        """
        warnings = []

        for role_name, role_def in generate_roles.items():
            if not isinstance(role_def, dict):
                continue

            if not role_def.get("generatedPolicies") and not role_def.get("awsManagedPolicies"):
                warnings.append(
                    f"Role '{role_name}' has no permissions "
                    "(neither generatedPolicies nor awsManagedPolicies)"
                )

        return warnings


# ============================================================================
# Main Orchestrator
# ============================================================================


class RolesDependencyHandler:
    """
    Orchestrates IAM roles dependency handling for Secure AI Foundations configurations.
    """

    def __init__(self, schema_manager: Any, module_index: Any, llm_policy_generator: Any):
        """Initialize with schema manager, module index, and LLM policy generator."""
        self.detector = RoleDetector(schema_manager)
        self.generator = RoleDefinitionGenerator(llm_policy_generator)
        self.populator = RoleReferencePopulator()
        self.validator = RoleValidator()

    def process_roles(
        self, module_configs: list[Any], organization: str, domain: str = "shared"
    ) -> RoleProcessingResult:
        """
        Process roles for a set of module configurations.

        Args:
            module_configs: List of generated module configurations
            organization: Organization name
            domain: Domain name for role references

        Returns:
            RoleProcessingResult with roles.yaml content and updated configs
        """
        from app.utils.logger import logger

        # 1. Detect required roles with services
        logger.info("Step 1: Detecting required roles from module configurations")
        required_roles = self.detector.detect_required_roles(module_configs)

        logger.info(
            f"Detected {len(required_roles)} required roles",
            extra={
                "roles": [r.role_name for r in required_roles],
                "modules": list({r.required_by_module for r in required_roles}),
            },
        )

        # 2. Generate role definitions using LLM
        logger.info("Step 2: Generating role definitions with LLM-based policy generation")
        roles_yaml = self.generator.generate_roles_yaml(required_roles)

        logger.info(
            f"Generated roles.yaml with {len(roles_yaml.get('generatePolicies', {}))} policies "
            f"and {len(roles_yaml.get('generateRoles', {}))} roles"
        )

        # 3. Populate role references in module configs
        logger.info("Step 3: Populating role references in module configurations")
        updated_configs = self.populator.populate_references(
            module_configs, required_roles, organization, domain
        )

        logger.info(f"Updated {len(updated_configs)} module configurations with role references")

        # 4. Validate consistency
        logger.info("Step 4: Validating role configuration consistency")
        validation_result = self.validator.validate(updated_configs, roles_yaml)

        if not validation_result.is_valid:
            logger.error("Role validation failed", extra={"errors": validation_result.errors})

        if validation_result.warnings:
            logger.warning(
                "Role validation warnings", extra={"warnings": validation_result.warnings}
            )

        logger.info("Role processing completed successfully")

        return RoleProcessingResult(
            roles_yaml=roles_yaml,
            updated_configs=updated_configs,
            required_roles=required_roles,
            validation=validation_result,
        )
