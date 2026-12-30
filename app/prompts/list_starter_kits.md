# Secure AI Foundations Starter Kits Catalog

This document provides a comprehensive catalog of available Secure AI Foundations starter kits with their capabilities, use cases, and matching criteria.

## Data Lake

### Basic Datalake
**Description**: A foundational data lake architecture with S3 storage, AWS Glue for cataloging, and Athena for querying. Ideal for organizations starting their data journey who need a simple, scalable storage and query solution.

**Use Cases**:
- Centralized data storage for analytics
- Ad-hoc SQL queries on data lake
- Data exploration and discovery
- Cost-effective storage for structured and semi-structured data

**Key Features**:
- S3 buckets with lifecycle policies
- AWS Glue Data Catalog
- Athena workgroups for querying
- Basic IAM roles and permissions
- CloudWatch logging

**Best For**: Teams starting with data lakes, proof-of-concepts, development environments, or organizations with straightforward analytics needs.

---

### Governed Lakehouse
**Description**: Enterprise-grade data lake with comprehensive governance using AWS Lake Formation. Combines the flexibility of a data lake with the governance and security of a data warehouse. Includes fine-grained access control, data quality checks, and audit logging.

**Use Cases**:
- Enterprise data platforms with compliance requirements
- Multi-team data sharing with access controls
- Regulated industries (finance, healthcare, government)
- Data governance and lineage tracking

**Key Features**:
- Lake Formation for fine-grained access control
- Tag-based access control (TBAC)
- Data quality validation with Glue Data Quality
- Audit logging with CloudTrail
- Amazon Macie for sensitive data detection
- Cross-account data sharing

**Best For**: Enterprises requiring strong governance, compliance-driven organizations, multi-account architectures, and teams managing sensitive data.

---

### LakeFormation Datalake
**Description**: Data lake specifically optimized for Lake Formation governance patterns. Focuses on implementing Lake Formation best practices including database permissions, table permissions, and column-level security.

**Use Cases**:
- Implementing Lake Formation governance from day one
- Migrating from traditional databases to governed data lakes
- Building data mesh architectures with decentralized ownership
- Enforcing column-level and row-level security

**Key Features**:
- Lake Formation database and table permissions
- Column-level security
- Row-level security with data filters
- Cross-account catalog sharing
- Glue Catalog encryption
- IAM and Lake Formation hybrid access

**Best For**: Organizations committed to Lake Formation governance, data mesh implementations, and teams requiring granular access controls.

---

## Data Science & ML

### Basic Datascience Platform
**Description**: Complete data science environment with Amazon SageMaker, S3 for data storage, and Glue for data preparation. Provides a collaborative workspace for data scientists and ML engineers to build, train, and deploy models.

**Use Cases**:
- Machine learning model development
- Data science team collaboration
- ML experimentation and prototyping
- Model training and deployment pipelines

**Key Features**:
- SageMaker Studio for development
- SageMaker notebooks
- S3 buckets for datasets and models
- Glue for ETL and data preparation
- IAM roles for SageMaker execution
- Model registry and versioning

**Best For**: Data science teams, ML engineering teams, organizations building ML capabilities, and teams needing collaborative ML environments.

---

### SageMaker Unified Studio
**Description**: Advanced data science platform leveraging Amazon SageMaker Unified Studio for end-to-end ML workflows. Integrates data preparation, feature engineering, model training, and deployment in a unified interface.

**Use Cases**:
- Enterprise ML platforms
- End-to-end ML lifecycle management
- Feature store and model registry
- Production ML deployments

**Key Features**:
- SageMaker Unified Studio
- Feature Store for feature management
- Model Registry for versioning
- MLOps pipelines
- Real-time and batch inference
- Model monitoring and drift detection

**Best For**: Enterprises with mature ML practices, teams requiring MLOps capabilities, and organizations deploying production ML at scale.

---

## GenAI & AI

### GenAI Accelerator
**Description**: Generative AI platform powered by Amazon Bedrock. Includes knowledge bases, vector databases, and RAG (Retrieval-Augmented Generation) capabilities for building intelligent applications.

