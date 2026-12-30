# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Requirements Analyzer for Conversational Secure AI Foundations Configuration Server

This module provides natural language processing capabilities to analyze user requirements
and extract structured information for Secure AI Foundations configuration recommendations.
"""

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from loguru import logger

from app.utils.genai_security import MAX_REQUIREMENTS_TEXT_LENGTH

# Splits on sentence-ending punctuation. Used once per analysis instead of
# running each keyword pattern as a quadratic [^.]*pattern[^.]* whole-text
# scan: a period-free string of length N made that O(N^2) per
# pattern, and with no length cap on this (fallback-only) entry point that
# was unbounded CPU work on the event loop.
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


class ComplexityLevel(Enum):
    """Complexity levels for requirements and solutions"""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class ConfidenceLevel(Enum):
    """Confidence levels for analysis results"""

    LOW = 0.3
    MEDIUM = 0.6
    HIGH = 0.9


@dataclass
class RequirementsAnalysis:
    """Structured analysis of user requirements"""

    original_text: str
    use_cases: list[str] = field(default_factory=list)
    aws_services: list[str] = field(default_factory=list)
    constraints: dict[str, Any] = field(default_factory=dict)
    preferences: dict[str, Any] = field(default_factory=dict)
    complexity_level: ComplexityLevel = ComplexityLevel.MEDIUM
    confidence_score: float = 0.0
    extracted_keywords: list[str] = field(default_factory=list)
    identified_patterns: list[str] = field(default_factory=list)
    business_requirements: list[str] = field(default_factory=list)
    technical_requirements: list[str] = field(default_factory=list)
    # Provenance signals so callers can honestly disclose how this analysis was
    # produced. "regex" = deterministic analyzer ran by design; "llm" = LLM
    # produced this result; "regex_fallback" = LLM was attempted but failed and
    # the deterministic analyzer produced the result (degraded quality).
    analysis_method: str = "regex"
    fallback_reason: str | None = None


@dataclass
class UseCase:
    """Represents an identified use case"""

    name: str
    description: str
    confidence: float
    keywords: list[str] = field(default_factory=list)


@dataclass
class Constraint:
    """Represents a constraint extracted from requirements"""

    type: str  # cost, performance, security, compliance, etc.
    description: str
    value: str | None = None
    priority: str = "medium"  # low, medium, high


@dataclass
class RequirementsValidationResult:
    """Result of requirements validation"""

    is_valid: bool
    confidence_level: str  # high, medium, low, very_low
    validation_score: float
    issues: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)
    missing_components: list[str] = field(default_factory=list)
    clarification_questions: list[str] = field(default_factory=list)


@dataclass
class ClarificationQuestion:
    """Represents a clarification question for ambiguous requirements"""

    question: str
    category: str  # use_case, service, constraint, technical, business
    priority: str  # high, medium, low
    context: str
    suggested_answers: list[str] = field(default_factory=list)
    reasoning: str = ""


class RequirementsAnalyzer:
    """Analyzes user requirements from natural language input"""

    def __init__(self):
        self._initialize_patterns()

    def _initialize_patterns(self) -> None:
        """Initialize regex patterns and keyword mappings for analysis"""

        # Enhanced AWS Services patterns with more comprehensive coverage
        self.aws_service_patterns = {
            "S3": r"\b(?:s3|simple storage|object storage|data lake storage|blob storage|file storage)\b",
            "GLUE": r"\b(?:glue|etl|extract transform load|data catalog|crawler|schema registry|data preparation)\b",
            "ATHENA": r"\b(?:athena|serverless analytics|interactive query|presto)\b",
            "REDSHIFT": r"\b(?:redshift|redshift serverless|redshift spectrum)\b",
            "EMR": r"\b(?:emr|elastic mapreduce|spark|hadoop|big data processing|distributed computing|cluster computing)\b",
            "KINESIS": r"\b(?:kinesis|kinesis data streams|kinesis firehose|kinesis analytics)\b",
            "LAMBDA": r"\b(?:lambda|aws lambda|lambda function)\b",
            "QUICKSIGHT": r"\b(?:quicksight|visualization|dashboard|bi|business intelligence|reporting|charts)\b",
            "SAGEMAKER": r"\b(?:sagemaker|machine learning|ml|model training|jupyter|notebooks|mlops)\b",
            "LAKEFORMATION": r"\b(?:lake formation|lakeformation|data lake governance|permissions|fine-grained access)\b",
            "DATAZONE": r"\b(?:datazone|data zone|amazon datazone|sagemaker unified studio|unified studio|smus)\b",
            "IAM": r"\b(?:iam|iam role|iam policy|identity and access management)\b",
            "CLOUDWATCH": r"\b(?:cloudwatch|monitoring|logs|metrics|alerts|observability|logging)\b",
            "SNS": r"\b(?:sns|notifications|messaging|alerts|pub-sub|publish subscribe)\b",
            "SQS": r"\b(?:sqs|queue|message queue|decoupling|async messaging)\b",
            "RDS": r"\b(?:rds|relational database|mysql|postgres|oracle|aurora|managed database)\b",
            "DYNAMODB": r"\b(?:dynamodb|nosql|document database|key-value|non-relational)\b",
            "OPENSEARCH": r"\b(?:opensearch|elasticsearch|search|indexing|full-text search|log analytics)\b",
            "STEP_FUNCTIONS": r"\b(?:step functions|workflow|orchestration|state machine|serverless workflow)\b",
            "EVENTBRIDGE": r"\b(?:eventbridge|event bus|event-driven|event routing|cloudwatch events)\b",
            "API_GATEWAY": r"\b(?:api gateway|rest api|http api|api management|api proxy)\b",
            "CLOUDFORMATION": r"\b(?:cloudformation|infrastructure as code|iac|stack|template)\b",
            "VPC": r"\b(?:vpc|virtual private cloud|network|subnet|security group)\b",
            "EC2": r"\b(?:ec2|elastic compute|virtual machine|instance|compute)\b",
            "ECS": r"\b(?:ecs|elastic container service|container|docker|fargate)\b",
            "EKS": r"\b(?:eks|elastic kubernetes|kubernetes|k8s|container orchestration)\b",
            "CLOUDTRAIL": r"\b(?:cloudtrail|cloud trail|api logging)\b",
            "KMS": r"\b(?:kms|key management|encryption|keys|crypto)\b",
            "SECRETS_MANAGER": r"\b(?:secrets manager|secrets|credentials|password management)\b",
        }

        # Enhanced use case patterns with more comprehensive coverage
        self.use_case_patterns = {
            "data_lake": r"\b(?:data lake|datalake|centralized storage|raw data storage|data repository|unified data platform)\b",
            "data_warehouse": r"\b(?:data warehouse|dwh|analytical database|structured analytics|dimensional modeling|star schema)\b",
            "analytics_platform": r"\b(?:analytics platform|data analytics|business analytics|self-service analytics|ad-hoc analysis)\b",
            "ml_pipeline": r"\b(?:ml pipeline|machine learning pipeline|machine learning platform|model training|mlops|model deployment|feature engineering)\b",
            "streaming_analytics": r"\b(?:streaming analytics|real-time analytics|stream processing|real-time streaming|event processing|live data)\b",
            "batch_processing": r"\b(?:batch processing|batch analytics|scheduled processing|bulk processing|overnight processing)\b",
            "data_governance": r"\b(?:data governance|data quality|data lineage|compliance|data stewardship|data privacy|gdpr)\b",
            "data_catalog": r"\b(?:data catalog|metadata management|data discovery|data inventory|schema registry)\b",
            "business_intelligence": r"\b(?:business intelligence|bi|reporting|dashboards|kpi|metrics|executive reporting)\b",
            "etl_pipeline": r"\b(?:etl|extract transform load|data pipeline|data integration|data ingestion|data transformation)\b",
            "data_science": r"\b(?:data science|data scientist|jupyter|notebooks|experimentation|research|statistical analysis)\b",
            "api_access": r"\b(?:api|rest api|data api|programmatic access|web service|microservice|integration)\b",
            "data_migration": r"\b(?:data migration|migration|legacy system|data transfer|system modernization)\b",
            "backup_recovery": r"\b(?:backup|recovery|disaster recovery|data protection|archival|retention)\b",
            "monitoring_observability": r"\b(?:monitoring|observability|alerting|logging|metrics|performance monitoring)\b",
            "cost_optimization": r"\b(?:cost optimization|cost management|resource optimization|budget control|cost analysis)\b",
            "security_compliance": r"\b(?:security|compliance|audit|encryption|access control|data protection|regulatory)\b",
            "data_quality": r"\b(?:data quality|data validation|data cleansing|data profiling|data consistency)\b",
            "real_time_dashboard": r"\b(?:real-time dashboard|live dashboard|operational dashboard|real-time monitoring)\b",
            "data_archival": r"\b(?:data archival|long-term storage|cold storage|data retention|lifecycle management)\b",
            "generative_ai": r"\b(?:generative ai|genai|gen ai|chatbot|conversational ai|llm|large language model|foundation model|bedrock|rag|retrieval augmented generation)\b",
            "regulatory_compliance": r"\b(?:regulatory compliance|regulation|hipaa|gdpr|sox|pci|compliance requirements|audit requirements)\b",
        }

        # Enhanced constraint patterns with more comprehensive coverage
        self.constraint_patterns = {
            "cost": r"\b(?:cost|budget|expensive|cheap|affordable|price|financial|economic|spend|investment|roi)\b",
            "performance": r"\b(?:performance|fast|slow|latency|throughput|speed|response time|query time|processing time|sla)\b",
            "security": r"\b(?:security|secure|encryption|compliance|gdpr|hipaa|pci|sox|data protection|privacy|confidential)\b",
            "scalability": r"\b(?:scalable|scale|scaling|growth|volume|capacity|elastic|auto-scaling|horizontal|vertical)\b",
            "availability": r"\b(?:availability|uptime|reliable|fault tolerant|disaster recovery|high availability|99\.9|sla|downtime)\b",
            "compliance": r"\b(?:compliance|regulatory|audit|governance|policy|comply|gdpr|hipaa|pci|sox|iso|regulation)\b",
            "region": r"\b(?:region|us-east|us-west|eu-west|ap-south|geographic|multi-region|cross-region|data residency)\b",
            "timeline": r"\b(?:timeline|deadline|urgent|asap|quickly|time|schedule|delivery|milestone|phase)\b",
            "data_volume": r"\b(?:data volume|volume|size|petabyte|terabyte|gigabyte|tb|pb|gb|mb|records|rows)\b",
            "integration": r"\b(?:integration|integrate|connect|interface|api|webhook|sync|interoperability)\b",
            "maintenance": r"\b(?:maintenance|support|managed|self-managed|operational|ops|devops|administration)\b",
            "skill_level": r"\b(?:skill level|expertise|experience|beginner|advanced|expert|technical|non-technical)\b",
            "technology_preference": r"\b(?:technology preference|prefer|like|familiar|experience with|expertise in|stack)\b",
            "data_freshness": r"\b(?:data freshness|real-time|near real-time|batch|daily|hourly|latency|delay)\b",
            "user_concurrency": r"\b(?:concurrent users|users|concurrency|simultaneous|parallel access|load)\b",
            "backup_retention": r"\b(?:backup|retention|archive|lifecycle|storage class|cold|warm|hot)\b",
        }

        # Enhanced architecture patterns
        self.architecture_patterns = {
            "lambda_architecture": r"\b(?:lambda architecture|batch and stream|speed layer|batch layer|hybrid processing)\b",
            "kappa_architecture": r"\b(?:kappa architecture|stream only|streaming first|stream-centric)\b",
            "medallion_architecture": r"\b(?:medallion|bronze silver gold|layered data|data tiers|multi-tier|data zones)\b",
            "microservices": r"\b(?:microservices|service oriented|decoupled|modular|distributed services)\b",
            "serverless": r"\b(?:serverless|event driven|pay per use|no infrastructure|function as a service)\b",
            "hybrid_cloud": r"\b(?:hybrid|on-premises|multi-cloud|cloud migration|hybrid deployment)\b",
            "event_driven": r"\b(?:event driven|event-driven|event sourcing|publish subscribe|message driven)\b",
            "data_mesh": r"\b(?:data mesh|domain-driven|federated|decentralized data|data products)\b",
            "modern_data_stack": r"\b(?:modern data stack|mds|cloud-native|composable|best-of-breed)\b",
        }

        # AWS Service relationships and dependencies
        self.aws_service_relationships = {
            "S3": {
                "commonly_used_with": ["GLUE", "ATHENA", "EMR", "LAMBDA", "KINESIS", "REDSHIFT"],
                "dependencies": [],
                "enables": ["data_lake", "backup_recovery", "data_archival"],
                "category": "storage",
            },
            "GLUE": {
                "commonly_used_with": ["S3", "ATHENA", "REDSHIFT", "RDS", "DYNAMODB"],
                "dependencies": ["S3"],
                "enables": ["etl_pipeline", "data_catalog", "data_governance"],
                "category": "analytics",
            },
            "ATHENA": {
                "commonly_used_with": ["S3", "GLUE", "QUICKSIGHT"],
                "dependencies": ["S3"],
                "enables": ["analytics_platform", "business_intelligence"],
                "category": "analytics",
            },
            "REDSHIFT": {
                "commonly_used_with": ["S3", "GLUE", "QUICKSIGHT", "EMR"],
                "dependencies": [],
                "enables": ["data_warehouse", "business_intelligence"],
                "category": "analytics",
            },
            "KINESIS": {
                "commonly_used_with": ["LAMBDA", "S3", "OPENSEARCH", "EMR"],
                "dependencies": [],
                "enables": ["streaming_analytics", "real_time_dashboard"],
                "category": "streaming",
            },
            "LAMBDA": {
                "commonly_used_with": ["S3", "KINESIS", "API_GATEWAY", "EVENTBRIDGE"],
                "dependencies": [],
                "enables": ["serverless", "event_driven", "api_access"],
                "category": "compute",
            },
            "SAGEMAKER": {
                "commonly_used_with": ["S3", "EMR", "GLUE", "LAMBDA"],
                "dependencies": ["S3"],
                "enables": ["ml_pipeline", "data_science"],
                "category": "ml",
            },
            "LAKEFORMATION": {
                "commonly_used_with": ["S3", "GLUE", "ATHENA", "EMR"],
                "dependencies": ["S3", "GLUE"],
                "enables": ["data_governance", "security_compliance"],
                "category": "governance",
            },
        }

        # Complexity indicators
        self.complexity_indicators = {
            "high": [
                "multiple data sources",
                "real-time and batch",
                "complex transformations",
                "machine learning",
                "advanced analytics",
                "multi-region",
                "compliance requirements",
                "custom algorithms",
                "streaming and batch",
                "data science platform",
            ],
            "medium": [
                "data warehouse",
                "business intelligence",
                "etl pipeline",
                "data catalog",
                "analytics platform",
                "reporting",
                "dashboards",
                "data governance",
            ],
            "low": [
                "simple storage",
                "basic analytics",
                "file storage",
                "data backup",
                "simple queries",
                "basic reporting",
            ],
        }

    def analyze_requirements(self, requirements_text: str) -> RequirementsAnalysis:
        """
        Analyze user requirements and extract structured information

        Args:
            requirements_text: Natural language description of requirements

        Returns:
            RequirementsAnalysis: Structured analysis results
        """
        # Log only non-sensitive metadata (length). The raw requirements text is
        # customer-provided natural language that may contain PII or secrets, so
        # it must not be written verbatim to logs. This mirrors the LLM analyzer
        # path, which deliberately logs metadata only.
        logger.info(f"Analyzing requirements ({len(requirements_text)} chars)")

        # Defense-in-depth cap: callers already truncate before reaching
        # this analyzer, but this entry point is also callable directly (e.g. in
        # tests, or by a future caller that forgets to cap), so enforce the same
        # bound here regardless of caller.
        if len(requirements_text) > MAX_REQUIREMENTS_TEXT_LENGTH:
            requirements_text = requirements_text[:MAX_REQUIREMENTS_TEXT_LENGTH]

        # Initialize analysis result
        analysis = RequirementsAnalysis(original_text=requirements_text)

        # Normalize text for analysis
        normalized_text = self._normalize_text(requirements_text)

        # Extract components
        analysis.aws_services = self._extract_aws_services(normalized_text)
        analysis.use_cases = self._extract_use_cases(normalized_text)
        analysis.constraints = self._extract_constraints(normalized_text)
        analysis.preferences = self._extract_preferences(normalized_text)
        analysis.extracted_keywords = self._extract_keywords(normalized_text)
        analysis.identified_patterns = self._extract_architecture_patterns(normalized_text)
        analysis.business_requirements = self._extract_business_requirements(normalized_text)
        analysis.technical_requirements = self._extract_technical_requirements(normalized_text)

        # Determine complexity
        analysis.complexity_level = self._determine_complexity(normalized_text, analysis)

        # Calculate confidence score
        analysis.confidence_score = self._calculate_confidence_score(analysis)

        # Validate and enhance extraction quality
        analysis = self._validate_and_enhance_analysis(analysis)

        logger.info(
            f"Analysis complete. Confidence: {analysis.confidence_score:.2f}, "
            f"Use cases: {len(analysis.use_cases)}, AWS services: {len(analysis.aws_services)}, "
            f"Constraints: {len(analysis.constraints)}"
        )

        return analysis

    def _validate_and_enhance_analysis(
        self, analysis: RequirementsAnalysis
    ) -> RequirementsAnalysis:
        """Validate and enhance the analysis results with confidence-based validation"""

        # Check for missing critical services based on use cases
        missing_services = self._identify_missing_critical_services(analysis)
        if missing_services:
            logger.info(f"Identified potentially missing services: {missing_services}")
            # Add to analysis metadata for later use
            if not hasattr(analysis, "suggested_services"):
                analysis.suggested_services = []
            analysis.suggested_services.extend(missing_services)

        # Validate service compatibility
        compatibility_issues = self._check_service_compatibility(analysis.aws_services)
        if compatibility_issues:
            logger.warning(f"Potential compatibility issues: {compatibility_issues}")
            if not hasattr(analysis, "compatibility_warnings"):
                analysis.compatibility_warnings = []
            analysis.compatibility_warnings.extend(compatibility_issues)

        # Enhance constraint analysis with derived insights
        analysis = self._enhance_constraint_analysis(analysis)

        # Add confidence-based validation
        analysis = self._add_confidence_based_validation(analysis)

        return analysis

    def _add_confidence_based_validation(
        self, analysis: RequirementsAnalysis
    ) -> RequirementsAnalysis:
        """Add confidence-based validation and recommendations"""

        # Identify low-confidence components that need clarification
        clarification_needed = []

        # Check use case confidence
        if hasattr(self, "_use_case_confidence"):
            for use_case, confidence in self._use_case_confidence.items():
                if confidence < 0.6:
                    clarification_needed.append(
                        f"Use case '{use_case}' needs clarification (confidence: {confidence:.2f})"
                    )

        # Check service confidence
        if hasattr(self, "_service_confidence"):
            for service, confidence in self._service_confidence.items():
                if confidence < 0.7:
                    clarification_needed.append(
                        f"AWS service '{service}' needs clarification (confidence: {confidence:.2f})"
                    )

        # Check constraint confidence
        for constraint_type, constraint_data in analysis.constraints.items():
            if isinstance(constraint_data, dict):
                confidence = constraint_data.get("confidence", 0.6)
                if confidence < 0.6:
                    clarification_needed.append(
                        f"Constraint '{constraint_type}' needs clarification (confidence: {confidence:.2f})"
                    )

        # Add clarification recommendations
        if clarification_needed:
            if not hasattr(analysis, "clarification_needed"):
                analysis.clarification_needed = []
            analysis.clarification_needed.extend(clarification_needed)

        # Add confidence quality assessment
        analysis.confidence_quality = self._assess_confidence_quality(analysis)

        return analysis

    def _assess_confidence_quality(self, analysis: RequirementsAnalysis) -> dict[str, Any]:
        """Assess the overall quality of confidence scoring"""
        quality_assessment = {
            "overall_confidence": analysis.confidence_score,
            "confidence_level": self._get_confidence_level(analysis.confidence_score),
            "reliability": (
                "high"
                if analysis.confidence_score > 0.8
                else "medium"
                if analysis.confidence_score > 0.6
                else "low"
            ),
            "recommendations": [],
        }

        # Add specific recommendations based on confidence
        if analysis.confidence_score < 0.5:
            quality_assessment["recommendations"].append(
                "Requirements are too vague - request more specific details"
            )
        elif analysis.confidence_score < 0.7:
            quality_assessment["recommendations"].append(
                "Some requirements need clarification - ask follow-up questions"
            )
        else:
            quality_assessment["recommendations"].append(
                "Requirements are well-defined - proceed with recommendations"
            )

        # Add component-specific recommendations
        if not analysis.use_cases:
            quality_assessment["recommendations"].append(
                "No clear use cases identified - clarify intended purpose"
            )
        if not analysis.aws_services:
            quality_assessment["recommendations"].append(
                "No AWS services mentioned - suggest relevant services"
            )
        if not analysis.constraints:
            quality_assessment["recommendations"].append(
                "No constraints specified - ask about budget, timeline, performance needs"
            )

        return quality_assessment

    def _get_confidence_level(self, confidence_score: float) -> str:
        """Get confidence level category"""
        if confidence_score >= 0.8:
            return "high"
        elif confidence_score >= 0.6:
            return "medium"
        elif confidence_score >= 0.4:
            return "low"
        else:
            return "very_low"

    def get_confidence_breakdown(self, analysis: RequirementsAnalysis) -> dict[str, Any]:
        """Get detailed confidence breakdown for analysis"""
        breakdown = {
            "overall_confidence": analysis.confidence_score,
            "component_confidence": {},
            "quality_indicators": {},
            "improvement_suggestions": [],
        }

        # Component confidence breakdown
        if analysis.use_cases:
            use_case_confidences = {}
            for use_case in analysis.use_cases:
                use_case_confidences[use_case] = self._calculate_individual_use_case_confidence(
                    use_case, analysis
                )
            breakdown["component_confidence"]["use_cases"] = use_case_confidences

        if analysis.aws_services:
            service_confidences = {}
            for service in analysis.aws_services:
                service_confidences[service] = self._calculate_individual_service_confidence(
                    service, analysis
                )
            breakdown["component_confidence"]["aws_services"] = service_confidences

        if analysis.constraints:
            constraint_confidences = {}
            for constraint_type, constraint_data in analysis.constraints.items():
                if isinstance(constraint_data, dict):
                    constraint_confidences[constraint_type] = constraint_data.get("confidence", 0.6)
                else:
                    constraint_confidences[constraint_type] = 0.6
            breakdown["component_confidence"]["constraints"] = constraint_confidences

        # Improvement suggestions
        if analysis.confidence_score < 0.8:
            breakdown["improvement_suggestions"] = (
                self._generate_confidence_improvement_suggestions(analysis)
            )

        return breakdown

    def _calculate_technical_specificity(self, analysis: RequirementsAnalysis) -> float:
        """Calculate how technically specific the requirements are"""
        technical_terms = [
            "aws",
            "cloud",
            "data",
            "analytics",
            "pipeline",
            "warehouse",
            "lake",
            "streaming",
            "batch",
            "real-time",
            "etl",
            "ml",
            "ai",
            "dashboard",
            "governance",
            "security",
            "compliance",
            "scalable",
            "performance",
            "s3",
            "glue",
            "athena",
            "redshift",
            "kinesis",
            "lambda",
            "sagemaker",
        ]

        text_lower = analysis.original_text.lower()
        technical_term_count = sum(1 for term in technical_terms if term in text_lower)
        total_words = len(analysis.original_text.split())

        if total_words == 0:
            return 0.0

        return min(technical_term_count / total_words * 5, 1.0)  # Scale to 0-1

    def _generate_confidence_improvement_suggestions(
        self, analysis: RequirementsAnalysis
    ) -> list[str]:
        """Generate suggestions to improve confidence in requirements analysis"""
        suggestions = []

        # Suggestions based on missing components
        if not analysis.use_cases:
            suggestions.append(
                "Specify the intended use case (e.g., data lake, analytics platform, ML pipeline)"
            )

        if not analysis.aws_services:
            suggestions.append("Mention specific AWS services you want to use or are familiar with")

        if not analysis.constraints:
            suggestions.append(
                "Provide constraints such as budget, timeline, performance requirements, or compliance needs"
            )

        # Suggestions based on low confidence components
        if hasattr(analysis, "clarification_needed"):
            for clarification in analysis.clarification_needed:
                suggestions.append(f"Clarify: {clarification}")

        # Suggestions based on text quality
        word_count = len(analysis.original_text.split())
        if word_count < 15:
            suggestions.append(
                "Provide more detailed requirements - current description is too brief"
            )

        technical_specificity = self._calculate_technical_specificity(analysis)
        if technical_specificity < 0.2:
            suggestions.append("Include more technical details about your data architecture needs")

        return suggestions

    def _identify_missing_critical_services(self, analysis: RequirementsAnalysis) -> list[str]:
        """Identify potentially missing critical services based on use cases"""
        missing = []

        for use_case in analysis.use_cases:
            critical_services = self._get_critical_services_for_use_case(use_case)
            for service in critical_services:
                if service not in analysis.aws_services:
                    missing.append(service)

        return list(set(missing))

    def _get_critical_services_for_use_case(self, use_case: str) -> list[str]:
        """Get critical services that are typically required for a use case"""
        critical_map = {
            "data_lake": ["S3"],
            "data_warehouse": ["REDSHIFT"],
            "streaming_analytics": ["KINESIS"],
            "ml_pipeline": ["SAGEMAKER", "S3"],
            "business_intelligence": ["QUICKSIGHT"],
            "etl_pipeline": ["GLUE"],
            "data_governance": ["LAKEFORMATION", "IAM"],
            "api_access": ["API_GATEWAY"],
            "monitoring_observability": ["CLOUDWATCH"],
        }
        return critical_map.get(use_case, [])

    def _check_service_compatibility(self, services: list[str]) -> list[str]:
        """Check for potential service compatibility issues.

        Note: Athena and Redshift are complementary (query engine vs data warehouse)
        and should NOT be flagged as conflicting.
        """
        issues = []

        # Check for missing dependencies
        for service in services:
            if service in self.aws_service_relationships:
                dependencies = self.aws_service_relationships[service]["dependencies"]
                for dep in dependencies:
                    if dep not in services:
                        issues.append(f"{service} typically requires {dep}")

        return issues

    def _enhance_constraint_analysis(self, analysis: RequirementsAnalysis) -> RequirementsAnalysis:
        """Enhance constraint analysis with derived insights"""

        # Add constraint relationships and implications
        for constraint_type, constraint_data in analysis.constraints.items():
            if isinstance(constraint_data, dict):
                # Add implications based on constraint type
                implications = self._get_constraint_implications(constraint_type, constraint_data)
                constraint_data["implications"] = implications

                # Add recommended services based on constraints
                recommended_services = self._get_services_for_constraint(constraint_type)
                constraint_data["recommended_services"] = recommended_services

        return analysis

    def _get_constraint_implications(
        self, constraint_type: str, constraint_data: dict
    ) -> list[str]:
        """Get implications of a specific constraint"""
        implications = {
            "cost": [
                "Consider serverless options",
                "Evaluate managed services",
                "Implement cost monitoring",
            ],
            "performance": [
                "Consider caching strategies",
                "Evaluate compute options",
                "Plan for auto-scaling",
            ],
            "security": ["Implement encryption", "Set up access controls", "Enable audit logging"],
            "scalability": [
                "Design for horizontal scaling",
                "Consider auto-scaling",
                "Plan capacity",
            ],
            "compliance": [
                "Implement data governance",
                "Set up audit trails",
                "Review data residency",
            ],
        }
        return implications.get(constraint_type, [])

    def _get_services_for_constraint(self, constraint_type: str) -> list[str]:
        """Get AWS services that help address specific constraints"""
        service_map = {
            "cost": ["LAMBDA", "S3", "ATHENA"],
            "performance": ["ELASTICACHE", "CLOUDFRONT", "EMR"],
            "security": ["IAM", "KMS", "CLOUDTRAIL", "LAKEFORMATION"],
            "scalability": ["AUTO_SCALING", "LAMBDA", "KINESIS"],
            "compliance": ["CLOUDTRAIL", "LAKEFORMATION", "IAM"],
            "monitoring": ["CLOUDWATCH", "SNS", "LAMBDA"],
        }
        return service_map.get(constraint_type, [])

    def _normalize_text(self, text: str) -> str:
        """Normalize text for consistent analysis"""
        # Convert to lowercase
        normalized = text.lower()

        # Remove special characters but keep important punctuation
        normalized = re.sub(r"[^\w\s\-\.]", " ", normalized)

        # Remove extra whitespace (do this after special char removal)
        normalized = re.sub(r"\s+", " ", normalized)

        return normalized.strip()

    def _extract_aws_services(self, text: str) -> list[str]:
        """Extract AWS services mentioned in the text with enhanced relationship understanding"""
        services = []
        service_confidence = {}

        # Direct pattern matching
        for service, pattern in self.aws_service_patterns.items():
            if re.search(pattern, text, re.IGNORECASE):
                services.append(service)
                service_confidence[service] = 1.0

        # Infer related services based on use cases and patterns
        inferred_services = self._infer_related_services(text, services)
        for service, confidence in inferred_services.items():
            if service not in services and confidence > 1.0:
                services.append(service)
                service_confidence[service] = confidence

        # Store confidence scores for later use
        self._service_confidence = service_confidence

        return list(set(services))

    def _infer_related_services(self, text: str, explicit_services: list[str]) -> dict[str, float]:
        """Infer related AWS services based on context and relationships"""
        inferred = {}

        # Infer services based on use case patterns
        for use_case, pattern in self.use_case_patterns.items():
            if re.search(pattern, text, re.IGNORECASE):
                related_services = self._get_services_for_use_case(use_case)
                for service in related_services:
                    if service not in explicit_services:
                        inferred[service] = inferred.get(service, 0) + 0.6

        # Infer services based on explicit service relationships
        for service in explicit_services:
            if service in self.aws_service_relationships:
                related = self.aws_service_relationships[service]["commonly_used_with"]
                for related_service in related:
                    if related_service not in explicit_services:
                        inferred[related_service] = inferred.get(related_service, 0) + 0.5

        return inferred

    def _get_services_for_use_case(self, use_case: str) -> list[str]:
        """Get AWS services commonly used for a specific use case"""
        use_case_service_map = {
            "data_lake": ["S3", "GLUE", "LAKEFORMATION", "ATHENA"],
            "data_warehouse": ["REDSHIFT", "S3", "GLUE", "QUICKSIGHT"],
            "analytics_platform": ["ATHENA", "QUICKSIGHT", "EMR", "GLUE"],
            "ml_pipeline": ["SAGEMAKER", "S3", "GLUE", "LAMBDA"],
            "streaming_analytics": ["KINESIS", "LAMBDA", "OPENSEARCH", "S3"],
            "batch_processing": ["EMR", "GLUE", "LAMBDA", "S3"],
            "data_governance": ["LAKEFORMATION", "GLUE", "IAM", "CLOUDTRAIL"],
            "data_catalog": ["GLUE", "LAKEFORMATION", "S3"],
            "business_intelligence": ["QUICKSIGHT", "ATHENA", "REDSHIFT"],
            "etl_pipeline": ["GLUE", "EMR", "LAMBDA", "S3"],
            "data_science": ["SAGEMAKER", "EMR", "S3", "LAMBDA"],
            "api_access": ["API_GATEWAY", "LAMBDA", "IAM"],
            "monitoring_observability": ["CLOUDWATCH", "SNS", "LAMBDA"],
            "security_compliance": ["IAM", "KMS", "CLOUDTRAIL", "LAKEFORMATION"],
        }
        return use_case_service_map.get(use_case, [])

    def _extract_use_cases(self, text: str) -> list[str]:
        """Extract use cases from the text with enhanced pattern matching"""
        use_cases = []
        use_case_confidence = {}

        # Direct pattern matching
        for use_case, pattern in self.use_case_patterns.items():
            if re.search(pattern, text, re.IGNORECASE):
                use_cases.append(use_case)
                use_case_confidence[use_case] = self._calculate_use_case_confidence_from_text(
                    use_case, text
                )

        # Infer use cases from AWS services mentioned
        inferred_use_cases = self._infer_use_cases_from_services(text)
        for use_case, confidence in inferred_use_cases.items():
            if use_case not in use_cases and confidence > 0.6:
                use_cases.append(use_case)
                use_case_confidence[use_case] = confidence

        # Infer use cases from business context
        business_use_cases = self._infer_use_cases_from_business_context(text)
        for use_case, confidence in business_use_cases.items():
            if use_case not in use_cases and confidence > 0.5:
                use_cases.append(use_case)
                use_case_confidence[use_case] = confidence

        # Store confidence scores for later use
        self._use_case_confidence = use_case_confidence

        return list(set(use_cases))

    def _calculate_use_case_confidence_from_text(self, use_case: str, text: str) -> float:
        """Calculate confidence for use case based on text analysis"""
        base_confidence = 0.7

        # Check for supporting keywords
        supporting_keywords = self._get_use_case_keywords(use_case, None)
        keyword_matches = sum(1 for keyword in supporting_keywords if keyword in text.lower())
        base_confidence += min(keyword_matches * 0.05, 0.2)

        # Check for related AWS services
        related_services = self._get_services_for_use_case(use_case)
        service_matches = sum(
            1
            for service in related_services
            if any(
                re.search(pattern, text, re.IGNORECASE)
                for pattern_service, pattern in self.aws_service_patterns.items()
                if pattern_service == service
            )
        )
        base_confidence += min(service_matches * 0.1, 0.3)

        return min(base_confidence, 1.0)

    def _infer_use_cases_from_services(self, text: str) -> dict[str, float]:
        """Infer use cases based on AWS services mentioned"""
        inferred = {}

        # Map services to use cases
        service_use_case_map = {
            "S3": ["data_lake", "backup_recovery", "data_archival"],
            "REDSHIFT": ["data_warehouse", "business_intelligence"],
            "KINESIS": ["streaming_analytics", "real_time_dashboard"],
            "SAGEMAKER": ["ml_pipeline", "data_science"],
            "GLUE": ["etl_pipeline", "data_catalog"],
            "QUICKSIGHT": ["business_intelligence", "real_time_dashboard"],
            "LAKEFORMATION": ["data_governance", "security_compliance"],
            "ATHENA": ["analytics_platform", "business_intelligence"],
            "EMR": ["batch_processing", "ml_pipeline"],
            "LAMBDA": ["serverless", "api_access"],
        }

        for service, pattern in self.aws_service_patterns.items():
            if re.search(pattern, text, re.IGNORECASE) and service in service_use_case_map:
                for use_case in service_use_case_map[service]:
                    inferred[use_case] = inferred.get(use_case, 0) + 0.4

        return inferred

    def _infer_use_cases_from_business_context(self, text: str) -> dict[str, float]:
        """Infer use cases from business context and requirements"""
        inferred = {}

        # Business context patterns
        business_patterns = {
            "reporting": ["business_intelligence", "analytics_platform"],
            "dashboard": ["business_intelligence", "real_time_dashboard"],
            "compliance": ["data_governance", "security_compliance"],
            "audit": ["data_governance", "monitoring_observability"],
            "cost": ["cost_optimization", "monitoring_observability"],
            "backup": ["backup_recovery", "data_archival"],
            "migration": ["data_migration", "data_lake"],
            "integration": ["api_access", "etl_pipeline"],
            "monitoring": ["monitoring_observability", "real_time_dashboard"],
            "archive": ["data_archival", "backup_recovery"],
        }

        for pattern, use_cases in business_patterns.items():
            if pattern in text.lower():
                for use_case in use_cases:
                    inferred[use_case] = inferred.get(use_case, 0) + 0.5

        return inferred

    def _extract_constraints(self, text: str) -> dict[str, Any]:
        """Extract constraints from the text with enhanced analysis"""
        constraints = {}

        for constraint_type, pattern in self.constraint_patterns.items():
            matches = re.findall(pattern, text, re.IGNORECASE)
            if matches:
                constraint_context = self._get_constraint_context(constraint_type, text)
                constraints[constraint_type] = {
                    "mentioned": True,
                    "keywords": list(set(matches)),  # Remove duplicates
                    "priority": self._determine_constraint_priority(constraint_type, text),
                    "context": constraint_context,
                    "confidence": self._calculate_constraint_confidence(
                        constraint_type, matches, text
                    ),
                    "impact_level": self._assess_constraint_impact(constraint_type, text),
                }

        # Extract specific constraint values with enhanced parsing
        specific_constraints = self._extract_specific_constraints(text)
        for key, value in specific_constraints.items():
            if key in constraints:
                constraints[key].update(value)
            else:
                constraints[key] = value

        # Infer implicit constraints
        implicit_constraints = self._infer_implicit_constraints(text, constraints)
        for key, value in implicit_constraints.items():
            if key not in constraints:
                constraints[key] = value

        return constraints

    def _calculate_constraint_confidence(
        self, constraint_type: str, matches: list[str], text: str
    ) -> float:
        """Calculate confidence score for a constraint"""
        base_confidence = 0.6

        # More matches increase confidence
        base_confidence += min(len(matches) * 0.1, 0.3)

        # Specific keywords increase confidence
        high_confidence_keywords = {
            "cost": ["budget", "expensive", "affordable", "price"],
            "performance": ["latency", "throughput", "sla", "response time"],
            "security": ["encryption", "compliance", "gdpr", "hipaa"],
            "scalability": ["auto-scaling", "elastic", "growth"],
            "availability": ["99.9", "uptime", "disaster recovery"],
        }

        if constraint_type in high_confidence_keywords:
            for keyword in high_confidence_keywords[constraint_type]:
                if keyword in text.lower():
                    base_confidence += 0.1

        return min(base_confidence, 1.0)

    def _assess_constraint_impact(self, constraint_type: str, text: str) -> str:
        """Assess the impact level of a constraint"""
        high_impact_indicators = ["critical", "must", "required", "essential", "mandatory"]
        medium_impact_indicators = ["important", "should", "prefer", "want", "need"]

        constraint_context = self._get_constraint_context(constraint_type, text).lower()

        for indicator in high_impact_indicators:
            if indicator in constraint_context:
                return "high"

        for indicator in medium_impact_indicators:
            if indicator in constraint_context:
                return "medium"

        return "low"

    def _infer_implicit_constraints(self, text: str, explicit_constraints: dict) -> dict[str, Any]:
        """Infer implicit constraints based on context"""
        implicit = {}

        # Infer cost sensitivity from technology choices
        if any(service in text.lower() for service in ["serverless", "lambda", "managed"]):
            if "cost" not in explicit_constraints:
                implicit["cost"] = {
                    "mentioned": False,
                    "inferred": True,
                    "keywords": ["serverless", "managed"],
                    "priority": "medium",
                    "confidence": 0.6,
                    "impact_level": "medium",
                    "reasoning": "Serverless/managed services suggest cost optimization preference",
                }

        # Infer performance requirements from real-time mentions
        if "real-time" in text.lower() or "streaming" in text.lower():
            if "performance" not in explicit_constraints:
                implicit["performance"] = {
                    "mentioned": False,
                    "inferred": True,
                    "keywords": ["real-time", "streaming"],
                    "priority": "high",
                    "confidence": 0.8,
                    "impact_level": "high",
                    "reasoning": "Real-time requirements imply performance constraints",
                }

        # Infer scalability from volume mentions
        volume_indicators = ["petabyte", "terabyte", "large scale", "big data", "massive"]
        if any(indicator in text.lower() for indicator in volume_indicators):
            if "scalability" not in explicit_constraints:
                implicit["scalability"] = {
                    "mentioned": False,
                    "inferred": True,
                    "keywords": volume_indicators,
                    "priority": "high",
                    "confidence": 0.7,
                    "impact_level": "high",
                    "reasoning": "Large data volumes imply scalability requirements",
                }

        return implicit

    def _extract_preferences(self, text: str) -> dict[str, Any]:
        """Extract user preferences from the text"""
        preferences = {}

        # Extract preference indicators
        if re.search(r"\b(?:prefer|like|want|need|require)\b", text):
            preferences["has_preferences"] = True

        # Extract technology preferences
        if re.search(r"\b(?:serverless|managed|self-managed|open source)\b", text):
            if "serverless" in text:
                preferences["deployment_preference"] = "serverless"
            elif "managed" in text:
                preferences["deployment_preference"] = "managed"
            elif "self-managed" in text:
                preferences["deployment_preference"] = "self-managed"

        # Extract cost preferences
        if re.search(r"\b(?:cost-effective|cheap|budget|expensive)\b", text):
            preferences["cost_sensitivity"] = "high"

        return preferences

    def _extract_keywords(self, text: str) -> list[str]:
        """Extract important keywords from the text"""
        # Common data engineering keywords
        keywords = [
            "data",
            "analytics",
            "pipeline",
            "warehouse",
            "lake",
            "streaming",
            "batch",
            "real-time",
            "etl",
            "ml",
            "ai",
            "visualization",
            "dashboard",
            "governance",
            "security",
            "compliance",
            "scalable",
            "performance",
        ]

        found_keywords = []
        for keyword in keywords:
            if keyword in text:
                found_keywords.append(keyword)

        return found_keywords

    def _extract_architecture_patterns(self, text: str) -> list[str]:
        """Extract architecture patterns from the text"""
        patterns = []

        for pattern_name, pattern_regex in self.architecture_patterns.items():
            if re.search(pattern_regex, text, re.IGNORECASE):
                patterns.append(pattern_name)

        return patterns

    def _extract_business_requirements(self, text: str) -> list[str]:
        """Extract business-focused requirements"""
        business_requirements = []

        # Look for business-oriented phrases
        business_patterns = [
            r"business intelligence",
            r"reporting",
            r"dashboard",
            r"analytics",
            r"insights",
            r"decision making",
            r"kpi",
            r"metrics",
            r"revenue",
            r"customer",
            r"market",
        ]

        for sentence in _SENTENCE_SPLIT_RE.split(text):
            for pattern in business_patterns:
                if re.search(pattern, sentence, re.IGNORECASE):
                    business_requirements.append(sentence)
                    break

        return list(set(business_requirements))

    def _extract_technical_requirements(self, text: str) -> list[str]:
        """Extract technical requirements"""
        technical_requirements = []

        # Look for technical phrases
        technical_patterns = [
            r"performance",
            r"scalability",
            r"latency",
            r"throughput",
            r"availability",
            r"security",
            r"encryption",
            r"backup",
            r"disaster recovery",
            r"monitoring",
        ]

        for sentence in _SENTENCE_SPLIT_RE.split(text):
            for pattern in technical_patterns:
                if re.search(pattern, sentence, re.IGNORECASE):
                    technical_requirements.append(sentence)
                    break

        return list(set(technical_requirements))

    def _extract_specific_constraints(self, text: str) -> dict[str, Any]:
        """Extract specific constraint values with enhanced parsing"""
        constraints = {}

        # Extract budget constraints with multiple formats (handle normalized text with spaces instead of commas)
        budget_patterns = [
            r"(?:budget|cost).*?\$?(\d+(?:[\s,]\d{3})*(?:\.\d{2})?)\s*(?:k|thousand|million|m|billion|b)?",
            r"\$(\d+(?:[\s,]\d{3})*(?:\.\d{2})?)\s*(?:k|thousand|million|m|billion|b)?\s*(?:budget|cost|dollar)",
            r"(\d+(?:[\s,]\d{3})*(?:\.\d{2})?)\s*(?:k|thousand|million|m|billion|b)?\s*(?:budget|cost|dollar)",
        ]

        for pattern in budget_patterns:
            budget_match = re.search(pattern, text, re.IGNORECASE)
            if budget_match:
                value = budget_match.group(1)
                # Check if multiplier is in the same match
                multiplier = 1
                full_match = budget_match.group(0)
                if re.search(r"\b(k|thousand)\b", full_match, re.IGNORECASE):
                    multiplier = 1000
                elif re.search(r"\b(m|million)\b", full_match, re.IGNORECASE):
                    multiplier = 1000000
                elif re.search(r"\b(b|billion)\b", full_match, re.IGNORECASE):
                    multiplier = 1000000000

                # Clean up the value by removing spaces and keeping commas
                clean_value = value.replace(" ", ",") if " " in value else value
                constraints["budget"] = {
                    "mentioned": True,
                    "value": clean_value,
                    "multiplier": multiplier,
                    "currency": "USD",
                    "confidence": 0.9,
                }
                break

        # Extract timeline constraints with multiple formats
        timeline_patterns = [
            r"(\d+)\s*(day|week|month|year)s?",
            r"(?:in|within|by)\s*(\d+)\s*(day|week|month|year)s?",
            r"(\d+)\s*-\s*(\d+)\s*(day|week|month|year)s?",  # Range
            r"(?:asap|urgent|immediately|quickly)",
        ]

        for pattern in timeline_patterns:
            timeline_match = re.search(pattern, text, re.IGNORECASE)
            if timeline_match:
                if pattern == r"(?:asap|urgent|immediately|quickly)":
                    constraints["timeline"] = {
                        "mentioned": True,
                        "urgency": "high",
                        "value": "immediate",
                        "confidence": 0.8,
                    }
                else:
                    constraints["timeline"] = {
                        "mentioned": True,
                        "value": timeline_match.group(1),
                        "unit": timeline_match.group(2),
                        "confidence": 0.9,
                    }
                    # Handle range if present
                    if len(timeline_match.groups()) > 2:
                        constraints["timeline"]["max_value"] = timeline_match.group(2)
                break

        # Extract data volume constraints with comprehensive units
        volume_patterns = [
            r"(\d+(?:\.\d+)?)\s*(kb|mb|gb|tb|pb|eb|kilobyte|megabyte|gigabyte|terabyte|petabyte|exabyte)s?",
            r"(\d+(?:\.\d+)?)\s*(million|billion|trillion)\s*(?:record|row|file)s?",
            r"(\d+(?:\.\d+)?)\s*(?:record|row|file)s?",
        ]

        for pattern in volume_patterns:
            volume_match = re.search(pattern, text, re.IGNORECASE)
            if volume_match:
                value = volume_match.group(1)
                unit = (
                    volume_match.group(2).upper() if len(volume_match.groups()) > 1 else "RECORDS"
                )

                # Normalize units
                unit_mapping = {
                    "KILOBYTE": "KB",
                    "MEGABYTE": "MB",
                    "GIGABYTE": "GB",
                    "TERABYTE": "TB",
                    "PETABYTE": "PB",
                    "EXABYTE": "EB",
                }
                unit = unit_mapping.get(unit, unit)

                constraints["data_volume"] = {
                    "mentioned": True,
                    "value": value,
                    "unit": unit,
                    "confidence": 0.9,
                }
                break

        # Extract performance constraints
        performance_patterns = [
            r"(\d+(?:\.\d+)?)\s*(ms|millisecond|second|minute)s?\s*(?:latency|response time|query time)",
            r"(?:latency|response time|query time).*?(\d+(?:\.\d+)?)\s*(ms|millisecond|second|minute)s?",
            r"(\d+(?:\.\d+)?)\s*(?:qps|queries per second|requests per second|rps)",
            r"99\.(\d+)%?\s*(?:uptime|availability|sla)",
        ]

        for pattern in performance_patterns:
            perf_match = re.search(pattern, text, re.IGNORECASE)
            if perf_match:
                if "uptime" in pattern or "availability" in pattern:
                    constraints["availability"] = {
                        "mentioned": True,
                        "sla": f"99.{perf_match.group(1)}%",
                        "confidence": 0.9,
                    }
                else:
                    constraints["performance"] = {
                        "mentioned": True,
                        "value": perf_match.group(1),
                        "unit": perf_match.group(2) if len(perf_match.groups()) > 1 else "metric",
                        "confidence": 0.9,
                    }
                break

        # Extract user/concurrency constraints
        user_patterns = [
            r"(\d+(?:,\d{3})*)\s*(?:concurrent\s*)?users?",
            r"(\d+(?:,\d{3})*)\s*(?:simultaneous|parallel)\s*(?:access|connection|session)s?",
        ]

        for pattern in user_patterns:
            user_match = re.search(pattern, text, re.IGNORECASE)
            if user_match:
                constraints["user_concurrency"] = {
                    "mentioned": True,
                    "value": user_match.group(1),
                    "confidence": 0.8,
                }
                break

        # Extract region/geographic constraints
        region_patterns = [
            r"\b(us-east-\d+|us-west-\d+|eu-west-\d+|eu-central-\d+|ap-south-\d+|ap-southeast-\d+|ap-northeast-\d+)\b",
            r"\b(united states|europe|asia|north america|eu|us|asia pacific)\b",
            r"(?:data residency|data sovereignty|geographic|region|multi-region)",
        ]

        for pattern in region_patterns:
            region_match = re.search(pattern, text, re.IGNORECASE)
            if region_match:
                constraints["region"] = {
                    "mentioned": True,
                    "value": region_match.group(1) if region_match.groups() else "specified",
                    "confidence": 0.8,
                }
                break

        return constraints

    def _determine_constraint_priority(self, constraint_type: str, text: str) -> str:
        """Determine the priority of a constraint based on context"""
        # High priority indicators
        high_priority_words = ["critical", "must", "required", "essential", "mandatory"]
        medium_priority_words = ["important", "should", "prefer", "want"]

        constraint_context = self._get_constraint_context(constraint_type, text)

        for word in high_priority_words:
            if word in constraint_context:
                return "high"

        for word in medium_priority_words:
            if word in constraint_context:
                return "medium"

        return "low"

    def _get_constraint_context(self, constraint_type: str, text: str) -> str:
        """Get the context around a constraint mention"""
        pattern = self.constraint_patterns[constraint_type]
        match = re.search(pattern, text, re.IGNORECASE)

        if match:
            start = max(0, match.start() - 50)
            end = min(len(text), match.end() + 50)
            return text[start:end]

        return ""

    def _determine_complexity(self, text: str, analysis: RequirementsAnalysis) -> ComplexityLevel:
        """Determine the complexity level of the requirements"""
        complexity_score = 0

        # Check for high complexity indicators
        for indicator in self.complexity_indicators["high"]:
            if indicator in text:
                complexity_score += 3

        # Check for medium complexity indicators
        for indicator in self.complexity_indicators["medium"]:
            if indicator in text:
                complexity_score += 2

        # Check for low complexity indicators
        for indicator in self.complexity_indicators["low"]:
            if indicator in text:
                complexity_score += 1

        # Factor in number of services and use cases
        complexity_score += len(analysis.aws_services) * 0.5
        complexity_score += len(analysis.use_cases) * 0.5
        complexity_score += len(analysis.constraints) * 0.3

        if complexity_score >= 6:
            return ComplexityLevel.HIGH
        elif complexity_score >= 3:
            return ComplexityLevel.MEDIUM
        else:
            return ComplexityLevel.LOW

    def _calculate_confidence_score(self, analysis: RequirementsAnalysis) -> float:
        """Calculate comprehensive confidence score for the analysis"""
        score = 0.0

        # Component-based scoring with individual confidence weights
        # (calculated but not used in final score - kept for potential future use)
        # component_scores = self._calculate_component_confidence_scores(analysis)

        # Use case confidence (30% weight)
        if analysis.use_cases:
            use_case_confidence = self._calculate_use_case_aggregate_confidence(analysis)
            score += 0.3 * use_case_confidence

        # AWS service confidence (25% weight)
        if analysis.aws_services:
            service_confidence = self._calculate_service_aggregate_confidence(analysis)
            score += 0.25 * service_confidence

        # Constraint confidence (20% weight)
        if analysis.constraints:
            constraint_confidence = self._calculate_constraint_aggregate_confidence(analysis)
            score += 0.2 * constraint_confidence

        # Text quality and specificity (15% weight)
        text_quality_score = self._calculate_text_quality_score(analysis)
        score += 0.15 * text_quality_score

        # Pattern and keyword confidence (10% weight)
        pattern_keyword_score = self._calculate_pattern_keyword_confidence(analysis)
        score += 0.1 * pattern_keyword_score

        # Apply consistency bonuses and penalties
        score = self._apply_confidence_adjustments(score, analysis)

        return min(max(score, 0.0), 1.0)

    def _calculate_component_confidence_scores(
        self, analysis: RequirementsAnalysis
    ) -> dict[str, dict[str, float] | float]:
        """Calculate confidence scores for individual components"""
        scores: dict[str, dict[str, float] | float] = {}

        # Use case confidence scores
        if hasattr(self, "_use_case_confidence"):
            scores["use_cases"] = self._use_case_confidence
        else:
            scores["use_cases"] = dict.fromkeys(analysis.use_cases, 0.7)

        # Service confidence scores
        if hasattr(self, "_service_confidence"):
            scores["services"] = self._service_confidence
        else:
            scores["services"] = dict.fromkeys(analysis.aws_services, 0.8)

        # Constraint confidence scores
        constraint_scores = {}
        for constraint_type, constraint_data in analysis.constraints.items():
            if isinstance(constraint_data, dict):
                constraint_scores[constraint_type] = constraint_data.get("confidence", 0.6)
            else:
                constraint_scores[constraint_type] = 0.6
        scores["constraints"] = constraint_scores

        return scores

    def _calculate_use_case_aggregate_confidence(self, analysis: RequirementsAnalysis) -> float:
        """Calculate aggregate confidence for use cases"""
        if not analysis.use_cases:
            return 0.0

        use_case_scores = []
        for use_case in analysis.use_cases:
            confidence = self._calculate_individual_use_case_confidence(use_case, analysis)
            use_case_scores.append(confidence)

        # Weighted average with higher weight for top confidence scores
        use_case_scores.sort(reverse=True)
        if len(use_case_scores) == 1:
            return use_case_scores[0]
        elif len(use_case_scores) == 2:
            return 0.7 * use_case_scores[0] + 0.3 * use_case_scores[1]
        else:
            return (
                0.5 * use_case_scores[0]
                + 0.3 * use_case_scores[1]
                + 0.2 * sum(use_case_scores[2:]) / len(use_case_scores[2:])
            )

    def _calculate_individual_use_case_confidence(
        self, use_case: str, analysis: RequirementsAnalysis
    ) -> float:
        """Calculate confidence for an individual use case"""
        base_confidence = 0.6

        # Check for explicit mention
        if use_case.replace("_", " ") in analysis.original_text.lower():
            base_confidence += 0.2

        # Check for supporting keywords
        supporting_keywords = self._get_use_case_supporting_keywords(use_case)
        keyword_matches = sum(
            1 for keyword in supporting_keywords if keyword in analysis.original_text.lower()
        )
        base_confidence += min(keyword_matches * 0.05, 0.15)

        # Check for related AWS services
        related_services = self._get_services_for_use_case(use_case)
        service_matches = len(set(analysis.aws_services) & set(related_services))
        base_confidence += min(service_matches * 0.08, 0.2)

        # Check for supporting constraints
        supporting_constraints = self._get_use_case_supporting_constraints(use_case)
        constraint_matches = len(set(analysis.constraints.keys()) & set(supporting_constraints))
        base_confidence += min(constraint_matches * 0.05, 0.1)

        return min(base_confidence, 1.0)

    def _calculate_service_aggregate_confidence(self, analysis: RequirementsAnalysis) -> float:
        """Calculate aggregate confidence for AWS services"""
        if not analysis.aws_services:
            return 0.0

        service_scores = []
        for service in analysis.aws_services:
            confidence = self._calculate_individual_service_confidence(service, analysis)
            service_scores.append(confidence)

        # Average with bonus for service relationships
        avg_confidence = sum(service_scores) / len(service_scores)

        # Bonus for service compatibility
        compatibility_bonus = self._calculate_service_compatibility_bonus(analysis.aws_services)

        return min(avg_confidence + compatibility_bonus, 1.0)

    def _calculate_individual_service_confidence(
        self, service: str, analysis: RequirementsAnalysis
    ) -> float:
        """Calculate confidence for an individual AWS service"""
        # Check if we have stored confidence from extraction
        if hasattr(self, "_service_confidence") and service in self._service_confidence:
            return self._service_confidence[service]

        # Default confidence based on explicit mention
        service_patterns = self.aws_service_patterns.get(service, "")
        if service_patterns and re.search(service_patterns, analysis.original_text, re.IGNORECASE):
            return 0.9  # High confidence for explicit mention

        return 0.7  # Medium confidence for inferred services

    def _calculate_constraint_aggregate_confidence(self, analysis: RequirementsAnalysis) -> float:
        """Calculate aggregate confidence for constraints"""
        if not analysis.constraints:
            return 0.0

        constraint_scores = []
        for _constraint_type, constraint_data in analysis.constraints.items():
            if isinstance(constraint_data, dict):
                confidence = constraint_data.get("confidence", 0.6)
                # Adjust confidence based on specificity
                if constraint_data.get("value"):
                    confidence += 0.1  # Bonus for specific values
                if constraint_data.get("impact_level") == "high":
                    confidence += 0.05  # Bonus for high impact
                constraint_scores.append(min(confidence, 1.0))
            else:
                constraint_scores.append(0.6)

        return sum(constraint_scores) / len(constraint_scores)

    def _calculate_text_quality_score(self, analysis: RequirementsAnalysis) -> float:
        """Calculate confidence based on text quality and specificity"""
        text = analysis.original_text
        word_count = len(text.split())

        # Base score based on text length
        if word_count < 5:
            length_score = 0.2
        elif word_count < 15:
            length_score = 0.5
        elif word_count < 50:
            length_score = 0.8
        else:
            length_score = 1.0

        # Specificity score based on technical terms
        technical_terms = [
            "aws",
            "cloud",
            "data",
            "analytics",
            "pipeline",
            "warehouse",
            "lake",
            "streaming",
            "batch",
            "real-time",
            "etl",
            "ml",
            "ai",
            "dashboard",
            "governance",
            "security",
            "compliance",
            "scalable",
            "performance",
        ]

        technical_term_count = sum(1 for term in technical_terms if term in text.lower())
        specificity_score = min(technical_term_count / 10, 1.0)

        # Structure score based on sentence structure
        sentence_count = len([s for s in text.split(".") if s.strip()])
        structure_score = min(sentence_count / 5, 1.0)

        return 0.4 * length_score + 0.4 * specificity_score + 0.2 * structure_score

    def _calculate_pattern_keyword_confidence(self, analysis: RequirementsAnalysis) -> float:
        """Calculate confidence based on patterns and keywords"""
        pattern_score = 0.0
        keyword_score = 0.0

        # Pattern confidence
        if analysis.identified_patterns:
            pattern_score = min(len(analysis.identified_patterns) / 3, 1.0)

        # Keyword confidence
        if analysis.extracted_keywords:
            keyword_score = min(len(analysis.extracted_keywords) / 8, 1.0)

        return 0.6 * pattern_score + 0.4 * keyword_score

    def _apply_confidence_adjustments(
        self, base_score: float, analysis: RequirementsAnalysis
    ) -> float:
        """Apply bonuses and penalties to the confidence score"""
        adjusted_score = base_score

        # Consistency bonus: related components support each other
        consistency_bonus = self._calculate_consistency_bonus(analysis)
        adjusted_score += consistency_bonus

        # Completeness bonus: comprehensive requirements
        completeness_bonus = self._calculate_completeness_bonus(analysis)
        adjusted_score += completeness_bonus

        # Ambiguity penalty: conflicting or unclear requirements
        ambiguity_penalty = self._calculate_ambiguity_penalty(analysis)
        adjusted_score -= ambiguity_penalty

        # Complexity adjustment: very complex requirements may have lower confidence
        complexity_adjustment = self._calculate_complexity_confidence_adjustment(analysis)
        adjusted_score += complexity_adjustment

        return adjusted_score

    def _calculate_consistency_bonus(self, analysis: RequirementsAnalysis) -> float:
        """Calculate bonus for consistent and related components"""
        bonus = 0.0

        # Check use case and service alignment
        for use_case in analysis.use_cases:
            expected_services = set(self._get_services_for_use_case(use_case))
            actual_services = set(analysis.aws_services)
            overlap = len(expected_services & actual_services)
            if overlap > 0:
                bonus += 0.02 * overlap

        # Check constraint and use case alignment
        for constraint_type in analysis.constraints:
            supporting_use_cases = self._get_constraint_supporting_use_cases(constraint_type)
            if any(uc in analysis.use_cases for uc in supporting_use_cases):
                bonus += 0.01

        return min(bonus, 0.1)

    def _calculate_completeness_bonus(self, analysis: RequirementsAnalysis) -> float:
        """Calculate bonus for comprehensive requirements"""
        bonus = 0.0

        # Bonus for having multiple component types
        component_types = 0
        if analysis.use_cases:
            component_types += 1
        if analysis.aws_services:
            component_types += 1
        if analysis.constraints:
            component_types += 1
        if analysis.business_requirements:
            component_types += 1
        if analysis.technical_requirements:
            component_types += 1

        bonus += (component_types - 1) * 0.02

        return min(bonus, 0.08)

    def _calculate_ambiguity_penalty(self, analysis: RequirementsAnalysis) -> float:
        """Calculate penalty for ambiguous or conflicting requirements"""
        penalty = 0.0

        # Check for conflicting services (e.g., multiple data warehouse solutions)
        conflicting_services = self._detect_conflicting_services(analysis.aws_services)
        penalty += len(conflicting_services) * 0.02

        # Check for vague language
        vague_terms = ["maybe", "possibly", "might", "could", "perhaps", "some", "various"]
        vague_count = sum(1 for term in vague_terms if term in analysis.original_text.lower())
        penalty += vague_count * 0.01

        return min(penalty, 0.05)

    def _calculate_complexity_confidence_adjustment(self, analysis: RequirementsAnalysis) -> float:
        """Calculate confidence adjustment based on complexity"""
        if analysis.complexity_level == ComplexityLevel.HIGH:
            return -0.02  # Slight penalty for high complexity
        elif analysis.complexity_level == ComplexityLevel.LOW:
            return 0.02  # Slight bonus for low complexity
        return 0.0

    def _get_use_case_supporting_keywords(self, use_case: str) -> list[str]:
        """Get supporting keywords for a use case"""
        keyword_map = {
            "data_lake": ["centralized", "repository", "raw data", "unstructured", "structured"],
            "data_warehouse": [
                "structured",
                "dimensional",
                "star schema",
                "analytics",
                "reporting",
            ],
            "analytics_platform": ["insights", "analysis", "exploration", "visualization"],
            "ml_pipeline": ["model", "training", "prediction", "feature", "algorithm"],
            "streaming_analytics": ["real-time", "live", "continuous", "event", "stream"],
            "batch_processing": ["scheduled", "bulk", "overnight", "periodic"],
            "data_governance": ["quality", "lineage", "compliance", "stewardship", "policy"],
            "business_intelligence": ["dashboard", "report", "kpi", "metrics", "executive"],
            "etl_pipeline": ["extract", "transform", "load", "integration", "migration"],
            "data_science": ["experiment", "research", "jupyter", "notebook", "statistical"],
        }
        return keyword_map.get(use_case, [])

    def _get_use_case_supporting_constraints(self, use_case: str) -> list[str]:
        """Get constraints that typically support a use case"""
        constraint_map = {
            "streaming_analytics": ["performance", "scalability"],
            "ml_pipeline": ["performance", "scalability", "cost"],
            "data_governance": ["security", "compliance"],
            "business_intelligence": ["performance", "availability"],
            "data_warehouse": ["performance", "scalability", "cost"],
        }
        return constraint_map.get(use_case, [])

    def _calculate_service_compatibility_bonus(self, services: list[str]) -> float:
        """Calculate bonus for compatible service combinations"""
        bonus = 0.0

        for service in services:
            if service in self.aws_service_relationships:
                compatible_services = self.aws_service_relationships[service]["commonly_used_with"]
                compatible_count = len(set(services) & set(compatible_services))
                bonus += compatible_count * 0.01

        return min(bonus, 0.05)

    def _get_constraint_supporting_use_cases(self, constraint_type: str) -> list[str]:
        """Get use cases that typically have this constraint"""
        use_case_map = {
            "performance": ["streaming_analytics", "real_time_dashboard", "ml_pipeline"],
            "scalability": ["data_lake", "streaming_analytics", "ml_pipeline"],
            "security": ["data_governance", "security_compliance"],
            "cost": ["cost_optimization", "data_archival"],
            "compliance": ["data_governance", "security_compliance"],
        }
        return use_case_map.get(constraint_type, [])

    def _detect_conflicting_services(self, services: list[str]) -> list[str]:
        """Detect potentially conflicting service combinations.

        Note: Athena and Redshift are NOT conflicting — Athena is a serverless
        query engine while Redshift is a data warehouse. They are complementary
        and commonly used together in data lake architectures.
        """
        conflicts = []

        # Streaming conflicts — using two competing streaming platforms
        streaming_services = ["KINESIS", "KAFKA"]
        streaming_count = sum(1 for service in services if service in streaming_services)
        if streaming_count > 1:
            conflicts.append("multiple_streaming_platforms")

        return conflicts

    def identify_use_cases(self, analysis: RequirementsAnalysis) -> list[UseCase]:
        """Identify detailed use cases from the analysis"""
        use_cases = []

        for use_case_name in analysis.use_cases:
            use_case = UseCase(
                name=use_case_name,
                description=self._get_use_case_description(use_case_name),
                confidence=self._calculate_use_case_confidence(use_case_name, analysis),
                keywords=self._get_use_case_keywords(use_case_name, analysis),
            )
            use_cases.append(use_case)

        return sorted(use_cases, key=lambda x: x.confidence, reverse=True)

    def extract_constraints(self, analysis: RequirementsAnalysis) -> list[Constraint]:
        """Extract detailed constraints from the analysis"""
        constraints = []

        for constraint_type, constraint_data in analysis.constraints.items():
            if isinstance(constraint_data, dict) and constraint_data.get("mentioned"):
                constraint = Constraint(
                    type=constraint_type,
                    description=self._get_constraint_description(constraint_type, constraint_data),
                    value=constraint_data.get("value"),
                    priority=constraint_data.get("priority", "medium"),
                )
                constraints.append(constraint)

        return constraints

    def _get_use_case_description(self, use_case_name: str) -> str:
        """Get description for a use case"""
        descriptions = {
            "data_lake": "Centralized repository for storing structured and unstructured data",
            "data_warehouse": "Structured data storage optimized for analytics and reporting",
            "analytics_platform": "Comprehensive platform for data analysis and insights",
            "ml_pipeline": "End-to-end machine learning workflow and model deployment",
            "streaming_analytics": "Real-time data processing and analysis",
            "batch_processing": "Scheduled processing of large data volumes",
            "data_governance": "Data quality, lineage, and compliance management",
            "data_catalog": "Metadata management and data discovery",
            "business_intelligence": "Reporting, dashboards, and business insights",
            "etl_pipeline": "Extract, transform, and load data processing",
            "data_science": "Data exploration, experimentation, and model development",
            "api_access": "Programmatic access to data and services",
        }
        return descriptions.get(use_case_name, f"Use case: {use_case_name}")

    def _calculate_use_case_confidence(
        self, use_case_name: str, analysis: RequirementsAnalysis
    ) -> float:
        """Calculate confidence for a specific use case"""
        base_confidence = 0.6

        # Increase confidence based on supporting evidence
        if use_case_name in analysis.original_text.lower():
            base_confidence += 0.2

        # Check for related AWS services
        related_services = self._get_related_aws_services(use_case_name)
        matching_services = set(analysis.aws_services) & set(related_services)
        if matching_services:
            base_confidence += 0.1 * len(matching_services)

        return min(base_confidence, 1.0)

    def _get_use_case_keywords(
        self, use_case_name: str, analysis: RequirementsAnalysis
    ) -> list[str]:
        """Get keywords associated with a use case"""
        keyword_map = {
            "data_lake": ["storage", "raw data", "centralized", "s3"],
            "data_warehouse": ["structured", "analytics", "redshift", "dwh"],
            "analytics_platform": ["analysis", "insights", "reporting", "bi"],
            "ml_pipeline": ["machine learning", "model", "training", "sagemaker"],
            "streaming_analytics": ["real-time", "streaming", "kinesis", "live"],
            "batch_processing": ["scheduled", "batch", "etl", "processing"],
            "data_governance": ["quality", "lineage", "compliance", "governance"],
            "data_catalog": ["metadata", "discovery", "catalog", "glue"],
            "business_intelligence": [
                "dashboard",
                "reporting",
                "visualization",
                "quicksight",
            ],
            "etl_pipeline": ["extract", "transform", "load", "pipeline"],
            "data_science": ["jupyter", "notebook", "experimentation", "research"],
            "api_access": ["api", "programmatic", "rest", "integration"],
        }
        return keyword_map.get(use_case_name, [])

    def _get_related_aws_services(self, use_case_name: str) -> list[str]:
        """Get AWS services commonly used for a use case"""
        service_map = {
            "data_lake": ["S3", "GLUE", "LAKEFORMATION", "ATHENA"],
            "data_warehouse": ["REDSHIFT", "S3", "GLUE", "QUICKSIGHT"],
            "analytics_platform": ["ATHENA", "QUICKSIGHT", "EMR", "GLUE"],
            "ml_pipeline": ["SAGEMAKER", "S3", "GLUE", "LAMBDA"],
            "streaming_analytics": ["KINESIS", "LAMBDA", "OPENSEARCH", "S3"],
            "batch_processing": ["EMR", "GLUE", "LAMBDA", "S3"],
            "data_governance": ["LAKEFORMATION", "GLUE", "IAM", "CLOUDWATCH"],
            "data_catalog": ["GLUE", "LAKEFORMATION", "S3"],
            "business_intelligence": ["QUICKSIGHT", "ATHENA", "REDSHIFT"],
            "etl_pipeline": ["GLUE", "EMR", "LAMBDA", "S3"],
            "data_science": ["SAGEMAKER", "EMR", "S3", "LAMBDA"],
            "api_access": ["LAMBDA", "IAM", "S3"],
        }
        return service_map.get(use_case_name, [])

    def _get_constraint_description(self, constraint_type: str, constraint_data: dict) -> str:
        """Get description for a constraint"""
        descriptions = {
            "cost": "Budget and cost considerations",
            "performance": "Performance and latency requirements",
            "security": "Security and compliance requirements",
            "scalability": "Scalability and growth requirements",
            "availability": "Availability and reliability requirements",
            "compliance": "Regulatory and compliance requirements",
            "region": "Geographic and regional requirements",
            "timeline": "Timeline and delivery requirements",
        }

        base_description = descriptions.get(constraint_type, f"Constraint: {constraint_type}")

        if "value" in constraint_data:
            base_description += f" (Value: {constraint_data['value']})"

        return base_description

    def validate_requirements(self, analysis: RequirementsAnalysis) -> RequirementsValidationResult:
        """
        Validate requirements analysis and identify areas needing clarification

        Args:
            analysis: RequirementsAnalysis object to validate

        Returns:
            RequirementsValidationResult: Comprehensive validation results with suggestions
        """
        logger.info("Validating requirements analysis...")

        validation_result = RequirementsValidationResult(
            is_valid=True,
            confidence_level=self._get_confidence_level(analysis.confidence_score),
            validation_score=analysis.confidence_score,
        )

        # Validate completeness
        self._validate_completeness(analysis, validation_result)

        # Validate consistency
        self._validate_consistency(analysis, validation_result)

        # Validate feasibility
        self._validate_feasibility(analysis, validation_result)

        # Validate specificity
        self._validate_specificity(analysis, validation_result)

        # Generate clarification questions
        validation_result.clarification_questions = self._generate_clarification_questions(analysis)

        # Determine overall validity
        validation_result.is_valid = (
            len(validation_result.issues) == 0 and analysis.confidence_score >= 0.6
        )

        logger.info(
            f"Validation complete. Valid: {validation_result.is_valid}, "
            f"Issues: {len(validation_result.issues)}, "
            f"Questions: {len(validation_result.clarification_questions)}"
        )

        return validation_result

    def _validate_completeness(
        self, analysis: RequirementsAnalysis, result: RequirementsValidationResult
    ) -> None:
        """Validate that requirements have sufficient completeness"""

        # Check for missing critical components
        if not analysis.use_cases:
            result.issues.append("No clear use cases identified")
            result.missing_components.append("use_cases")
            result.suggestions.append(
                "Specify what you want to accomplish (e.g., data lake, analytics, ML pipeline)"
            )

        if not analysis.aws_services:
            result.warnings.append(
                "No AWS services mentioned - will need to recommend appropriate services"
            )
            result.missing_components.append("aws_services")
            result.suggestions.append(
                "Consider mentioning preferred AWS services or let us recommend them"
            )

        if not analysis.constraints:
            result.warnings.append(
                "No constraints specified - may lead to over-engineered or unsuitable solutions"
            )
            result.missing_components.append("constraints")
            result.suggestions.append(
                "Provide constraints like budget, timeline, performance requirements, or compliance needs"
            )

        # Check for minimal text length
        word_count = len(analysis.original_text.split())
        if word_count < 10:
            result.issues.append("Requirements description is too brief")
            result.suggestions.append("Provide more detailed description of your needs and goals")

        # Check for business context
        if not analysis.business_requirements and not analysis.technical_requirements:
            result.warnings.append("Limited business or technical context provided")
            result.suggestions.append("Describe the business problem you're trying to solve")

    def _validate_consistency(
        self, analysis: RequirementsAnalysis, result: RequirementsValidationResult
    ) -> None:
        """Validate internal consistency of requirements"""

        # Check use case and service alignment
        for use_case in analysis.use_cases:
            expected_services = set(self._get_services_for_use_case(use_case))
            actual_services = set(analysis.aws_services)

            if expected_services and not (expected_services & actual_services):
                result.warnings.append(
                    f"Use case '{use_case}' typically requires services like {list(expected_services)[:3]}"
                )

        # Check for conflicting services
        conflicts = self._detect_conflicting_services(analysis.aws_services)
        for conflict in conflicts:
            result.issues.append(f"Potential service conflict detected: {conflict}")
            result.suggestions.append("Clarify which approach you prefer or if you need both")

        # Check constraint conflicts
        constraint_conflicts = self._detect_constraint_conflicts(analysis.constraints)
        for conflict in constraint_conflicts:
            result.warnings.append(f"Potential constraint conflict: {conflict}")

    def _validate_feasibility(
        self, analysis: RequirementsAnalysis, result: RequirementsValidationResult
    ) -> None:
        """Validate technical and business feasibility"""

        # Check for unrealistic combinations
        if analysis.complexity_level == ComplexityLevel.HIGH:
            if any(
                constraint.get("timeline", {}).get("value") == "1"
                and constraint.get("timeline", {}).get("unit") in ["week", "month"]
                for constraint in analysis.constraints.values()
                if isinstance(constraint, dict)
            ):
                result.issues.append(
                    "High complexity solution with very short timeline may not be feasible"
                )
                result.suggestions.append("Consider phased approach or extended timeline")

        # Check budget vs complexity alignment
        if "budget" in analysis.constraints and analysis.complexity_level == ComplexityLevel.HIGH:
            budget_data = analysis.constraints["budget"]
            if isinstance(budget_data, dict) and budget_data.get("value"):
                try:
                    budget_value = float(budget_data["value"].replace(",", ""))
                    multiplier = budget_data.get("multiplier", 1)
                    total_budget = budget_value * multiplier

                    if total_budget < 10000:  # Less than $10k for high complexity
                        result.warnings.append(
                            "Budget may be insufficient for high complexity solution"
                        )
                        result.suggestions.append(
                            "Consider simplified approach or increased budget"
                        )
                except (ValueError, TypeError):
                    pass

        # Check service dependencies
        for service in analysis.aws_services:
            if service in self.aws_service_relationships:
                dependencies = self.aws_service_relationships[service]["dependencies"]
                missing_deps = [dep for dep in dependencies if dep not in analysis.aws_services]
                if missing_deps:
                    result.warnings.append(f"{service} typically requires {missing_deps}")

    def _validate_specificity(
        self, analysis: RequirementsAnalysis, result: RequirementsValidationResult
    ) -> None:
        """Validate specificity and clarity of requirements"""

        # Check for vague language
        vague_terms = [
            "some",
            "various",
            "multiple",
            "several",
            "many",
            "few",
            "maybe",
            "possibly",
            "might",
        ]
        vague_count = sum(1 for term in vague_terms if term in analysis.original_text.lower())

        if vague_count > 2:
            result.warnings.append(
                "Requirements contain vague language that may lead to misunderstandings"
            )
            result.suggestions.append(
                "Be more specific about quantities, timelines, and requirements"
            )

        # Check for missing quantitative details
        quantitative_missing = []

        if "performance" in analysis.constraints:
            perf_constraint = analysis.constraints["performance"]
            if isinstance(perf_constraint, dict) and not perf_constraint.get("value"):
                quantitative_missing.append(
                    "performance metrics (e.g., query response time, throughput)"
                )

        if "data_volume" not in analysis.constraints and "scalability" in analysis.constraints:
            quantitative_missing.append("expected data volume")

        if "user_concurrency" not in analysis.constraints and "performance" in analysis.constraints:
            quantitative_missing.append("expected number of users")

        if quantitative_missing:
            result.suggestions.append(f"Consider specifying: {', '.join(quantitative_missing)}")

    def _detect_constraint_conflicts(self, constraints: dict[str, Any]) -> list[str]:
        """Detect conflicting constraints"""
        conflicts = []

        # Cost vs Performance conflict
        if "cost" in constraints and "performance" in constraints:
            cost_priority = (
                constraints["cost"].get("priority", "medium")
                if isinstance(constraints["cost"], dict)
                else "medium"
            )
            perf_priority = (
                constraints["performance"].get("priority", "medium")
                if isinstance(constraints["performance"], dict)
                else "medium"
            )

            if cost_priority == "high" and perf_priority == "high":
                conflicts.append(
                    "High cost optimization and high performance requirements may conflict"
                )

        # Timeline vs Complexity conflict
        if "timeline" in constraints:
            timeline_data = constraints["timeline"]
            if isinstance(timeline_data, dict):
                if timeline_data.get("urgency") == "high" or (
                    timeline_data.get("value") and timeline_data.get("unit") == "week"
                ):
                    conflicts.append("Urgent timeline may conflict with quality and thoroughness")

        return conflicts

    def generate_clarification_questions(
        self, analysis: RequirementsAnalysis
    ) -> list[ClarificationQuestion]:
        """
        Generate targeted clarification questions based on analysis gaps and ambiguities

        Args:
            analysis: RequirementsAnalysis object

        Returns:
            List of ClarificationQuestion objects prioritized by importance
        """
        logger.info("Generating clarification questions...")

        questions = []

        # Use case clarification questions
        questions.extend(self._generate_use_case_questions(analysis))

        # Service clarification questions
        questions.extend(self._generate_service_questions(analysis))

        # Constraint clarification questions
        questions.extend(self._generate_constraint_questions(analysis))

        # Technical clarification questions
        questions.extend(self._generate_technical_questions(analysis))

        # Business clarification questions
        questions.extend(self._generate_business_questions(analysis))

        # Sort by priority (high -> medium -> low)
        priority_order = {"high": 0, "medium": 1, "low": 2}
        questions.sort(key=lambda q: priority_order.get(q.priority, 2))

        logger.info(f"Generated {len(questions)} clarification questions")
        return questions

    def _generate_clarification_questions(self, analysis: RequirementsAnalysis) -> list[str]:
        """Generate simple clarification questions as strings (for backward compatibility)"""
        detailed_questions = self.generate_clarification_questions(analysis)
        return [q.question for q in detailed_questions[:5]]  # Return top 5 as strings

    def _generate_use_case_questions(
        self, analysis: RequirementsAnalysis
    ) -> list[ClarificationQuestion]:
        """Generate use case clarification questions"""
        questions = []

        if not analysis.use_cases:
            questions.append(
                ClarificationQuestion(
                    question="What is the primary purpose of your data solution?",
                    category="use_case",
                    priority="high",
                    context="No clear use case identified",
                    suggested_answers=[
                        "Data lake for centralized storage",
                        "Data warehouse for analytics",
                        "Real-time streaming analytics",
                        "Machine learning pipeline",
                        "Business intelligence dashboards",
                    ],
                    reasoning="Understanding the primary use case is essential for recommending appropriate architecture",
                )
            )

        elif len(analysis.use_cases) > 3:
            questions.append(
                ClarificationQuestion(
                    question="Which of these use cases is most important to implement first?",
                    category="use_case",
                    priority="medium",
                    context=f"Multiple use cases identified: {', '.join(analysis.use_cases)}",
                    suggested_answers=analysis.use_cases,
                    reasoning="Prioritizing use cases helps focus on MVP and phased implementation",
                )
            )

        # Check for conflicting use cases
        if "streaming_analytics" in analysis.use_cases and "batch_processing" in analysis.use_cases:
            questions.append(
                ClarificationQuestion(
                    question="Do you need both real-time streaming and batch processing, or can you choose one approach?",
                    category="use_case",
                    priority="medium",
                    context="Both streaming and batch processing identified",
                    suggested_answers=[
                        "Both are needed (lambda architecture)",
                        "Primarily streaming with some batch",
                        "Primarily batch with some streaming",
                        "Only streaming is needed",
                        "Only batch is needed",
                    ],
                    reasoning="Clarifying processing patterns affects architecture complexity and cost",
                )
            )

        return questions

    def _generate_service_questions(
        self, analysis: RequirementsAnalysis
    ) -> list[ClarificationQuestion]:
        """Generate AWS service clarification questions"""
        questions = []

        # NOTE: We don't ask about AWS service preferences during initial clarification
        # The system will recommend appropriate services based on use case
        # Users can refine service selection later in the workflow

        # Check for missing critical services
        if hasattr(analysis, "suggested_services") and analysis.suggested_services:
            services_list = ", ".join(analysis.suggested_services[:3])
            service_word = (
                "these services" if len(analysis.suggested_services[:3]) > 1 else "this service"
            )

            questions.append(
                ClarificationQuestion(
                    question=f"Your use case typically requires {services_list}. Should we include {service_word}?",
                    category="service",
                    priority="medium",
                    context=f"Missing typical services for identified use case. Suggested: {services_list}",
                    suggested_answers=[
                        f"Yes, include {services_list}",
                        "Include some - let me specify which ones",
                        "No, I have alternative solutions",
                        "I'm not sure - please explain what each service does",
                    ],
                    reasoning=f"Ensuring necessary services ({services_list}) are included for complete solution",
                )
            )

        # Check for service conflicts
        if hasattr(analysis, "compatibility_warnings") and analysis.compatibility_warnings:
            questions.append(
                ClarificationQuestion(
                    question=f"There may be compatibility concerns: {analysis.compatibility_warnings[0]}. How should we address this?",
                    category="service",
                    priority="high",
                    context="Potential service compatibility issues",
                    suggested_answers=[
                        "Choose the best option for me",
                        "I want to use both approaches",
                        "Let me reconsider my requirements",
                        "Explain the trade-offs",
                    ],
                    reasoning="Resolving compatibility issues prevents implementation problems",
                )
            )

        return questions

    def _generate_constraint_questions(
        self, analysis: RequirementsAnalysis
    ) -> list[ClarificationQuestion]:
        """Generate constraint clarification questions"""
        questions = []

        # Budget questions
        if "cost" in analysis.constraints and "budget" not in analysis.constraints:
            questions.append(
                ClarificationQuestion(
                    question="What is your approximate budget range for this solution?",
                    category="constraint",
                    priority="high",
                    context="Cost sensitivity mentioned but no specific budget",
                    suggested_answers=[
                        "Under $10,000",
                        "$10,000 - $50,000",
                        "$50,000 - $100,000",
                        "Over $100,000",
                        "No specific budget limit",
                    ],
                    reasoning="Budget constraints significantly impact architecture decisions",
                )
            )

        # Timeline questions
        if "timeline" in analysis.constraints:
            timeline_data = analysis.constraints["timeline"]
            if isinstance(timeline_data, dict) and not timeline_data.get("value"):
                questions.append(
                    ClarificationQuestion(
                        question="What is your target timeline for implementing this solution?",
                        category="constraint",
                        priority="high",
                        context="Timeline mentioned but not specific",
                        suggested_answers=[
                            "1-2 months (MVP)",
                            "3-6 months (full solution)",
                            "6-12 months (comprehensive platform)",
                            "No specific deadline",
                            "As soon as possible",
                        ],
                        reasoning="Timeline affects scope and implementation approach",
                    )
                )

        # Performance questions
        if "performance" in analysis.constraints:
            perf_data = analysis.constraints["performance"]
            if isinstance(perf_data, dict) and not perf_data.get("value"):
                questions.append(
                    ClarificationQuestion(
                        question="What are your specific performance requirements?",
                        category="constraint",
                        priority="medium",
                        context="Performance mentioned but not quantified",
                        suggested_answers=[
                            "Sub-second query response",
                            "Under 5 seconds for most queries",
                            "Batch processing overnight is fine",
                            "Real-time processing required",
                            "Not sure - typical performance is fine",
                        ],
                        reasoning="Performance requirements drive service selection and configuration",
                    )
                )

        # Data volume questions
        if "data_volume" not in analysis.constraints and (
            "scalability" in analysis.constraints or "performance" in analysis.constraints
        ):
            questions.append(
                ClarificationQuestion(
                    question="What volume of data do you expect to handle?",
                    category="constraint",
                    priority="medium",
                    context="Scalability/performance mentioned but data volume unclear",
                    suggested_answers=[
                        "Gigabytes (GB)",
                        "Terabytes (TB)",
                        "Petabytes (PB)",
                        "Growing rapidly",
                        "Not sure yet",
                    ],
                    reasoning="Data volume affects storage and processing service selection",
                )
            )

        return questions

    def _generate_technical_questions(
        self, analysis: RequirementsAnalysis
    ) -> list[ClarificationQuestion]:
        """Generate technical clarification questions"""
        questions = []

        # Architecture pattern questions
        if not analysis.identified_patterns and analysis.complexity_level == ComplexityLevel.HIGH:
            questions.append(
                ClarificationQuestion(
                    question="Do you have any preferred architecture patterns or approaches?",
                    category="technical",
                    priority="low",
                    context="High complexity solution without clear architecture pattern",
                    suggested_answers=[
                        "Serverless-first approach",
                        "Traditional managed services",
                        "Microservices architecture",
                        "Monolithic but scalable",
                        "No preference - recommend best approach",
                    ],
                    reasoning="Architecture patterns guide overall solution design",
                )
            )

        # Integration questions
        if "integration" in analysis.constraints or "api_access" in analysis.use_cases:
            questions.append(
                ClarificationQuestion(
                    question="What systems or applications need to integrate with this solution?",
                    category="technical",
                    priority="medium",
                    context="Integration requirements mentioned",
                    suggested_answers=[
                        "Existing databases",
                        "Third-party APIs",
                        "Business applications (CRM, ERP)",
                        "Other AWS services",
                        "On-premises systems",
                    ],
                    reasoning="Integration requirements affect API design and connectivity",
                )
            )

        # Security questions
        if "security" in analysis.constraints or "compliance" in analysis.constraints:
            questions.append(
                ClarificationQuestion(
                    question="What are your specific security and compliance requirements?",
                    category="technical",
                    priority="high",
                    context="Security/compliance mentioned",
                    suggested_answers=[
                        "GDPR compliance required",
                        "HIPAA compliance required",
                        "SOX compliance required",
                        "General data protection",
                        "Industry-specific regulations",
                    ],
                    reasoning="Compliance requirements significantly impact architecture and controls",
                )
            )

        return questions

    def _generate_business_questions(
        self, analysis: RequirementsAnalysis
    ) -> list[ClarificationQuestion]:
        """Generate business context clarification questions"""
        questions = []

        # NOTE: Organization name is NOT asked here - it's only requested during config generation
        # when we're ready to create the actual configuration files

        # Business impact questions
        if not analysis.business_requirements:
            questions.append(
                ClarificationQuestion(
                    question="What business problem are you trying to solve with this data solution?",
                    category="business",
                    priority="medium",
                    context="Limited business context provided",
                    suggested_answers=[
                        "Improve decision making with better analytics",
                        "Reduce manual reporting effort",
                        "Enable self-service analytics",
                        "Support new product features",
                        "Comply with regulatory requirements",
                    ],
                    reasoning="Understanding business goals helps prioritize features and approach",
                )
            )

        # User questions
        if (
            "user_concurrency" not in analysis.constraints
            and "business_intelligence" in analysis.use_cases
        ):
            questions.append(
                ClarificationQuestion(
                    question="How many users will be accessing this system?",
                    category="business",
                    priority="medium",
                    context="Business intelligence use case without user count",
                    suggested_answers=[
                        "1-10 users (small team)",
                        "10-50 users (department)",
                        "50-200 users (company-wide)",
                        "200+ users (enterprise)",
                        "External customers will access",
                    ],
                    reasoning="User count affects performance requirements and access patterns",
                )
            )

        # Growth questions
        if (
            analysis.complexity_level == ComplexityLevel.LOW
            and "scalability" not in analysis.constraints
        ):
            questions.append(
                ClarificationQuestion(
                    question="Do you expect significant growth in data volume or users?",
                    category="business",
                    priority="low",
                    context="Simple solution without scalability considerations",
                    suggested_answers=[
                        "Yes, rapid growth expected",
                        "Moderate growth over time",
                        "Stable requirements",
                        "Not sure yet",
                        "Need to plan for potential growth",
                    ],
                    reasoning="Growth expectations affect initial architecture decisions",
                )
            )

        return questions

    def get_validation_summary(self, analysis: RequirementsAnalysis) -> dict[str, Any]:
        """
        Get a comprehensive validation summary for requirements analysis

        Args:
            analysis: RequirementsAnalysis object

        Returns:
            Dictionary containing validation summary and recommendations
        """
        validation_result = self.validate_requirements(analysis)
        confidence_breakdown = self.get_confidence_breakdown(analysis)
        clarification_questions = self.generate_clarification_questions(analysis)

        return {
            "validation_result": validation_result,
            "confidence_breakdown": confidence_breakdown,
            "clarification_questions": clarification_questions[:5],  # Top 5 questions
            "recommendations": {
                "immediate_actions": self._get_immediate_actions(validation_result),
                "next_steps": self._get_next_steps(analysis, validation_result),
                "risk_mitigation": self._get_risk_mitigation(analysis, validation_result),
            },
            "completeness_score": self._calculate_completeness_score(analysis),
            "readiness_assessment": self._assess_implementation_readiness(
                analysis, validation_result
            ),
        }

    def _get_immediate_actions(self, validation_result: RequirementsValidationResult) -> list[str]:
        """Get immediate actions based on validation results"""
        actions = []

        if validation_result.issues:
            actions.append("Address critical issues before proceeding")

        if len(validation_result.missing_components) > 1:
            actions.append("Gather missing requirement components")

        if validation_result.confidence_level in ["low", "very_low"]:
            actions.append("Clarify ambiguous requirements")

        if not actions:
            actions.append("Requirements are sufficient to proceed with recommendations")

        return actions

    def _get_next_steps(
        self, analysis: RequirementsAnalysis, validation_result: RequirementsValidationResult
    ) -> list[str]:
        """Get recommended next steps"""
        steps = []

        if validation_result.is_valid:
            steps.append("Generate starter kit recommendations")
            steps.append("Create detailed architecture proposal")
        else:
            steps.append("Refine requirements based on validation feedback")
            steps.append("Answer clarification questions")

        if analysis.complexity_level == ComplexityLevel.HIGH:
            steps.append("Consider phased implementation approach")

        return steps

    def _get_risk_mitigation(
        self, analysis: RequirementsAnalysis, validation_result: RequirementsValidationResult
    ) -> list[str]:
        """Get risk mitigation recommendations"""
        risks = []

        if validation_result.confidence_level == "low":
            risks.append(
                "High risk of misaligned solution - invest time in requirement clarification"
            )

        if analysis.complexity_level == ComplexityLevel.HIGH and "timeline" in analysis.constraints:
            risks.append("Complex solution with timeline pressure - consider MVP approach")

        if not analysis.constraints:
            risks.append("Lack of constraints may lead to over-engineering - define boundaries")

        return risks

    def _calculate_completeness_score(self, analysis: RequirementsAnalysis) -> float:
        """Calculate completeness score (0-1)"""
        score = 0.0

        # Component presence (60% of score)
        if analysis.use_cases:
            score += 0.2
        if analysis.aws_services:
            score += 0.15
        if analysis.constraints:
            score += 0.15
        if analysis.business_requirements or analysis.technical_requirements:
            score += 0.1

        # Specificity (40% of score)
        word_count = len(analysis.original_text.split())
        if word_count >= 20:
            score += 0.2
        elif word_count >= 10:
            score += 0.1

        # Specific constraint values
        specific_constraints = sum(
            1 for c in analysis.constraints.values() if isinstance(c, dict) and c.get("value")
        )
        score += min(specific_constraints * 0.05, 0.2)

        return min(score, 1.0)

    def _assess_implementation_readiness(
        self, analysis: RequirementsAnalysis, validation_result: RequirementsValidationResult
    ) -> str:
        """Assess readiness for implementation"""
        if not validation_result.is_valid:
            return "Not Ready - Critical issues need resolution"

        if (
            validation_result.confidence_level == "high"
            and len(validation_result.missing_components) == 0
        ):
            return "Ready - Can proceed with detailed design"

        if (
            validation_result.confidence_level in ["medium", "high"]
            and len(validation_result.missing_components) <= 1
        ):
            return "Mostly Ready - Minor clarifications needed"

        if validation_result.confidence_level == "medium":
            return "Partially Ready - Some clarification needed"

        return "Not Ready - Significant clarification required"
