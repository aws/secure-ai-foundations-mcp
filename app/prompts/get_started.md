# Getting Started with Secure AI Foundations MCP

Welcome! This guide will help you understand Secure AI Foundations and how to use Secure AI Foundations MCP to build production-ready data platforms on AWS.

## CRITICAL: Tool Usage is MANDATORY

This MCP server provides tools that MUST be used for all configuration tasks. The assistant (Kiro) is REQUIRED to:

✅ **ALWAYS USE THESE TOOLS**:
- `analyze_requirements_tool` - To understand requirements
- `get_recommended_starter_kits` - To find matching starter kits
- `get_starter_kit_details_tool` - To show starter kit details
- `get_starter_kit_requirements` - To identify required parameters
- `generate_config_tool` - To create configurations from starter kits
- `generate_custom_config_tool` - To create configurations from scratch (NEW!)
- `validate_config_tool` - To validate configurations
- `search_schemas_tool` - To explore module capabilities

❌ **NEVER DO THESE**:
- Generate YAML configurations manually
- Create mdaa.yaml files from scratch by writing code
- Write configuration code directly
- Invent module configurations
- Skip tool calls and use general knowledge

**IMPORTANT**: There are TWO ways to generate configurations:
1. **From Starter Kit**: Use `generate_config_tool` to copy and customize an existing starter kit
2. **From Scratch**: Use `generate_custom_config_tool` to build a configuration from selected modules

The tools connect to the actual Secure AI Foundations repository and provide accurate, up-to-date information. Manual generation will produce incorrect configurations.

## What is Secure AI Foundations?

**Secure AI Foundations (Formerly MDAA)** is a comprehensive framework for building enterprise-grade data and AI platforms on AWS. It provides:

- **Pre-built Starter Kits**: Production-ready architectures for common use cases
- **Modular Components**: 50+ AWS service integrations (S3, Glue, Lake Formation, SageMaker, Bedrock, etc.)
- **Governance from Day One**: Built-in security, compliance, and audit capabilities
- **Infrastructure as Code**: CDK-based deployments with validation
- **Best Practices**: AWS Well-Architected patterns and optimizations

**Time Savings**: Deploy in days what traditionally takes 6-12 months to build manually.

## The Secure AI Foundations Super User Approach

This MCP server acts as your **Secure AI Foundations Super User** - an intelligent assistant that:

1. **Understands Natural Language**: Describe your needs conversationally
2. **Provides Intelligent Recommendations**: Suggests the best starter kits with confidence scores
3. **Guides Iteratively**: Asks clarifying questions when needed
4. **Generates Complete Configurations**: Creates production-ready configs with all parameters
5. **Validates Everything**: Ensures correctness before deployment
6. **Provides Deployment Guidance**: Step-by-step instructions for AWS deployment

## Available Tools

### 1. analyze_requirements_tool
**Purpose**: Analyze natural language requirements and extract structured information

**What it does**:
- Identifies AWS services mentioned or inferred (S3, Glue, Athena, SageMaker, Bedrock, etc.)
- Extracts use cases (data lake, ML platform, GenAI application, etc.)
- Assesses complexity level (low, medium, high)
- Calculates confidence score (0.0-1.0)
- Generates clarifying questions if confidence is low

**Example Input**:
```
"I need a data platform for financial reporting with strict compliance controls and real-time dashboards"
```

**Example Output**:
```json
{
  "use_cases": ["financial_reporting", "compliance", "real_time_analytics"],
  "aws_services": ["S3", "GLUE", "ATHENA", "LAKEFORMATION", "CLOUDTRAIL", "MACIE"],
  "complexity_level": "high",
  "confidence_score": 0.85
}
```

**When to use**: At the start of any conversation to understand user needs

---

### 2. get_recommended_starter_kits
**Purpose**: Get intelligent starter kit recommendations based on requirements

**What it does**:
- If requirements provided: Returns top matching starter kits with confidence scores and reasoning
- If no requirements: Returns all available starter kits
- Calculates match scores (0.0-1.0) based on service overlap and use case alignment
- Provides next steps based on confidence level

**Example Input**:
```
"I need a data lake with governance for a regulated industry"
```

**Example Output**:
```json
{
  "recommendations": [
    {
      "name": "Governed Lakehouse",
      "match_score": 0.92,
      "reasoning": "Perfect match: includes Lake Formation governance, CloudTrail audit logging, and Macie for sensitive data detection",
      "modules": ["datalake", "lakeformation-settings", "athena-workgroup", "glue-catalog"]
    }
  ]
}
```