**Use Cases**:
- Building chatbots and conversational AI
- Document Q&A and knowledge retrieval
- Content generation and summarization
- Semantic search applications

**Key Features**:
- Amazon Bedrock integration
- Knowledge bases with vector search
- RAG implementation
- S3 for document storage
- Lambda functions for orchestration
- API Gateway for application access

**Best For**: Teams building GenAI applications, organizations implementing chatbots, and teams requiring semantic search and document intelligence.

---

### Basic GAIA
**Description**: Generative AI Integration Architecture (GAIA) for building production-ready GenAI applications. Combines Bedrock, knowledge bases, and application frameworks for scalable AI solutions.

**Use Cases**:
- Production GenAI applications
- Multi-model AI orchestration
- Enterprise chatbots with guardrails
- AI-powered document processing

**Key Features**:
- Multi-model Bedrock support
- Knowledge base management
- Prompt engineering templates
- Guardrails for responsible AI
- Cost optimization and monitoring
- Integration with existing data lakes

**Best For**: Enterprises deploying production GenAI, teams requiring AI governance, and organizations building AI-powered products.

---

## Data Warehouse

### Basic Datawarehouse
**Description**: Traditional data warehouse architecture using Amazon Redshift for analytics workloads. Optimized for structured data, business intelligence, and reporting.

**Use Cases**:
- Business intelligence and reporting
- Data warehousing for structured data
- OLAP analytics
- Historical data analysis

**Key Features**:
- Amazon Redshift cluster
- Redshift Spectrum for S3 queries
- Glue for ETL
- QuickSight integration
- Automated backups and snapshots
- Performance monitoring

**Best For**: Organizations with traditional BI needs, teams migrating from on-premises data warehouses, and structured analytics workloads.

---

### Lakehouse
**Description**: Hybrid architecture combining data lake flexibility with data warehouse performance. Uses Redshift Spectrum and Athena to query data directly in S3 while maintaining warehouse capabilities.

**Use Cases**:
- Unified analytics on structured and unstructured data
- Cost-effective alternative to pure data warehouses
- Real-time and batch analytics
- Data lake and warehouse convergence

**Key Features**:
- Redshift with Spectrum
- Athena for ad-hoc queries
- S3 as unified storage layer
- Glue Catalog as metastore
- Unified governance with Lake Formation
- Cost optimization with tiered storage

**Best For**: Organizations wanting both data lake and warehouse capabilities, cost-conscious teams, and hybrid analytics workloads.

---

## Healthcare

### Health Data Accelerator
**Description**: Healthcare-specific data platform with HIPAA compliance, HealthLake integration, and medical data processing capabilities. Designed for healthcare organizations handling protected health information (PHI).

**Use Cases**:
- Healthcare analytics and research
- HIPAA-compliant data platforms
- Medical record processing
- Clinical data integration

**Key Features**:
- AWS HealthLake for FHIR data
- HIPAA-compliant encryption
- Audit logging for compliance
- Macie for PHI detection
- Secure data sharing
- De-identification pipelines

**Best For**: Healthcare organizations, medical research institutions, health tech companies, and HIPAA-regulated environments.

---

## How to Use Starter Kits

### Selection Process
1. **Identify your primary use case** (data lake, ML, GenAI, etc.)
2. **Consider governance requirements** (basic vs. enterprise governance)
3. **Evaluate team maturity** (starting out vs. production-ready)
4. **Review required AWS services** (ensure you have access)
5. **Check compliance needs** (HIPAA, SOC2, etc.)

### Customization
All starter kits can be customized by:
- Adding additional Secure AI Foundations modules
- Modifying configuration parameters
- Extending with custom resources
- Integrating with existing infrastructure

### Getting Started
1. Use `get_recommended_starter_kits` to find matches
2. Use `get_starter_kit_details_tool` to review details
3. Use `get_starter_kit_requirements` to see parameters
4. Use `generate_config_tool` to create configuration
5. Use `validate_config_tool` to verify before deployment

