# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""End-to-end workflow tests for Secure AI Foundations Configuration Server."""

import tempfile
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from app.tools.config_generator import generate_config
from app.tools.config_validator import validate_config
from app.tools.requirements import analyze_requirements
from app.tools.starter_kits import get_starter_kits


@pytest.mark.skip(reason="E2E test needs refactoring for new implementation")
@pytest.mark.asyncio
async def test_simple_workflow_data_lake_to_starter_kits():
    """
    Test simple workflow: user asks for data lake → system recommends starter kits.

    This tests the basic conversational flow where a user provides a simple,
    high-level requirement and the system responds with relevant starter kit
    recommendations.

    Requirements: 11.1, 11.2, 12.1
    """
    # Step 1: User asks for a data lake
    user_request = "I need a data lake for storing and analyzing data"

    # Step 2: System analyzes requirements
    with patch("app.tools.requirements.RequirementsAnalyzer") as mock_analyzer_class:
        mock_analyzer = Mock()
        mock_analysis = Mock()
        mock_analysis.aws_services = ["S3", "GLUE", "ATHENA"]
        mock_analysis.use_cases = ["data_lake"]
        mock_analysis.complexity_level = Mock(value="low")

        mock_analyzer.analyze_requirements.return_value = mock_analysis
        mock_analyzer_class.return_value = mock_analyzer

        analysis_result = await analyze_requirements(user_request)

    # Verify analysis
    assert analysis_result["components"] == ["S3", "GLUE", "ATHENA"]
    assert analysis_result["use_case"] == "data_lake"
    assert analysis_result["complexity"] == "low"

    # Step 3: System recommends starter kits
    with patch("app.tools.starter_kits.load_prompt") as mock_load_prompt:
        mock_prompt_content = """
# Secure AI Foundations Starter Kits Catalog

## Data Lake

### Basic Datalake
**Description**: Foundational data lake with S3 storage and Glue catalog
**Use Cases**:
- Data storage and organization
- ETL processing
**Key Features**:
- S3 buckets for data storage
- Glue catalog for metadata management
**Best For**: Simple data lake implementations

### Governed Lakehouse
**Description**: Enterprise data lake with Lake Formation governance
**Use Cases**:
- Data governance and compliance
- Fine-grained access control
**Key Features**:
- Lake Formation integration
- Row and column-level security
**Best For**: Regulated industries requiring data governance
"""
        mock_load_prompt.return_value = mock_prompt_content

        starter_kits = await get_starter_kits(requirements=user_request)

    # Verify starter kits were returned
    assert isinstance(starter_kits, list)
    assert len(starter_kits) > 0

    # Verify starter kits have required fields
    for kit in starter_kits:
        assert "name" in kit
        assert "description" in kit

    # Verify relevant kits are included
    kit_names = [kit["name"] for kit in starter_kits]
    assert any("Datalake" in name or "Lakehouse" in name for name in kit_names)


