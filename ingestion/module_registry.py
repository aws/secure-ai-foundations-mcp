# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from loguru import logger

from app.utils.repo_utils import get_node_package_name
from app.utils.utils import safe_read_text


@dataclass
class ModuleInfo:
    """Information about a Secure AI Foundations module"""

    package_name: str
    path: str
    capabilities: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    config_schema: dict | None = None
    readme_content: str = ""
    aws_services: list[str] = field(default_factory=list)


class ModuleRegistry:
    """Registry for all Secure AI Foundations modules with their capabilities and metadata"""

    def __init__(self, repo_location: str):
        self.repo_location = repo_location
        self.modules: dict[str, ModuleInfo] = {}

    def scan_repository(self) -> None:
        """Scan the Secure AI Foundations repository and build the module registry"""
        packages_dir = Path(self.repo_location) / "packages"
        if not packages_dir.exists():
            logger.error(f"Packages directory not found: {packages_dir}")
            return

        # Scan apps directory
        apps_dir = packages_dir / "apps"
        if apps_dir.exists():
            self._scan_directory(apps_dir)

        logger.info(f"Scanned {len(self.modules)} modules")

    def _scan_directory(self, directory: Path) -> None:
        """Scan a directory for Secure AI Foundations modules"""
        for item in directory.iterdir():
            if item.is_dir():
                if self._is_module_directory(item):
                    try:
                        module_info = self._extract_module_info(item)
                        self.modules[module_info.package_name] = module_info
                    except Exception as e:
                        logger.warning(f"Failed to process module {item}: {e}")
                else:
                    self._scan_directory(item)

    def _is_module_directory(self, path: Path) -> bool:
        """Check if directory contains a Secure AI Foundations module"""
        return (path / "package.json").exists()

    def _extract_module_info(self, module_path: Path) -> ModuleInfo:
        """Extract information from a module directory"""
        # Store current module path for use in extraction methods
        self._current_module_path = str(module_path)

        try:
            package_name = get_node_package_name(str(module_path))
        except Exception:
            package_name = module_path.name

        # Read config schema
        config_schema = None
        schema_path = module_path / "lib" / "config-schema.json"
        if schema_path.exists():
            try:
                config_schema = json.loads(schema_path.read_text(encoding="utf-8"))
            except Exception as e:
                logger.warning(f"Failed to read schema {schema_path}: {e}")

        # Read README
        readme_content = ""
        for readme_name in ["README.md", "readme.md"]:
            readme_path = module_path / readme_name
            if readme_path.exists():
                readme_content = safe_read_text(readme_path)
                break

        # Extract metadata using module-specific logic
        capabilities = self._extract_capabilities(readme_content)
        aws_services = self._extract_aws_services(readme_content)
        dependencies = self._extract_dependencies(module_path)

        return ModuleInfo(
            package_name=package_name,
            path=str(module_path),
            capabilities=capabilities,
            dependencies=dependencies,
            config_schema=config_schema,
            readme_content=readme_content,
            aws_services=aws_services,
        )

    def _extract_capabilities(self, readme_content: str) -> list[str]:
        """Extract capabilities from README content and module category"""
        capabilities = []

        # Extract from module path/category
        module_path = getattr(self, "_current_module_path", "")
        if "/datalake/" in module_path:
            capabilities.extend(["data lake", "storage", "s3"])
        elif "/analytics/" in module_path:
            capabilities.extend(["analytics", "visualization", "reporting"])
        elif "/governance/" in module_path:
            capabilities.extend(["governance", "compliance", "security"])
        elif "/ai/" in module_path:
            capabilities.extend(["machine learning", "ai", "data science"])
        elif "/dataops/" in module_path:
            capabilities.extend(["data operations", "etl", "data processing"])
        elif "/utility/" in module_path:
            capabilities.extend(["utility", "infrastructure", "networking"])
        elif "/core/" in module_path:
            capabilities.extend(["core", "foundation", "bootstrap"])

        return capabilities

    def _extract_aws_services(self, readme_content: str) -> list[str]:
        """Extract AWS services from dependencies and module name"""
        services = []

        # Map module names to AWS services
        module_path = getattr(self, "_current_module_path", "")
        module_name = module_path.split("/")[-1] if module_path else ""

        service_mapping = {
            "datalake": ["S3", "GLUE", "LAKEFORMATION"],
            "athena": ["ATHENA", "S3"],
            "quicksight": ["QUICKSIGHT"],
            "opensearch": ["OPENSEARCH"],
            "datawarehouse": ["REDSHIFT", "S3"],
            "sagemaker": ["SAGEMAKER"],
            "sm-studio": ["SAGEMAKER"],
            "sm-notebook": ["SAGEMAKER"],
            "bedrock": ["BEDROCK"],
            "glue-catalog": ["GLUE"],
            "lakeformation": ["LAKEFORMATION"],
            "datazone": ["DATAZONE"],
            "audit": ["CLOUDTRAIL", "CLOUDWATCH"],
            "macie": ["MACIE"],
            "roles": ["IAM"],
            "ec2": ["EC2"],
            "eventbridge": ["EVENTBRIDGE"],
            "datasync": ["DATASYNC"],
            "sftp": ["TRANSFER"],
            "m2m-api": ["APIGATEWAY", "LAMBDA"],
            "dataops-lambda": ["LAMBDA"],
            "dataops-stepfunction": ["STEPFUNCTIONS"],
            "dataops-crawler": ["GLUE"],
            "dataops-databrew": ["DATABREW"],
            "dataops-dms": ["DMS"],
            "dataops-dynamodb": ["DYNAMODB"],
            "dataops-nifi": ["EC2", "ECS"],
        }

        for key, aws_services in service_mapping.items():
            if key in module_name:
                services.extend(aws_services)
                break

        return services

    def _extract_dependencies(self, module_path: Path) -> list[str]:
        """Extract module dependencies from package.json"""
        dependencies = []
        package_json_path = module_path / "package.json"

        if package_json_path.exists():
            try:
                package_data = json.loads(package_json_path.read_text())
                deps = package_data.get("dependencies", {})

                for dep_name in deps.keys():
                    if dep_name.startswith("@aws-mdaa/"):
                        dependencies.append(dep_name)

            except Exception as e:
                logger.warning(f"Failed to read package.json {package_json_path}: {e}")

        return dependencies

    def get_module_info(self, module_name: str) -> ModuleInfo | None:
        """
        Get information for a specific module by name.
        Handles mapping from user-friendly names (e.g., 'data-lake', 'athena')
        to actual module names (e.g., '@aws-mdaa/datalake', '@aws-mdaa/athena-workgroup')
        """
        # Normalize the input name
        normalized_name = module_name.lower().strip()

        # Try exact match first
        if module_name in self.modules:
            return self.modules[module_name]

        # Common name mappings from user-friendly to actual module names
        name_mappings = {
            "data-lake": "datalake",
            "datalake": "datalake",
            "s3": "datalake",  # S3 is part of datalake module
            "athena": "athena-workgroup",
            "lakeformation": "lakeformation-settings",
            "lake-formation": "lakeformation-settings",
            "governance": "lakeformation-access-control",
            "glue": "glue-catalog",
            "glue-catalog": "glue-catalog",
            "quicksight": "quicksight",
            "opensearch": "opensearch",
            "redshift": "datawarehouse",
            "datawarehouse": "datawarehouse",
            "sagemaker": "sm-studio",
            "sm-studio": "sm-studio",
            "bedrock": "bedrock-settings",
            "datazone": "datazone",
            "audit": "audit-trail",
            "audit-trail": "audit-trail",
            "macie": "macie",
            "roles": "roles",
            "bootstrap": "bootstrap",
        }

        # Try mapping
        if normalized_name in name_mappings:
            mapped_name = name_mappings[normalized_name]
            full_name = f"@aws-mdaa/{mapped_name}"
            if full_name in self.modules:
                return self.modules[full_name]

        # Try with @aws-mdaa/ prefix directly
        full_name = f"@aws-mdaa/{normalized_name}"
        if full_name in self.modules:
            return self.modules[full_name]

        # Try partial match (search in package names)
        for pkg_name, module_info in self.modules.items():
            pkg_lower = pkg_name.lower()
            # Match if the normalized name appears in the package name
            if normalized_name in pkg_lower or pkg_lower.endswith(f"/{normalized_name}"):
                return module_info

        return None

    def get_modules_by_capability(self, capability: str) -> list[ModuleInfo]:
        """Get modules that provide a specific capability"""
        matching_modules = []
        for module_info in self.modules.values():
            if any(capability.lower() in cap.lower() for cap in module_info.capabilities):
                matching_modules.append(module_info)
        return matching_modules

    def get_modules_by_aws_service(self, service: str) -> list[ModuleInfo]:
        """Get modules that use a specific AWS service"""
        matching_modules = []
        for module_info in self.modules.values():
            if service.upper() in module_info.aws_services:
                matching_modules.append(module_info)
        return matching_modules

    def search_modules(self, query: str) -> list[ModuleInfo]:
        """Search modules by query string"""
        query_lower = query.lower()
        matching_modules = []

        for module_info in self.modules.values():
            searchable_text = (
                module_info.package_name
                + " "
                + " ".join(module_info.capabilities)
                + " "
                + module_info.readme_content
            ).lower()

            if query_lower in searchable_text:
                matching_modules.append(module_info)

        return matching_modules

    def get_mdaa_modules(self, repo_path: str = None) -> list[ModuleInfo]:
        """Get list of all Secure AI Foundations modules by scanning the repository.

        Walks ``<repo_path>/packages/apps`` for ``package.json`` files whose
        ``name`` begins with ``@aws-mdaa`` using pure Python. This deliberately
        avoids invoking a shell: ``repo_path`` may originate from the
        ``MDAA_REPO_LOCATION`` env var or a caller-supplied argument, so
        interpolating it into a shell command string would be a command
        injection sink (CWE-78).
        """
        if repo_path is None:
            repo_path = os.environ.get("MDAA_REPO_LOCATION", "")
        if not repo_path:
            logger.error(
                "MDAA_REPO_LOCATION is not set; point it at a local Secure AI Foundations checkout"
            )
            return []

        apps_dir = Path(repo_path) / "packages" / "apps"
        if not apps_dir.is_dir():
            logger.error(f"Apps directory not found: {apps_dir}")
            return []

        modules = []
        seen_names: set[str] = set()
        try:
            for package_json in sorted(apps_dir.rglob("package.json")):
                try:
                    package_data = json.loads(package_json.read_text())
                except Exception as e:
                    logger.warning(f"Failed to parse {package_json}: {e}")
                    continue

                module_name = package_data.get("name", "")
                if not module_name.startswith("@aws-mdaa") or module_name in seen_names:
                    continue
                seen_names.add(module_name)

                try:
                    module_info = self._extract_module_info(package_json.parent)
                    modules.append(module_info)
                except Exception as e:
                    logger.warning(f"Failed to extract info for {module_name}: {e}")

            return modules
        except Exception as e:
            logger.error(f"Error getting modules: {e}")
            return []

    def _find_module_directory(self, repo_path: str, module_name: str) -> Path | None:
        """Find the directory for a given module name"""
        apps_dir = Path(repo_path) / "packages" / "apps"

        for item in apps_dir.rglob("package.json"):
            try:
                package_data = json.loads(item.read_text())
                if package_data.get("name") == module_name:
                    return item.parent
            except Exception:
                continue

        return None

    def get_all_capabilities(self) -> list[str]:
        """Get all unique capabilities across all modules"""
        capabilities = set()
        for module_info in self.modules.values():
            capabilities.update(module_info.capabilities)
        return sorted(capabilities)

    def get_all_aws_services(self) -> list[str]:
        """Get all unique AWS services used across all modules"""
        services = set()
        for module_info in self.modules.values():
            services.update(module_info.aws_services)
        return sorted(services)