---

## Matching Criteria

This section defines the matching logic for recommending starter kits based on user requirements.

**Basic Datalake**
- Required Services: S3, Glue, Athena
- Keywords: data lake, storage, query, analytics, basic, simple, foundational
- Exclude Services: Lake Formation, SageMaker, Bedrock, Redshift
- Match Score: 0.95 (perfect match), 0.70 (partial match)

**Governed Lakehouse**
- Required Services: S3, Lake Formation, Glue, Athena
- Keywords: governance, compliance, security, enterprise, regulated, audit, fine-grained, access control
- Match Score: 0.95 (perfect match), 0.75 (partial match)

**LakeFormation Datalake**
- Required Services: Lake Formation, S3, Glue
- Keywords: lake formation, permissions, column-level, row-level, data mesh, cross-account
- Match Score: 0.95 (perfect match), 0.70 (partial match)

**Basic Datascience Platform**
- Required Services: SageMaker, S3, Glue
- Keywords: machine learning, ml, data science, sagemaker, model, training, notebook
- Exclude Services: Bedrock, Redshift
- Match Score: 0.95 (perfect match), 0.70 (partial match)

**SageMaker Unified Studio**
- Required Services: SageMaker, S3
- Keywords: unified studio, mlops, feature store, model registry, production ml, enterprise ml
- Match Score: 0.95 (perfect match), 0.75 (partial match)

**GenAI Accelerator**
- Required Services: Bedrock, S3
- Keywords: genai, generative ai, bedrock, chatbot, rag, knowledge base, llm, semantic search
- Match Score: 0.95 (perfect match), 0.80 (partial match)

**Basic GAIA**
- Required Services: Bedrock, S3, Lambda
- Keywords: gaia, production genai, guardrails, multi-model, ai orchestration
- Match Score: 0.95 (perfect match), 0.75 (partial match)

**Basic Datawarehouse**
- Required Services: Redshift, S3, Glue
- Keywords: data warehouse, redshift, bi, business intelligence, reporting, olap
- Exclude Services: Bedrock, SageMaker
- Match Score: 0.95 (perfect match), 0.70 (partial match)

**Lakehouse**
- Required Services: Redshift, Athena, S3, Glue
- Keywords: lakehouse, hybrid, spectrum, unified analytics, cost-effective
- Match Score: 0.95 (perfect match), 0.75 (partial match)

**Health Data Accelerator**
- Required Services: HealthLake, S3, Glue
- Keywords: healthcare, hipaa, health, medical, phi, fhir, clinical, compliance
- Domain: Healthcare
- Match Score: 0.95 (perfect match), 0.80 (partial match)

---

## Confidence Scoring

When recommending starter kits, the system calculates confidence scores based on:

1. **Service Match** (40%): How many required AWS services are mentioned
2. **Keyword Match** (30%): How many domain keywords are present
3. **Use Case Alignment** (20%): How well the use case matches
4. **Exclusion Check** (10%): Whether excluded services are mentioned (negative score)

**Confidence Levels**:
- **High (0.8-1.0)**: Strong match, proceed with confidence
- **Medium (0.5-0.79)**: Reasonable match, may need clarification
- **Low (0.0-0.49)**: Weak match, ask clarifying questions

---

## Next Steps After Selection

Once a starter kit is selected:

1. **Review Details**: Use `get_starter_kit_details_tool` to understand architecture
2. **Check Requirements**: Use `get_starter_kit_requirements` to see needed parameters
3. **Gather Information**: Collect VPC IDs, subnet IDs, organization name, etc.
4. **Generate Config**: Use `generate_config_tool` with all parameters
5. **Validate**: Use `validate_config_tool` to ensure correctness
6. **Deploy**: Follow deployment instructions provided

---

## Support and Customization

If no starter kit perfectly matches your needs:
- Start with the closest match and customize
- Use `search_schemas_tool` to find additional modules
- Combine multiple starter kit concepts
- Reach out for custom architecture guidance