@pytest.mark.skip(reason="E2E test needs refactoring for new implementation")
@pytest.mark.asyncio
async def test_complex_workflow_detailed_requirements_to_config():
    """
    Test complex workflow: user provides detailed requirements → system generates
    config with automatic validation.

    This tests the full workflow where a user provides specific, detailed requirements
    and the system generates a complete configuration with validation.

    Requirements: 11.1, 11.3, 12.2, 13.2
    """
    # Step 1: User provides detailed requirements
    detailed_requirements = """
    I need a complete data lake solution with:
    - Two S3 buckets for raw and processed data
    - A Glue crawler to transform data into tables
    - Lake Formation for fine-grained access control
    - Athena for querying the data
    """
    organization = "test-org"
    environment = "dev"

    with tempfile.TemporaryDirectory() as temp_dir:
        output_dir = Path(temp_dir) / "output"

        # Step 2: System analyzes requirements
        with patch("app.tools.requirements.RequirementsAnalyzer") as mock_analyzer_class:
            mock_analyzer = Mock()
            mock_analysis = Mock()
            mock_analysis.aws_services = ["S3", "GLUE", "LAKEFORMATION", "ATHENA"]
            mock_analysis.use_cases = ["data_lake", "governance"]
            mock_analysis.complexity_level = Mock(value="high")

            mock_analyzer.analyze_requirements.return_value = mock_analysis
            mock_analyzer_class.return_value = mock_analyzer

            analysis_result = await analyze_requirements(detailed_requirements)

        # Verify analysis captured complexity
        assert analysis_result["complexity"] == "high"
        assert len(analysis_result["components"]) >= 4

        # Step 3: System generates configuration
        with (
            patch("app.tools.config_generator.RequirementsAnalyzer") as mock_gen_analyzer_class,
            patch(
                "app.tools.config_generator.ConfigGenerationOrchestrator"
            ) as mock_orchestrator_class,
            patch("app.tools.config_generator._save_config_to_file"),
        ):
            # Mock analyzer for generation
            mock_gen_analyzer = Mock()
            mock_gen_analysis = Mock()
            mock_gen_analysis.aws_services = ["S3", "GLUE", "LAKEFORMATION", "ATHENA"]
            mock_gen_analyzer.analyze_requirements.return_value = mock_gen_analysis
            mock_gen_analyzer_class.return_value = mock_gen_analyzer

            # Mock orchestrator
            mock_orchestrator = Mock()
            mock_result = Mock()
            mock_result.success = True
            mock_result.config = {
                "organization": organization,
                "environment": environment,
                "version": "1.0.0",
                "domain": "data",
                "modules": [
                    {"path": "@aws-mdaa/s3-bucket", "config": {"bucketName": "raw-data"}},
                    {"path": "@aws-mdaa/s3-bucket", "config": {"bucketName": "processed-data"}},
                    {"path": "@aws-mdaa/glue-crawler", "config": {}},
                    {"path": "@aws-mdaa/lakeformation", "config": {}},
                    {"path": "@aws-mdaa/athena", "config": {}},
                ],
            }
            mock_result.validation_result = Mock(is_valid=True, issues=[], warnings=[])
            mock_result.metadata = Mock(
                generation_tier_used="schema",
                base_sample=None,
                match_score=0.0,
                sample_based_modules=[],
                schema_generated_modules=["@aws-mdaa/s3-bucket", "@aws-mdaa/glue-crawler"],
                warnings=[],
            )

            mock_orchestrator.generate_configuration.return_value = mock_result
            mock_orchestrator_class.return_value = mock_orchestrator

            # Generate configuration
            config_result = await generate_config(
                requirements=detailed_requirements,
                organization=organization,
                environment=environment,
                output_dir=str(output_dir),
            )

        # Step 4: Verify configuration was generated successfully
        assert config_result["status"] == "success"
        assert "config_path" in config_result
        assert "deployment_instructions" in config_result

        # Step 5: Verify automatic validation occurred
        assert "validation" in config_result
        assert config_result["validation"]["passed"] is True
        assert config_result["validation"]["errors"] == []

        # Step 6: Verify metadata shows appropriate generation
        assert "metadata" in config_result
        assert config_result["metadata"]["modules_count"] == 5
        assert config_result["metadata"]["generation_tier"] in ["sample", "schema", "hybrid"]


