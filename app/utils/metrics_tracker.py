# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Metrics Tracker for Secure AI Foundations MCP

This module tracks key metrics for monitoring system performance and success rates:
- Conversation success rate
- Configuration generation success rate
- System response times
- Error rates by category

Metrics are logged and can be exported for monitoring dashboards.
"""

import time
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

from loguru import logger


class MetricCategory(Enum):
    """Categories of metrics tracked"""

    CONVERSATION = "conversation"
    CONFIG_GENERATION = "config_generation"
    VALIDATION = "validation"
    DEPENDENCY_RESOLUTION = "dependency_resolution"
    MODULE_RESOLUTION = "module_resolution"
    STARTER_KIT_MATCHING = "starter_kit_matching"
    PLACEHOLDER_RESOLUTION = "placeholder_resolution"


class ErrorCategory(Enum):
    """Categories of errors tracked"""

    VALIDATION_ERROR = "validation_error"
    DEPENDENCY_ERROR = "dependency_error"
    MODULE_NOT_FOUND = "module_not_found"
    SCHEMA_ERROR = "schema_error"
    PLACEHOLDER_ERROR = "placeholder_error"
    CDK_SYNTH_ERROR = "cdk_synth_error"
    FILE_IO_ERROR = "file_io_error"
    CONFIGURATION_ERROR = "configuration_error"
    UNKNOWN_ERROR = "unknown_error"


@dataclass
class MetricEvent:
    """Represents a single metric event"""

    category: MetricCategory
    timestamp: datetime
    duration_ms: float | None = None
    success: bool = True
    error_category: ErrorCategory | None = None
    error_message: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class MetricsSummary:
    """Summary of metrics for a category"""

    category: MetricCategory
    total_events: int
    successful_events: int
    failed_events: int
    success_rate: float
    avg_duration_ms: float | None = None
    error_breakdown: dict[str, int] = field(default_factory=dict)


class MetricsTracker:
    """
    Tracks and aggregates metrics for the Secure AI Foundations MCP

    This class provides methods to record events and calculate success rates,
    response times, and error rates.
    """

    def __init__(self):
        """Initialize the metrics tracker"""
        self.events: list[MetricEvent] = []
        self._active_timers: dict[str, float] = {}

    def start_timer(self, timer_id: str) -> None:
        """
        Start a timer for measuring duration

        Args:
            timer_id: Unique identifier for the timer
        """
        self._active_timers[timer_id] = time.time()
        logger.debug(f"Started timer: {timer_id}")

    def stop_timer(self, timer_id: str) -> float:
        """
        Stop a timer and return elapsed time in milliseconds

        Args:
            timer_id: Unique identifier for the timer

        Returns:
            Elapsed time in milliseconds
        """
        if timer_id not in self._active_timers:
            logger.warning(f"Timer not found: {timer_id}")
            return 0.0

        start_time = self._active_timers.pop(timer_id)
        duration_ms = (time.time() - start_time) * 1000
        logger.debug(f"Stopped timer: {timer_id} - duration: {duration_ms:.2f}ms")
        return duration_ms

    def record_event(
        self,
        category: MetricCategory,
        success: bool = True,
        duration_ms: float | None = None,
        error_category: ErrorCategory | None = None,
        error_message: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """
        Record a metric event

        Args:
            category: Category of the metric
            success: Whether the operation was successful
            duration_ms: Duration in milliseconds (optional)
            error_category: Category of error if failed (optional)
            error_message: Error message if failed (optional)
            metadata: Additional metadata (optional)
        """
        event = MetricEvent(
            category=category,
            timestamp=datetime.now(),
            duration_ms=duration_ms,
            success=success,
            error_category=error_category,
            error_message=error_message,
            metadata=metadata or {},
        )

        self.events.append(event)

        # Log the event
        status = "SUCCESS" if success else "FAILURE"
        duration_str = f", duration: {duration_ms:.2f}ms" if duration_ms else ""
        error_str = (
            f", error: {error_category.value if error_category else 'unknown'}"
            if not success
            else ""
        )

        logger.info(f"Metric recorded: {category.value} - {status}{duration_str}{error_str}")

    def record_conversation(
        self,
        success: bool,
        duration_ms: float | None = None,
        error_category: ErrorCategory | None = None,
        error_message: str | None = None,
    ) -> None:
        """
        Record a conversation metric

        Args:
            success: Whether the conversation was successful
            duration_ms: Duration in milliseconds (optional)
            error_category: Category of error if failed (optional)
            error_message: Error message if failed (optional)
        """
        self.record_event(
            category=MetricCategory.CONVERSATION,
            success=success,
            duration_ms=duration_ms,
            error_category=error_category,
            error_message=error_message,
        )

    def record_config_generation(
        self,
        success: bool,
        duration_ms: float | None = None,
        modules_count: int | None = None,
        error_category: ErrorCategory | None = None,
        error_message: str | None = None,
    ) -> None:
        """
        Record a configuration generation metric

        Args:
            success: Whether the generation was successful
            duration_ms: Duration in milliseconds (optional)
            modules_count: Number of modules in configuration (optional)
            error_category: Category of error if failed (optional)
            error_message: Error message if failed (optional)
        """
        metadata = {}
        if modules_count is not None:
            metadata["modules_count"] = modules_count

        self.record_event(
            category=MetricCategory.CONFIG_GENERATION,
            success=success,
            duration_ms=duration_ms,
            error_category=error_category,
            error_message=error_message,
            metadata=metadata,
        )

    def record_validation(
        self,
        success: bool,
        duration_ms: float | None = None,
        error_category: ErrorCategory | None = None,
        error_message: str | None = None,
    ) -> None:
        """
        Record a validation metric

        Args:
            success: Whether the validation was successful
            duration_ms: Duration in milliseconds (optional)
            error_category: Category of error if failed (optional)
            error_message: Error message if failed (optional)
        """
        self.record_event(
            category=MetricCategory.VALIDATION,
            success=success,
            duration_ms=duration_ms,
            error_category=error_category,
            error_message=error_message,
        )

    def get_summary(self, category: MetricCategory | None = None) -> list[MetricsSummary]:
        """
        Get summary of metrics

        Args:
            category: Optional category to filter by

        Returns:
            List of MetricsSummary objects
        """
        # Filter events by category if specified
        events = self.events
        if category:
            events = [e for e in events if e.category == category]

        # Group events by category
        category_events: dict[MetricCategory, list[MetricEvent]] = {}
        for event in events:
            if event.category not in category_events:
                category_events[event.category] = []
            category_events[event.category].append(event)

        # Calculate summaries
        summaries = []
        for cat, cat_events in category_events.items():
            total = len(cat_events)
            successful = sum(1 for e in cat_events if e.success)
            failed = total - successful
            success_rate = (successful / total * 100) if total > 0 else 0.0

            # Calculate average duration
            durations = [e.duration_ms for e in cat_events if e.duration_ms is not None]
            avg_duration = sum(durations) / len(durations) if durations else None

            # Error breakdown
            error_breakdown = {}
            for event in cat_events:
                if not event.success and event.error_category:
                    error_cat = event.error_category.value
                    error_breakdown[error_cat] = error_breakdown.get(error_cat, 0) + 1

            summaries.append(
                MetricsSummary(
                    category=cat,
                    total_events=total,
                    successful_events=successful,
                    failed_events=failed,
                    success_rate=success_rate,
                    avg_duration_ms=avg_duration,
                    error_breakdown=error_breakdown,
                )
            )

        return summaries

    def log_summary(self, category: MetricCategory | None = None) -> None:
        """
        Log metrics summary

        Args:
            category: Optional category to filter by
        """
        summaries = self.get_summary(category)

        logger.info("=" * 70)
        logger.info("METRICS SUMMARY")
        logger.info("=" * 70)

        for summary in summaries:
            logger.info(f"\n{summary.category.value.upper()}:")
            logger.info(f"  Total events: {summary.total_events}")
            logger.info(f"  Successful: {summary.successful_events}")
            logger.info(f"  Failed: {summary.failed_events}")
            logger.info(f"  Success rate: {summary.success_rate:.2f}%")

            if summary.avg_duration_ms is not None:
                logger.info(f"  Avg duration: {summary.avg_duration_ms:.2f}ms")

            if summary.error_breakdown:
                logger.info("  Error breakdown:")
                for error_cat, count in summary.error_breakdown.items():
                    logger.info(f"    {error_cat}: {count}")

        logger.info("=" * 70)

    def get_conversation_success_rate(self) -> float:
        """
        Get conversation success rate

        Returns:
            Success rate as percentage (0-100)
        """
        summaries = self.get_summary(MetricCategory.CONVERSATION)
        if summaries:
            return summaries[0].success_rate
        return 0.0

    def get_config_generation_success_rate(self) -> float:
        """
        Get configuration generation success rate

        Returns:
            Success rate as percentage (0-100)
        """
        summaries = self.get_summary(MetricCategory.CONFIG_GENERATION)
        if summaries:
            return summaries[0].success_rate
        return 0.0

    def get_avg_response_time(self, category: MetricCategory) -> float | None:
        """
        Get average response time for a category

        Args:
            category: Category to get response time for

        Returns:
            Average response time in milliseconds, or None if no data
        """
        summaries = self.get_summary(category)
        if summaries:
            return summaries[0].avg_duration_ms
        return None

    def get_error_rate_by_category(self) -> dict[str, int]:
        """
        Get error counts by category across all metrics

        Returns:
            Dictionary mapping error categories to counts
        """
        error_counts: dict[str, int] = {}

        for event in self.events:
            if not event.success and event.error_category:
                error_cat = event.error_category.value
                error_counts[error_cat] = error_counts.get(error_cat, 0) + 1

        return error_counts

    def reset(self) -> None:
        """Reset all metrics"""
        self.events.clear()
        self._active_timers.clear()
        logger.info("Metrics tracker reset")


# Global metrics tracker instance
_global_tracker: MetricsTracker | None = None


def get_metrics_tracker() -> MetricsTracker:
    """
    Get the global metrics tracker instance

    Returns:
        Global MetricsTracker instance
    """
    global _global_tracker
    if _global_tracker is None:
        _global_tracker = MetricsTracker()
    return _global_tracker


def reset_metrics() -> None:
    """Reset the global metrics tracker"""
    global _global_tracker
    if _global_tracker is not None:
        _global_tracker.reset()