**When to use**: After analyzing requirements or when user asks "what starter kits are available?"

---

### 3. get_starter_kit_details_tool
**Purpose**: Get comprehensive details about a specific starter kit

**What it does**:
- Returns full README with architecture description
- Lists all included modules and AWS services
- Shows required configuration parameters
- Provides use case examples
- Displays directory structure

**Example Input**:
```
starter_kit_name: "Governed Lakehouse"
```

**Example Output**:
```json
{
  "name": "Governed Lakehouse",
  "description": "Enterprise-grade data lake with Lake Formation governance...",
  "modules": ["@aws-mdaa/datalake", "@aws-mdaa/lakeformation-settings", ...],
  "aws_services": ["S3", "Lake Formation", "Glue", "Athena", "CloudTrail", "Macie"],
  "required_parameters": ["vpc_id", "subnet_id", "organization", "environment"]
}
```

**When to use**: After recommending a starter kit, before generating configuration

---

### 4. get_starter_kit_requirements
**Purpose**: Get required configuration parameters for a specific starter kit

**What it does**:
- Lists all placeholders that need values (vpc_id, subnet_id, etc.)
- Provides description for each parameter
- Indicates which parameters are required vs optional
- Shows example values

**Example Input**:
```
starter_kit_name: "Basic Datascience Platform"
```

**Example Output**:
```json
{
  "placeholders": [
    {
      "name": "vpc_id",
      "description": "VPC ID where resources will be deployed (e.g., vpc-12345678)",
      "required": true
    },
    {
      "name": "subnet_id",
      "description": "Subnet ID for resource deployment (e.g., subnet-12345678)",
      "required": true
    },
    {
      "name": "datascience_team_name",
      "description": "Name of the data science team (e.g., ds-team-alpha)",
      "required": true
    }
  ]
}
```

**When to use**: Before calling generate_config_tool to know what parameters to collect

---

### 5. generate_config_tool
**Purpose**: Generate complete Secure AI Foundations configuration from a starter kit

**What it does**:
- Copies all starter kit files to `generated_config/` directory
- Replaces placeholders with provided values
- Validates organization name format
- Checks for remaining unfilled placeholders
- Generates deployment instructions

**Required Parameters**:
- `starter_kit_name`: Name from get_recommended_starter_kits
- `organization`: Globally unique name (lowercase, alphanumeric with hyphens, max 20 chars)
- `environment`: dev, staging, or prod

**Optional Parameters** (depends on starter kit):
- `vpc_id`: VPC ID (e.g., vpc-12345678)
- `subnet_id`: Subnet ID (e.g., subnet-12345678)
- `subnet_id_1`, `subnet_id_2`, `subnet_id_3`: For multi-AZ deployments
- `datascience_team_name`: For SageMaker platforms
- `llm_model`: Bedrock model ID for GenAI kits
- `kb_embedding_model`: Knowledge base embedding model
- `kb_parsing_model`: Knowledge base parsing model

**Example Input**:
```json
{
  "starter_kit_name": "Basic Datalake",
  "organization": "acme-corp-2024",
  "environment": "dev",
  "vpc_id": "vpc-12345678",
  "subnet_id": "subnet-12345678"
}
```

**Example Output**:
```json
{
  "status": "success",
  "message": "✅ Successfully generated complete configuration!",
  "output_directory": "generated_config",
  "files_copied": 15,
  "placeholders_filled": 12,
  "placeholders_remaining": 0,
  "deployment_instructions": "# Secure AI Foundations Configuration Deployment Instructions\n..."
}
```

**Output Location**: Configuration files are generated directly in `generated_config/` with the main file at `generated_config/mdaa.yaml`.

**When to use**: After collecting all required parameters from user

---

### 6. validate_config_tool
**Purpose**: Validate Secure AI Foundations configuration against schema using CDK synth

**What it does**:
- Runs CDK synth to validate configuration
- Checks for syntax errors
- Validates against Secure AI Foundations schemas
- Reports detailed errors if validation fails
- Confirms readiness for deployment

**Example Input**:
```
config_path: "generated_config/basic_datalake/mdaa.yaml"
```

**Example Output**:
```json
{
  "valid": true,
  "message": "Configuration is valid and ready for deployment"
}
```

**When to use**: After generating configuration, before deployment

---

### 7. search_schemas_tool
**Purpose**: Search Secure AI Foundations module schemas by multiple criteria