@pytest.mark.skip(reason="E2E test needs refactoring for new implementation")
@pytest.mark.asyncio
async def test_iterative_workflow_refine_requirements():
    """
    Test iterative workflow: user refines requirements → system generates custom config.

    This tests the workflow where a user starts with simple requirements, then
    provides more details iteratively, and the system generates a customized
    configuration based on the refined requirements.

    Requirements: 11.1, 12.2, 12.3, 12.4
    """
    # Step 1: User starts with simple requirement
    initial_request = "I need a data lake"

    # Step 2: System recommends starter kits
    with patch("app.tools.starter_kits.load_prompt") as mock_load_prompt:
        mock_prompt_content = """
# Secure AI Foundations Starter Kits Catalog

## Data Lake

### Basic Datalake
**Description**: Foundational data lake with S3 and Glue
**Use Cases**:
- Data storage
**Key Features**:
- S3 buckets
**Best For**: Simple implementations
"""
        mock_load_prompt.return_value = mock_prompt_content

        initial_kits = await get_starter_kits(requirements=initial_request)

    assert len(initial_kits) > 0

    # Step 3: User refines requirements with more details
    refined_request = """
    I need a data lake, but with specific requirements:
    - Three S3 buckets (raw, staging, processed)
    - Glue ETL jobs for data transformation
    - Data quality checks with Glue Data Quality
    - Athena workgroups for different teams
    """

    # Step 4: System analyzes refined requirements
    with patch("app.tools.requirements.RequirementsAnalyzer") as mock_analyzer_class:
        mock_analyzer = Mock()
        mock_analysis = Mock()
        mock_analysis.aws_services = ["S3", "GLUE", "ATHENA"]
        mock_analysis.use_cases = ["data_lake", "etl", "data_quality"]
        mock_analysis.complexity_level = Mock(value="medium")

        mock_analyzer.analyze_requirements.return_value = mock_analysis
        mock_analyzer_class.return_value = mock_analyzer

        refined_analysis = await analyze_requirements(refined_request)

    # Verify refined analysis shows increased complexity
    assert refined_analysis["complexity"] == "medium"
    assert len(refined_analysis["components"]) >= 3

    # Step 5: System generates custom configuration
    with tempfile.TemporaryDirectory() as temp_dir:
        output_dir = Path(temp_dir) / "output"

        with (
            patch("app.tools.config_generator.RequirementsAnalyzer") as mock_gen_analyzer_class,
            patch(
                "app.tools.config_generator.ConfigGenerationOrchestrator"
            ) as mock_orchestrator_class,
            patch("app.tools.config_generator._save_config_to_file"),
        ):
            # Mock analyzer
            mock_gen_analyzer = Mock()
            mock_gen_analysis = Mock()
            mock_gen_analysis.aws_services = ["S3", "GLUE", "ATHENA"]
            mock_gen_analyzer.analyze_requirements.return_value = mock_gen_analysis
            mock_gen_analyzer_class.return_value = mock_gen_analyzer

            # Mock orchestrator with custom config
            mock_orchestrator = Mock()
            mock_result = Mock()
            mock_result.success = True
            mock_result.config = {
                "organization": "test-org",
                "environment": "dev",
                "version": "1.0.0",
                "domain": "data",
                "modules": [
                    {"path": "@aws-mdaa/s3-bucket", "config": {"bucketName": "raw"}},
                    {"path": "@aws-mdaa/s3-bucket", "config": {"bucketName": "staging"}},
                    {"path": "@aws-mdaa/s3-bucket", "config": {"bucketName": "processed"}},
                    {"path": "@aws-mdaa/glue-etl", "config": {}},
                    {"path": "@aws-mdaa/glue-data-quality", "config": {}},
                    {"path": "@aws-mdaa/athena-workgroup", "config": {}},
                ],
            }
            mock_result.validation_result = Mock(is_valid=True, issues=[], warnings=[])
            mock_result.metadata = Mock(
                generation_tier_used="hybrid",
                base_sample="basic_datalake",
                match_score=0.75,
                sample_based_modules=["@aws-mdaa/s3-bucket"],
                schema_generated_modules=["@aws-mdaa/glue-data-quality"],
                warnings=[],
            )

            mock_orchestrator.generate_configuration.return_value = mock_result
            mock_orchestrator_class.return_value = mock_orchestrator

            # Generate custom configuration
            custom_config = await generate_config(
                requirements=refined_request,
                organization="test-org",
                environment="dev",
                output_dir=str(output_dir),
            )

        # Step 6: Verify custom configuration was generated
        assert custom_config["status"] == "success"
        assert custom_config["metadata"]["modules_count"] == 6

        # Verify it's a custom/hybrid configuration
        assert custom_config["metadata"]["generation_tier"] in ["hybrid", "schema"]


