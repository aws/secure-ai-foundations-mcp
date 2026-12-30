# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Custom Configuration Builder for Secure AI Foundations

This module builds complete Secure AI Foundations configurations from scratch when no starter kit matches.
It combines:
1. Module selection based on requirements analysis
2. Dependency resolution to include all required modules
3. Schema-based configuration generation
4. Placeholder resolution for deployment-ready configs

The builder produces a complete mdaa.yaml file with all required modules.
"""

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from loguru import logger

from app.engines.dependency_resolver import DependencyResolutionResult, DependencyResolver
from app.engines.llm_policy_generator import LLMPolicyGenerator
from app.engines.roles_dependency_handler import RoleGenerationError, RolesDependencyHandler
from app.engines.schema_config_generator import (
    ConfigGenerationResult,
    SchemaConfigGenerator,
)
from app.utils.metrics_tracker import ErrorCategory, get_metrics_tracker
from app.utils.module_constants import is_internal_module
from app.utils.utils import resolve_within_base
from app.validation.placeholder_resolver import PlaceholderResolver
from ingestion.module_index import ModuleIndex
from ingestion.schema_manager import SchemaManager

# Module keys become file names (<module_key>.yaml) and dependent-config path
# components. A poisoned module index or injected dependency could otherwise
# supply a name like "../evil" or "/tmp/evil" that escapes the output
# directory on write (CWE-22).
_SAFE_MODULE_KEY_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")


@dataclass
class CustomConfigBuildResult:
    """Result of custom configuration building"""

    config_path: str
    modules_included: list[str]
    dependency_resolution: DependencyResolutionResult
    config_generation: ConfigGenerationResult
    placeholders_resolved: int
    unresolved_placeholders: list[str] = field(default_factory=list)
    required_user_inputs: list[dict[str, str]] = field(default_factory=list)
    success: bool = True
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class CustomConfigBuilder:
    """
    Custom Configuration Builder

    Builds complete Secure AI Foundations configurations from scratch by:
    - Selecting modules based on requirements
    - Resolving all dependencies
    - Generating configurations from schemas
    - Resolving placeholders
    - Producing deployment-ready mdaa.yaml
    """

    def __init__(
        self,
        module_index: ModuleIndex,
        schema_manager: SchemaManager,
        output_dir: str = "generated_config",
    ):
        """
        Initialize the custom config builder

        Args:
            module_index: Initialized ModuleIndex instance
            schema_manager: Initialized SchemaManager instance
            output_dir: Directory to write generated configurations
        """
        self.module_index = module_index
        self.schema_manager = schema_manager
        self.output_dir = Path(output_dir)

        # Initialize sub-components
        self.schema_generator = SchemaConfigGenerator(schema_manager)
        self.dependency_resolver = DependencyResolver(module_index)

        # Initialize LLM-based roles dependency handler
        self.roles_handler = self._initialize_roles_handler()

    def _initialize_roles_handler(self) -> RolesDependencyHandler | None:
        """
        Initialize the roles dependency handler with AWS Bedrock LLM client.

        Returns:
            RolesDependencyHandler instance or None if Bedrock not configured
        """
        try:
            # Get AWS region from environment
            aws_region = os.environ.get(
                "AWS_REGION", os.environ.get("AWS_DEFAULT_REGION", "us-east-1")
            )

            # Initialize AWS Bedrock client
            try:
                import boto3

                llm_client = boto3.client("bedrock-runtime", region_name=aws_region)
                logger.info(f"Initialized AWS Bedrock client in region {aws_region}")
            except Exception as e:
                logger.error(f"Failed to initialize Bedrock client: {e}")
                logger.warning(
                    "IAM roles will not be automatically generated. "
                    "Ensure AWS credentials are configured and you have Bedrock access."
                )
                return None

            # Get sample configs path
            sample_configs_path = os.environ.get(
                "MDAA_SAMPLE_CONFIGS_PATH", ".cache/mdaa_repo/packages/samples"
            )

            # Get model name from environment
            model = os.environ.get("MDAA_LLM_MODEL")
            if not model:
                logger.error("MDAA_LLM_MODEL environment variable not set")
                return None

            # Initialize LLM policy generator
            llm_generator = LLMPolicyGenerator(llm_client, sample_configs_path, model=model)

            # Initialize roles dependency handler
            roles_handler = RolesDependencyHandler(
                self.schema_manager, self.module_index, llm_generator
            )

            logger.info("Successfully initialized RolesDependencyHandler with Bedrock")
            return roles_handler

        except Exception as e:
            logger.error(f"Failed to initialize roles dependency handler: {e}")
            logger.warning("IAM roles will not be automatically generated")
            return None

    def build_configuration(
        self,
        required_modules: list[str],
        organization: str,
        environment: str = "dev",
        user_values: dict[str, dict[str, Any]] | None = None,
        region: str = "default",
        account_id: str = "default",
        placeholder_values: dict[str, str] | None = None,
    ) -> CustomConfigBuildResult:
        """
        Build a complete configuration from scratch

        Args:
            required_modules: List of required module names
            organization: Organization name for resource naming
            environment: Environment name (dev, staging, prod)
            user_values: Optional user-provided values for module schema configs
                (mapping module name -> {field: value})
            region: AWS region (``default`` = use the environment default, valid Secure AI Foundations)
            account_id: AWS account ID (``default`` = use the environment default)
            placeholder_values: Optional flat mapping of real user-supplied values
                (e.g. {"vpc_id": "vpc-...", "subnet_id": "subnet-..."}) used to
                resolve required external-infra placeholders

        Returns:
            CustomConfigBuildResult with build status and output path
        """
        # Start metrics tracking
        metrics = get_metrics_tracker()
        timer_id = f"config_build_{organization}_{environment}"
        metrics.start_timer(timer_id)

        logger.info(
            f"Building custom configuration for {len(required_modules)} modules "
            f"(org: {organization}, env: {environment})..."
        )
        logger.info(f"Required modules: {required_modules}")

        errors = []
        warnings = []

        try:
            # Step 1: Resolve dependencies
            logger.info("Step 1: Resolving module dependencies...")
            dep_result = self.dependency_resolver.resolve_dependencies(
                required_modules, include_transitive=True
            )

            # Filter out warnings about internal modules (don't mutate dep_result)
            # Warnings are messages that may contain module names
            filtered_warnings = []
            for warning in dep_result.warnings:
                # Check if warning message contains any internal module references
                # Extract module names from warning message and check if they're all internal
                if "missing dependencies:" in warning.lower():
                    # Parse module names from the warning message
                    # Format: "Found X missing dependencies: module1, module2, ..."
                    # Use rsplit with maxsplit=1 to handle multiple colons correctly
                    parts = warning.rsplit(":", 1)
                    if len(parts) > 1:
                        module_names = [m.strip() for m in parts[1].split(",")]
                        # Only skip if ALL mentioned modules are internal
                        if all(is_internal_module(name) for name in module_names):
                            logger.debug(f"Ignoring internal module warning: {warning}")
                            continue

                filtered_warnings.append(warning)

            # Only fail if there are actual deployable modules missing
            if dep_result.missing_dependencies:
                # Check if missing dependencies are all internal modules
                deployable_missing = [
                    dep for dep in dep_result.missing_dependencies if not is_internal_module(dep)
                ]

                if deployable_missing:
                    errors.append(f"Missing deployable modules: {', '.join(deployable_missing)}")
                    logger.error(f"Missing deployable dependencies: {deployable_missing}")
                else:
                    logger.info("All missing dependencies are internal modules (ignored)")

            # Use filtered warnings instead of mutating dep_result
            warnings.extend(filtered_warnings)

            # Use ordered modules (includes dependencies)
            all_modules = dep_result.ordered_modules
            logger.info(f"Resolved {len(all_modules)} modules (including dependencies)")
            logger.info(f"Module deployment order: {all_modules}")

            # Step 2: Generate configurations from schemas
            logger.info("Step 2: Generating module configurations from schemas...")
            config_result = self.schema_generator.generate_configs_for_modules(
                all_modules, user_values=user_values, include_optional=False
            )

            if not config_result.success:
                errors.extend(config_result.errors)
                logger.error(f"Configuration generation errors: {config_result.errors}")

            warnings.extend(config_result.warnings)

            # Step 2.5: Process IAM roles dependencies
            roles_yaml_content = None
            if self.roles_handler:
                logger.info("Step 2.5: Processing IAM roles dependencies...")
                try:
                    role_result = self.roles_handler.process_roles(
                        config_result.module_configs, organization, domain="shared"
                    )

                    # Update module configs with role references
                    config_result.module_configs = role_result.updated_configs
                    roles_yaml_content = role_result.roles_yaml

                    # Add validation results
                    if not role_result.validation.is_valid:
                        errors.extend(role_result.validation.errors)
                    warnings.extend(role_result.validation.warnings)

                    logger.info(
                        f"Processed {len(role_result.required_roles)} IAM roles, "
                        f"generated {len(role_result.roles_yaml.get('generateRoles', {}))} role definitions"
                    )

                except RoleGenerationError as e:
                    # A broken role->policy linkage would ship roles with no
                    # permissions. Surface it as a hard error, never a warning.
                    logger.error(f"IAM role generation failed: {e}", exc_info=True)
                    errors.append(f"IAM role generation failed: {str(e)}")

                except Exception as e:
                    # Role references never got populated into module_configs
                    # (the assignment above is skipped), so this must count as a
                    # hard failure like the RoleGenerationError branch above —
                    # otherwise success stays True while shipping roles with
                    # missing/incorrect permissions.
                    logger.error(f"Failed to process IAM roles: {e}", exc_info=True)
                    errors.append(f"IAM roles processing failed: {str(e)}")
            else:
                logger.info("Step 2.5: Skipping IAM roles processing (no LLM configured)")

            # Step 3: Build mdaa.yaml structure
            logger.info("Step 3: Building mdaa.yaml structure...")
            mdaa_config = self._build_mdaa_yaml(
                config_result,
                organization,
                environment,
                roles_yaml_content,
                region=region,
                account_id=account_id,
            )
            logger.info(
                f"Built mdaa.yaml with {len(mdaa_config.get('modules', {}))} module configs"
            )

            # Step 4: Write configuration to file
            logger.info("Step 4: Writing configuration to file...")
            config_path = self._write_config_file(mdaa_config, organization, environment)
            logger.info(f"Configuration written to: {config_path}")

            # Step 4.5: Write roles.yaml if generated
            if roles_yaml_content:
                logger.info("Step 4.5: Writing roles.yaml file...")
                roles_path = self.output_dir / "iam" / "roles.yaml"
                roles_path.parent.mkdir(parents=True, exist_ok=True)

                with open(roles_path, "w") as f:
                    yaml.dump(roles_yaml_content, f, default_flow_style=False, sort_keys=False)

                logger.info(f"Roles configuration written to: {roles_path}")

            # NOTE: Role references in module configs are populated STRUCTURALLY
            # by the RolesDependencyHandler's RoleReferencePopulator (Step 2.5),
            # which mutates the parsed config dicts with correct
            # ``generated-role-id:`` / SSM references. Those dicts are the source
            # of truth written to disk in Step 3, so no post-hoc text rewriting
            # of the emitted YAML is needed (or safe).

            # Step 5: Resolve placeholders
            logger.info("Step 5: Resolving placeholders...")
            placeholder_resolver = PlaceholderResolver(
                organization=organization,
                environment=environment,
                region=region,
                account_id=account_id,
            )

            resolution_result = placeholder_resolver.resolve_in_directory(
                self.output_dir, custom_values=placeholder_values, pattern="*.yaml"
            )

            placeholders_resolved = resolution_result.get("placeholders_resolved", 0)
            unresolved_placeholders = resolution_result.get("unresolved_placeholders", [])

            logger.info(
                f"Placeholder resolution: "
                f"resolved {placeholders_resolved}, "
                f"unresolved {len(unresolved_placeholders)}"
            )

            if unresolved_placeholders:
                warnings.append(
                    f"Found {len(unresolved_placeholders)} unresolved placeholders: "
                    f"{', '.join(unresolved_placeholders[:5])}"
                )
                logger.warning(f"Unresolved placeholders: {unresolved_placeholders}")

            # Step 6: Validate final configuration
            logger.info("Step 6: Validating final configuration...")
            validation_result = placeholder_resolver.validate_resolution(
                self.output_dir, pattern="*.yaml"
            )

            logger.info(f"Validation result: {validation_result['message']}")

            # Surface external identifiers the user must still provide (VPC,
            # subnet, KMS ARN, model id, etc.). These are NOT fabricated - the
            # config is "structurally built" but cannot deploy until supplied.
            required_user_inputs = validation_result.get("required_user_inputs", [])
            if required_user_inputs:
                labels = [r["placeholder"] for r in required_user_inputs]
                warnings.append(
                    f"{len(required_user_inputs)} real value(s) required from user "
                    f"before deploy: {', '.join(labels[:5])}"
                )
                logger.warning(f"Required user inputs: {labels}")

            if not validation_result["is_valid"] and not validation_result.get(
                "structurally_resolved", False
            ):
                warnings.append(validation_result["message"])
                logger.warning(f"Validation warning: {validation_result['message']}")

            success = len(errors) == 0 and dep_result.success and config_result.success

            # Stop timer and record metrics
            duration_ms = metrics.stop_timer(timer_id)

            error_category = None
            error_message = None
            if not success:
                if not dep_result.success:
                    error_category = ErrorCategory.DEPENDENCY_ERROR
                    error_message = "; ".join(errors[:3])
                elif not config_result.success:
                    error_category = ErrorCategory.CONFIGURATION_ERROR
                    error_message = "; ".join(errors[:3])

            metrics.record_config_generation(
                success=success,
                duration_ms=duration_ms,
                modules_count=len(all_modules),
                error_category=error_category,
                error_message=error_message,
            )

            logger.info(
                f"Custom configuration build complete. "
                f"Success: {success}, "
                f"Modules: {len(all_modules)}, "
                f"Placeholders resolved: {placeholders_resolved}, "
                f"Errors: {len(errors)}, "
                f"Warnings: {len(warnings)}, "
                f"Duration: {duration_ms:.2f}ms"
            )

            if success:
                logger.info(f"✓ Configuration successfully built at: {config_path}")
            else:
                logger.error(f"✗ Configuration build failed with {len(errors)} error(s)")

            return CustomConfigBuildResult(
                config_path=str(config_path),
                modules_included=all_modules,
                dependency_resolution=dep_result,
                config_generation=config_result,
                placeholders_resolved=placeholders_resolved,
                unresolved_placeholders=unresolved_placeholders,
                required_user_inputs=required_user_inputs,
                success=success,
                errors=errors,
                warnings=warnings,
            )

        except Exception as e:
            # Stop timer and record failure
            duration_ms = metrics.stop_timer(timer_id)
            metrics.record_config_generation(
                success=False,
                duration_ms=duration_ms,
                error_category=ErrorCategory.UNKNOWN_ERROR,
                error_message=str(e),
            )
            logger.error(f"Configuration build failed with exception: {e}", exc_info=True)
            raise

    def _build_mdaa_yaml(
        self,
        config_result: ConfigGenerationResult,
        organization: str,
        environment: str,
        roles_yaml_content: dict[str, Any] | None = None,
        region: str = "default",
        account_id: str = "default",
    ) -> dict[str, Any]:
        """
        Build the mdaa.yaml structure from module configs following Secure AI Foundations patterns

        Creates a hierarchical structure with domains, environments, and modules.
        Module configs are written to separate files organized by category.

        Args:
            config_result: Configuration generation result
            organization: Organization name
            environment: Environment name
            roles_yaml_content: Optional roles.yaml content to include IAM roles module
            region: AWS region for the config (``default`` when the user did not
                provide one - a valid Secure AI Foundations value meaning "use the env default")
            account_id: AWS account id for the environment (``default`` when not provided)

        Returns:
            Dictionary representing mdaa.yaml structure
        """
        # Categorize modules by type
        categorized_modules = self._categorize_modules(config_result.module_configs)

        # Add IAM roles module if roles were generated
        if roles_yaml_content:
            # Create a synthetic module config for IAM roles
            from app.engines.schema_config_generator import ModuleConfig

            roles_module = ModuleConfig(
                module_name="@aws-mdaa/roles",
                config={},  # Config is in roles.yaml, not inline
            )

            # Add to governance category
            if "governance" not in categorized_modules:
                categorized_modules["governance"] = []
            categorized_modules["governance"].insert(0, roles_module)

            logger.info("Added IAM roles module to governance domain")

        # Build the main configuration structure following Secure AI Foundations pattern.
        # `region`/`account` fall back to the literal "default" (valid Secure AI Foundations,
        # meaning "use the environment/AWS-config default") when the user did
        # not supply real values.
        mdaa_config = {
            "region": region or "default",
            "tag_configs": ["./tags.yaml"],
            "organization": organization,
            "domains": {},
        }

        env_account = account_id or "default"

        # Create domains based on module categories
        for category, modules in categorized_modules.items():
            domain_name = category

            mdaa_config["domains"][domain_name] = {
                "environments": {environment: {"account": env_account, "modules": {}}}
            }

            # Add modules to the domain
            for module_config in modules:
                module_name = module_config.module_name
                module_key = module_name.replace("@aws-mdaa/", "")

                if not _SAFE_MODULE_KEY_PATTERN.match(module_key):
                    logger.error(
                        f"Rejecting module '{module_name}': derived key "
                        f"{module_key!r} is not a safe filename component "
                        "(possible path traversal from a poisoned module "
                        "index or injected dependency). Skipping this module."
                    )
                    continue

                # Build module entry with module_path
                module_entry = {"module_path": module_name}

                # If module has generated configuration, reference a separate config file.
                # When the generated config is empty (module has no required fields /
                # nothing was generated), omit module_configs entirely so the module
                # deploys with Secure AI Foundations defaults, matching how real kits omit it. We never
                # fall back to copying test fixtures with foreign sample references.
                if module_config.config:
                    config_file_path = f"./{category}/{module_key}.yaml"
                    module_entry["module_configs"] = [config_file_path]

                    # Write the module config to a separate file
                    self._write_module_config_file(
                        module_config.config, category, module_key, module_name
                    )
                else:
                    logger.info(
                        f"Module {module_name} has no generated config; "
                        f"omitting module_configs (will use Secure AI Foundations defaults)"
                    )

                mdaa_config["domains"][domain_name]["environments"][environment]["modules"][
                    module_key
                ] = module_entry

        # Create tags.yaml file
        self._write_tags_file(organization, environment)

        return mdaa_config

    def _categorize_modules(self, module_configs: list) -> dict[str, list]:
        """
        Categorize modules into domains based on their type

        Args:
            module_configs: List of ModuleConfig objects

        Returns:
            Dictionary mapping category names to lists of module configs
        """
        # Define module category mappings
        category_mapping = {
            # Analytics modules
            "athena": "analytics",
            "quicksight": "analytics",
            "redshift": "analytics",
            # Data modules
            "datalake": "data",
            "s3": "data",
            "glue-catalog": "data",
            # Governance modules
            "lakeformation": "governance",
            "roles": "governance",
            "audit": "governance",
            # DataOps modules
            "dataops": "dataops",
            "crawler": "dataops",
            # AI/ML modules
            "sagemaker": "ai",
            "bedrock": "ai",
            "datazone": "ai",
        }

        categorized = {}

        for module_config in module_configs:
            module_name = module_config.module_name.replace("@aws-mdaa/", "")

            # Determine category based on module name
            # Use longest match to handle overlapping patterns (e.g., "crawler-athena")
            category = "shared"  # default category
            best_match_len = 0
            for key, cat in category_mapping.items():
                if key in module_name and len(key) > best_match_len:
                    category = cat
                    best_match_len = len(key)

            if category not in categorized:
                categorized[category] = []

            categorized[category].append(module_config)

        return categorized

    def _write_module_config_file(
        self, config: dict[str, Any], category: str, module_key: str, module_name: str
    ) -> None:
        """
        Write a module's schema/role-generated configuration to a separate YAML file

        The generated ``config`` dict is the source of truth. It already contains
        the schema-derived fields plus any role references populated by the roles
        handler. We intentionally do NOT copy the module's ``test/test-config.yaml``
        fixture, because those fixtures reference sample resources from unrelated
        modules (e.g. ``sample-org-*`` ARNs, sample KMS keys, VPCs) that do not
        exist in the generated configuration and would break synth/deploy.

        Args:
            config: Module configuration dictionary (schema + role populated)
            category: Category/domain name (e.g., 'analytics', 'data')
            module_key: Module key name (e.g., 'athena-workgroup')
            module_name: Full module name (e.g., '@aws-mdaa/athena-workgroup')
        """
        # Create category directory
        category_dir = self.output_dir / category
        category_dir.mkdir(parents=True, exist_ok=True)

        # Defense in depth: the caller already validates module_key
        # against a safe filename pattern, but re-verify containment here too
        # so this write path can never escape category_dir even if called
        # from elsewhere with an unvalidated key.
        config_path = resolve_within_base(category_dir / f"{module_key}.yaml", [category_dir])

        # Write the schema/role-generated config as the source of truth
        with open(config_path, "w", encoding="utf-8") as f:
            yaml.dump(config, f, default_flow_style=False, sort_keys=False, allow_unicode=True)
        logger.info(f"Generated config for {module_name} written to: {config_path}")

    def _write_tags_file(self, organization: str, environment: str) -> None:
        """
        Write a default tags.yaml file

        Args:
            organization: Organization name
            environment: Environment name
        """
        tags = {"Organization": organization, "Environment": environment, "ManagedBy": "MDAA"}

        tags_path = self.output_dir / "tags.yaml"
        with open(tags_path, "w", encoding="utf-8") as f:
            yaml.dump(tags, f, default_flow_style=False, sort_keys=False, allow_unicode=True)

        logger.debug(f"Tags file written to: {tags_path}")

    def _write_config_file(
        self, mdaa_config: dict[str, Any], organization: str, environment: str
    ) -> Path:
        """
        Write the configuration to a YAML file

        Args:
            mdaa_config: Configuration dictionary
            organization: Organization name
            environment: Environment name

        Returns:
            Path to the written file
        """
        # Create output directory if it doesn't exist
        self.output_dir.mkdir(parents=True, exist_ok=True)

        # Always use mdaa.yaml as the filename
        filename = "mdaa.yaml"
        config_path = self.output_dir / filename

        # Write YAML file
        with open(config_path, "w", encoding="utf-8") as f:
            yaml.dump(mdaa_config, f, default_flow_style=False, sort_keys=False, allow_unicode=True)

        logger.info(f"Configuration written to: {config_path}")

        return config_path

    def build_from_requirements(
        self,
        requirements: dict[str, Any],
        organization: str,
        environment: str = "dev",
        user_values: dict[str, dict[str, Any]] | None = None,
        region: str = "default",
        account_id: str = "default",
        placeholder_values: dict[str, str] | None = None,
    ) -> CustomConfigBuildResult:
        """
        Build configuration from structured requirements

        This is a convenience method that first resolves requirements to modules,
        then builds the configuration.

        Args:
            requirements: Structured requirements dictionary
            organization: Organization name
            environment: Environment name
            user_values: Optional user-provided values
            region: AWS region
            account_id: AWS account ID

        Returns:
            CustomConfigBuildResult
        """
        # Note: This method assumes requirements have already been resolved to
        # modules by the caller (e.g. starter_kits._resolve_modules_for_requirement).
        # Extract module names from requirements if available.
        required_modules = requirements.get("required_modules", [])

        if not required_modules:
            logger.warning("No required modules found in requirements")
            return CustomConfigBuildResult(
                config_path="",
                modules_included=[],
                dependency_resolution=None,
                config_generation=None,
                placeholders_resolved=0,
                success=False,
                errors=["No required modules found in requirements"],
            )

        return self.build_configuration(
            required_modules=required_modules,
            organization=organization,
            environment=environment,
            user_values=user_values,
            region=region,
            account_id=account_id,
            placeholder_values=placeholder_values,
        )

    def get_required_user_values(self, module_names: list[str]) -> dict[str, list[str]]:
        """
        Get the required user values for a list of modules

        This helps users understand what values they need to provide.

        Args:
            module_names: List of module names

        Returns:
            Dictionary mapping module names to lists of required field names
        """
        required_values = {}

        for module_name in module_names:
            required_fields = self.schema_generator.get_required_fields(module_name)
            if required_fields:
                required_values[module_name] = required_fields

        return required_values

    def validate_user_values(
        self, module_names: list[str], user_values: dict[str, dict[str, Any]]
    ) -> dict[str, list[str]]:
        """
        Validate that user values cover all required fields

        Args:
            module_names: List of module names
            user_values: User-provided values

        Returns:
            Dictionary mapping module names to lists of missing required fields
        """
        missing_values = {}

        for module_name in module_names:
            required_fields = self.schema_generator.get_required_fields(module_name)
            module_user_values = user_values.get(module_name, {})

            missing = [field for field in required_fields if field not in module_user_values]

            if missing:
                missing_values[module_name] = missing

        return missing_values