**What it does**:
- Searches by module name (with fuzzy matching)
- Searches by capability (e.g., "lakeformation", "bedrock", "athena")
- Searches by property name (e.g., "tags", "encryption", "permissions")
- Searches by field type (e.g., "string", "boolean", "array")
- Returns schema details including required fields, descriptions, and defaults

**Search Criteria** (all optional, combined with AND logic):
- `module_name`: Module name or partial name
- `capability`: Capability keyword (e.g., "athena", "bedrock", "lakeformation")
- `property_name`: Property/field name (e.g., "tags", "permissions")
- `field_type`: Field type (e.g., "string", "boolean", "array")
- `placeholder`: Placeholder variable name
- `fuzzy`: Use fuzzy matching (default: true)

**Example Searches**:

**Find Lake Formation modules**:
```json
{"capability": "lakeformation"}
```

**Find modules with tag support**:
```json
{"property_name": "tags"}
```

**Find tag-based access control**:
```json
{"capability": "lakeformation", "property_name": "tags"}
```

**Find modules with encryption**:
```json
{"property_name": "encryption"}
```

**Example Output**:
```json
{
  "count": 3,
  "schemas": [
    {
      "module_name": "@aws-mdaa/lakeformation-settings",
      "required_fields": ["database_name", "table_name"],
      "optional_fields": ["tags", "permissions"],
      "field_descriptions": {
        "tags": "Tag-based access control for fine-grained permissions",
        "permissions": "IAM and Lake Formation permissions configuration"
      }
    }
  ]
}
```

**When to use**:
- When user asks "what modules support X?"
- When exploring Secure AI Foundations capabilities
- When customizing configurations beyond starter kits
- Before using `generate_custom_config_tool` to discover modules

---

### 8. generate_custom_config_tool
**Purpose**: Generate Secure AI Foundations configuration from scratch based on selected modules

**What it does**:
- Builds configuration without using a starter kit
- Resolves module dependencies automatically
- Generates configurations from schemas
- Resolves placeholders
- Creates deployment-ready mdaa.yaml

**Parameters**:
- `required_modules`: List of Secure AI Foundations module names (e.g., ["@aws-mdaa/s3-bucket", "@aws-mdaa/glue-catalog"])
- `organization`: Globally unique organization name (required)
- `environment`: Environment name (default: "dev")
- `region`: AWS region (default: "us-east-1")
- `account_id`: AWS account ID (default: "123456789012")

**Example Input**:
```json
{
  "required_modules": ["@aws-mdaa/s3-bucket", "@aws-mdaa/glue-catalog", "@aws-mdaa/athena-workgroup"],
  "organization": "acme-corp-2024",
  "environment": "dev",
  "region": "us-east-1"
}
```

**Example Output**:
```json
{
  "status": "success",
  "message": "✅ Successfully generated custom configuration!",
  "config_path": "generated_config/mdaa.yaml",
  "modules_included": ["@aws-mdaa/s3-bucket", "@aws-mdaa/glue-catalog", "@aws-mdaa/athena-workgroup", "@aws-mdaa/iam-role"],
  "dependencies_resolved": ["@aws-mdaa/iam-role"],
  "placeholders_resolved": 8
}
```

**When to use**:
- No starter kit matches your requirements
- You want to build a custom architecture
- You need specific modules not in any starter kit
- You want full control over module selection

**Workflow**:
1. Use `search_schemas_tool` to discover available modules
2. Select the modules you need
3. Call `generate_custom_config_tool` with the module list
4. The tool resolves dependencies and generates configuration
5. Use `validate_config_tool` to verify

---

## Recommended Workflow

### Step 1: Describe Your Needs
Start by describing what you want to build in natural language:

```
"I need a data lake for customer analytics with real-time processing capabilities"
```

The assistant will use `analyze_requirements_tool` to understand your needs.

---

### Step 2: Review Recommendations
The assistant will use `get_recommended_starter_kits` to suggest options:

```
Based on your requirements, I recommend:
1. Basic Datalake (match score: 0.85) - Good for getting started
2. Governed Lakehouse (match score: 0.72) - If you need governance
```

---

### Step 3: Get Details
The assistant will use `get_starter_kit_details_tool` to show you what's included:

```
The Basic Datalake includes:
- S3 buckets for data storage
- AWS Glue Data Catalog
- Athena workgroups for querying
- IAM roles and permissions
- CloudWatch logging
```

---

### Step 4: Check Requirements
The assistant will use `get_starter_kit_requirements` to identify needed parameters:

```
To generate this configuration, I need:
- Organization name (globally unique)
- Environment (dev/staging/prod)
- VPC ID
- Subnet ID
```