@pytest.mark.skip(reason="E2E test needs refactoring for new implementation")
@pytest.mark.asyncio
async def test_validation_workflow_generate_validate_report():
    """
    Test validation workflow: user generates config → system validates it → reports results.

    This tests the workflow where a configuration is generated and then validated,
    with both success and failure scenarios.

    Requirements: 13.2, 12.1, 12.2
    """
    with tempfile.TemporaryDirectory() as temp_dir:
        output_dir = Path(temp_dir) / "output"
        output_dir.mkdir(parents=True)

        # Step 1: Generate a configuration
        requirements = "I need S3 buckets and Glue for a data lake"
        organization = "test-org"

        with (
            patch("app.tools.config_generator.RequirementsAnalyzer") as mock_analyzer_class,
            patch(
                "app.tools.config_generator.ConfigGenerationOrchestrator"
            ) as mock_orchestrator_class,
            patch("app.tools.config_generator._save_config_to_file"),
        ):
            # Mock analyzer
            mock_analyzer = Mock()
            mock_analysis = Mock()
            mock_analysis.aws_services = ["S3", "GLUE"]
            mock_analyzer.analyze_requirements.return_value = mock_analysis
            mock_analyzer_class.return_value = mock_analyzer

            # Mock orchestrator
            mock_orchestrator = Mock()
            mock_result = Mock()
            mock_result.success = True
            mock_result.config = {
                "organization": organization,
                "environment": "dev",
                "version": "1.0.0",
                "domain": "data",
                "modules": [
                    {"path": "@aws-mdaa/s3-bucket", "config": {"bucketName": "data-lake"}},
                    {"path": "@aws-mdaa/glue-catalog", "config": {}},
                ],
            }
            mock_result.validation_result = Mock(is_valid=True, issues=[], warnings=[])
            mock_result.metadata = Mock(
                generation_tier_used="sample",
                base_sample="basic_datalake",
                match_score=0.9,
                sample_based_modules=["@aws-mdaa/s3-bucket", "@aws-mdaa/glue-catalog"],
                schema_generated_modules=[],
                warnings=[],
            )

            mock_orchestrator.generate_configuration.return_value = mock_result
            mock_orchestrator_class.return_value = mock_orchestrator

            # Generate config
            gen_result = await generate_config(
                requirements=requirements,
                organization=organization,
                environment="dev",
                output_dir=str(output_dir),
            )

        # Verify generation succeeded
        assert gen_result["status"] == "success"
        config_path = gen_result["config_path"]

        # Step 2: Create actual config file for validation
        config_file = Path(config_path)
        config_file.parent.mkdir(parents=True, exist_ok=True)

        # Write valid config
        with open(config_file, "w") as f:
            f.write(
                """organization: test-org
environment: dev
version: 1.0.0
domain: data
modules:
  - path: "@aws-mdaa/s3-bucket"
    config:
      bucketName: data-lake
  - path: "@aws-mdaa/glue-catalog"
    config: {}
"""
            )

        # Step 3: Validate the configuration
        mock_yaml = Mock()
        mock_yaml.safe_load.return_value = {
            "organization": "test-org",
            "environment": "dev",
            "version": "1.0.0",
            "domain": "data",
            "modules": [
                {"path": "@aws-mdaa/s3-bucket", "config": {"bucketName": "data-lake"}},
                {"path": "@aws-mdaa/glue-catalog", "config": {}},
            ],
        }
        mock_yaml.YAMLError = Exception

        with patch.dict("sys.modules", {"yaml": mock_yaml}):
            validation_result = await validate_config(str(config_file))

        # Step 4: Verify validation results
        assert validation_result["valid"] is True
        assert validation_result["errors"] == []
        assert validation_result["config_path"] == str(config_file)
        assert "successfully" in validation_result["details"].lower()

        # Step 5: Test validation with invalid config
        invalid_config_file = output_dir / "invalid-config.yaml"
        with open(invalid_config_file, "w") as f:
            f.write("modules: []\n")  # Missing required fields

        mock_yaml_invalid = Mock()
        mock_yaml_invalid.safe_load.return_value = {"modules": []}
        mock_yaml_invalid.YAMLError = Exception

        with patch.dict("sys.modules", {"yaml": mock_yaml_invalid}):
            invalid_validation = await validate_config(str(invalid_config_file))

        # Step 6: Verify validation catches errors
        assert invalid_validation["valid"] is False
        assert len(invalid_validation["errors"]) > 0

        # Should report missing required fields
        error_text = " ".join(invalid_validation["errors"])
        assert "organization" in error_text.lower()
        assert "environment" in error_text.lower()