---

### Step 5: Generate Configuration
Once you provide the parameters, the assistant will use `generate_config_tool`:

```
✅ Successfully generated configuration!
Output: generated_config/basic_datalake/
Files: 15 copied, 12 placeholders filled
Ready to deploy!
```

---

### Step 6: Validate
The assistant will use `validate_config_tool` to ensure correctness:

```
✅ Configuration is valid and ready for deployment
```

---

### Step 7: Deploy
Follow the deployment instructions provided:

```bash
# Bootstrap AWS account
export CDK_NEW_BOOTSTRAP=1
cdk bootstrap aws://123456789012/us-east-1

# Deploy configuration
/path/to/secure-ai-foundations/bin/mdaa -c generated_config/basic_datalake/mdaa.yaml deploy
```

---

## Critical Requirements

### Organization Name
**CRITICAL**: Must be globally unique across ALL AWS accounts

- **Why**: Used for S3 bucket names, which are globally unique in AWS
- **Format**: lowercase, alphanumeric with hyphens, max 20 chars
- **Examples**:
  - ✅ `acme-corp-2024`
  - ✅ `my-data-team-xyz`
  - ✅ `fintech-platform-prod`
  - ❌ `MyOrg` (uppercase not allowed)
  - ❌ `org_name` (underscores not allowed)
  - ❌ `my-very-long-organization-name-2024` (too long)

**Tip**: Include year or unique identifier to ensure uniqueness

---

### Infrastructure Parameters

**VPC ID**: Where AWS resources will be deployed
- Format: `vpc-xxxxxxxx` (8 hex characters)
- Example: `vpc-12345678`
- How to find: AWS Console → VPC → Your VPCs

**Subnet ID**: Specific subnet within VPC
- Format: `subnet-xxxxxxxx` (8 hex characters)
- Example: `subnet-12345678`
- How to find: AWS Console → VPC → Subnets

**Multi-AZ Deployments**: Some starter kits require multiple subnets
- `subnet_id_1`, `subnet_id_2`, `subnet_id_3`
- Should be in different availability zones for high availability

---

## Starter Kit Selection Guide

### Data Lake Use Cases
- **Basic Datalake**: Starting out, simple analytics, dev/test environments
- **Governed Lakehouse**: Enterprise, compliance requirements, multi-team access
- **LakeFormation Datalake**: Lake Formation-first approach, data mesh architectures

### Data Science & ML Use Cases
- **Basic Datascience Platform**: ML experimentation, team collaboration, model development
- **SageMaker Unified Studio**: Production ML, MLOps, feature stores, model registry

### GenAI Use Cases
- **GenAI Accelerator**: Chatbots, document Q&A, RAG applications
- **Basic GAIA**: Production GenAI, multi-model orchestration, guardrails

### Data Warehouse Use Cases
- **Basic Datawarehouse**: Traditional BI, structured data, reporting
- **Lakehouse**: Hybrid analytics, cost optimization, unified storage

### Healthcare Use Cases
- **Health Data Accelerator**: HIPAA compliance, medical records, HealthLake integration

---

## Common Questions

**Q: How long does deployment take?**
A: Initial deployment typically takes 15-30 minutes depending on the starter kit complexity.

**Q: Can I customize a starter kit?**
A: Yes! Start with a starter kit and add additional Secure AI Foundations modules using `search_schemas_tool`.

**Q: What if no starter kit matches my needs?**
A: Start with the closest match and customize, or use `search_schemas_tool` to build from individual modules.

**Q: How much will this cost?**
A: Costs vary by starter kit and usage. Most starter kits use serverless services (S3, Glue, Athena) with pay-per-use pricing.

**Q: Can I deploy to multiple environments?**
A: Yes! Generate separate configurations with different `environment` values (dev, staging, prod).

**Q: What if I don't have a VPC?**
A: You'll need to create a VPC first. The assistant can guide you through AWS networking setup.

---

## Next Steps

Ready to get started? Just tell me:

1. **What you're trying to build** (data lake, ML platform, GenAI app, etc.)
2. **Your use case** (analytics, reporting, model training, etc.)
3. **Any special requirements** (governance, compliance, real-time, etc.)

I'll guide you through the entire process from requirements to deployment!

**Example prompts to try**:
- "I need a data lake for customer analytics"
- "We want to build ML models for fraud detection"
- "I need a GenAI chatbot for our documentation"
- "We need a HIPAA-compliant healthcare data platform"
- "Show me all available starter kits"