@pytest.mark.skip(reason="E2E test needs refactoring for new implementation")
@pytest.mark.asyncio
async def test_end_to_end_complete_conversation_flow():
    """
    Test complete end-to-end conversation flow from greeting to deployment.

    This simulates a complete user interaction from initial inquiry through
    configuration generation and validation, testing the full integrated workflow.

    Requirements: 11.1, 11.2, 11.3, 11.4, 11.5
    """
    with tempfile.TemporaryDirectory() as temp_dir:
        output_dir = Path(temp_dir) / "output"

        # Step 1: User initiates conversation with simple request
        user_message_1 = (
            "I want help with configuration for a datalake with lakeformation integrated"
        )

        # Step 2: System analyzes and recommends starter kits
        with patch("app.tools.requirements.RequirementsAnalyzer") as mock_analyzer_class:
            mock_analyzer = Mock()
            mock_analysis = Mock()
            mock_analysis.aws_services = ["S3", "GLUE", "LAKEFORMATION"]
            mock_analysis.use_cases = ["data_lake", "governance"]
            mock_analysis.complexity_level = Mock(value="medium")

            mock_analyzer.analyze_requirements.return_value = mock_analysis
            mock_analyzer_class.return_value = mock_analyzer

            await analyze_requirements(user_message_1)

        with patch("app.tools.starter_kits.load_prompt") as mock_load_prompt:
            mock_prompt_content = """
# Secure AI Foundations Starter Kits Catalog

## Data Lake

### Basic Datalake
**Description**: Foundational data lake with S3 and Glue
**Use Cases**:
- Data storage
**Key Features**:
- S3 buckets
**Best For**: Simple data lake implementations

### Governed Lakehouse
**Description**: Enterprise data lake with Lake Formation
**Use Cases**:
- Data governance
**Key Features**:
- Lake Formation integration
**Best For**: Regulated industries
"""
            mock_load_prompt.return_value = mock_prompt_content

            starter_kits = await get_starter_kits(requirements=user_message_1)

        # Verify system provided recommendations
        assert len(starter_kits) > 0
        kit_names = [kit["name"] for kit in starter_kits]
        assert any("Datalake" in name or "Lakehouse" in name for name in kit_names)

        # Step 3: User provides detailed requirements
        user_message_2 = """
        Great. But these are two different kits and I want one full application.
        I want two S3 buckets which should contain the data, a Glue crawler which
        transforms this data into tables and a lakeformation based access control
        on these tables.
        """

        # Step 4: System generates configuration
        with (
            patch("app.tools.config_generator.RequirementsAnalyzer") as mock_gen_analyzer_class,
            patch(
                "app.tools.config_generator.ConfigGenerationOrchestrator"
            ) as mock_orchestrator_class,
            patch("app.tools.config_generator._save_config_to_file"),
        ):
            # Mock analyzer
            mock_gen_analyzer = Mock()
            mock_gen_analysis = Mock()
            mock_gen_analysis.aws_services = ["S3", "GLUE", "LAKEFORMATION"]
            mock_gen_analyzer.analyze_requirements.return_value = mock_gen_analysis
            mock_gen_analyzer_class.return_value = mock_gen_analyzer

            # Mock orchestrator
            mock_orchestrator = Mock()
            mock_result = Mock()
            mock_result.success = True
            mock_result.config = {
                "organization": "test-org",
                "environment": "dev",
                "version": "1.0.0",
                "domain": "data",
                "modules": [
                    {"path": "@aws-mdaa/s3-bucket", "config": {"bucketName": "bucket-1"}},
                    {"path": "@aws-mdaa/s3-bucket", "config": {"bucketName": "bucket-2"}},
                    {"path": "@aws-mdaa/glue-crawler", "config": {}},
                    {"path": "@aws-mdaa/lakeformation", "config": {}},
                ],
            }
            mock_result.validation_result = Mock(is_valid=True, issues=[], warnings=[])
            mock_result.metadata = Mock(
                generation_tier_used="hybrid",
                base_sample="governed_lakehouse",
                match_score=0.85,
                sample_based_modules=["@aws-mdaa/s3-bucket"],
                schema_generated_modules=["@aws-mdaa/glue-crawler"],
                warnings=[],
            )

            mock_orchestrator.generate_configuration.return_value = mock_result
            mock_orchestrator_class.return_value = mock_orchestrator

            # Generate configuration
            config_result = await generate_config(
                requirements=user_message_2,
                organization="test-org",
                environment="dev",
                output_dir=str(output_dir),
            )

        # Step 5: Verify complete workflow results
        assert config_result["status"] == "success"
        assert "config_path" in config_result
        assert "deployment_instructions" in config_result

        # Verify deployment instructions are provided
        instructions = config_result["deployment_instructions"]
        assert "mdaa deploy" in instructions.lower()
        assert "test-org" in instructions

        # Verify validation occurred automatically
        assert config_result["validation"]["passed"] is True

        # Verify configuration includes all requested components
        assert config_result["metadata"]["modules_count"] == 4

        # Step 6: Verify system can provide additional context (starter kits list)
        # This simulates the system mentioning available starter kits during generation
        with patch("app.tools.starter_kits.load_prompt") as mock_load_prompt:
            mock_load_prompt.return_value = mock_prompt_content
            all_kits = await get_starter_kits()

        assert len(all_kits) > 0
        # System can reference these while generating config
