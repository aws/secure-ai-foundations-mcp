# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Centralized logging configuration for Secure AI Foundations components.

Implements secure logging:
- Structured JSON format for security-relevant logs (who/what/when/where/outcome)
- Separate security log stream for audit events
- Automated redaction of sensitive data (credentials, PII)
- Log rotation and retention configuration
- No logging of prohibited data (passwords, secrets, keys)

Environment variables:
- MDAA_LOG_DIR: If set, logs go to files in this directory. The directory is created
  0700, log files are 0600, and a directory owned by another user or writable by
  group/other is refused; an unusable value falls back to the per-user
  default (~/.mdaa-mcp/logs), and if that is unusable too startup fails closed.
- MDAA_LOG_LEVEL: Log level (default: INFO)
- MDAA_LOG_FORMAT: "json" for structured output, "text" for human-readable (default: json in production)
- If MDAA_LOG_DIR not set: logs go to stderr (normal behavior)
"""

import gzip
import json
import logging
import os
import re
import shutil
import stat
import sys
from datetime import UTC
from pathlib import Path

from loguru import logger

from app.utils.genai_security import redact_for_logging

STRUCTURED_FORMAT = (
    "{time:YYYY-MM-DDTHH:mm:ss.SSSZ} | {level} | {name}:{function}:{line} | {message}"
)

# Control characters escaped before writing to a pipe-delimited text sink.
# CR/LF get a readable \r/\n form; anything else gets a \xHH escape.
_CONTROL_CHAR_PATTERN = re.compile(r"[\r\n\x00-\x08\x0b\x0c\x0e-\x1f]")
_CONTROL_CHAR_ESCAPES = {"\r": "\\r", "\n": "\\n"}

SECURITY_EVENT_TYPES = {
    "prompt_injection_detected",
    "policy_validation_failed",
    "genai_disabled",
    "genai_enabled",
    "model_switched",
    "input_blocked",
    "auth_failure",
}


class LogDirectoryError(RuntimeError):
    """Raised when no safe log directory can be established (fail closed)."""


def default_log_dir() -> Path:
    """Per-user default log directory (never a shared location like /tmp)."""
    return Path.home() / ".mdaa-mcp" / "logs"


def _check_log_dir(path: Path) -> None:
    """Create ``path`` 0700 if needed and verify it is private to this user.

    Raises LogDirectoryError if the directory is a symlink, owned by another
    uid, or group/world-writable and cannot be tightened to 0700.
    """
    try:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        st = os.lstat(path)
    except OSError as e:
        raise LogDirectoryError(f"Cannot create log directory '{path}': {e.strerror or e}") from e
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        raise LogDirectoryError(f"Log directory '{path}' is not a real directory (symlink?).")
    if hasattr(os, "geteuid") and st.st_uid != os.geteuid():
        raise LogDirectoryError(
            f"Log directory '{path}' is owned by another user (uid {st.st_uid}); refusing to use it."
        )
    if stat.S_IMODE(st.st_mode) & 0o077:
        # We own it; tighten rather than silently log into a readable/writable dir.
        try:
            os.chmod(path, 0o700)
        except OSError as e:
            raise LogDirectoryError(
                f"Log directory '{path}' is accessible by group/other and could not be "
                f"restricted to 0700: {e.strerror or e}"
            ) from e


def resolve_log_dir(requested: str | None) -> Path | None:
    """Return a verified-safe log directory, or None when no file logging is requested.

    A user-set ``MDAA_LOG_DIR`` is validated; if unusable, fall back to the
    per-user default (warning on stderr). If that fails too, raise
    LogDirectoryError.
    """
    if not requested:
        return None
    primary = Path(requested).expanduser()
    try:
        _check_log_dir(primary)
        return primary
    except LogDirectoryError as e:
        fallback = default_log_dir()
        sys.stderr.write(f"WARNING: {e} Falling back to per-user log directory '{fallback}'.\n")
        _check_log_dir(fallback)  # raises LogDirectoryError: fail closed
        return fallback


def _open_private(path, flags: int) -> int:
    return os.open(path, flags, 0o600)


def _private_opener(path, flags):
    """``open`` opener creating log files 0600."""
    fd = os.open(path, flags, 0o600)
    try:
        os.fchmod(fd, 0o600)
    except (AttributeError, OSError):  # pragma: no cover - non-POSIX
        pass
    return fd


def _compress_private(path: str) -> None:
    """Loguru compression callable writing the .gz archive 0600."""
    fd = os.open(path + ".gz", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with (
        open(path, "rb") as f_in,
        os.fdopen(fd, "wb") as raw,
        gzip.GzipFile(fileobj=raw, mode="wb") as f_out,
    ):
        shutil.copyfileobj(f_in, f_out)
    os.remove(path)


def _escape_control_chars(text: str) -> str:
    """Escape CR/LF and other control characters to a visible backslash form.

    The pipe-delimited text sinks (``STRUCTURED_FORMAT`` and the stdlib
    ``server.log`` format) write the message as-is after redaction. Without
    this step, a caller-supplied value containing an embedded ``\\r``/``\\n``
    splits one log call across multiple physical lines, letting it forge what
    looks like a separate, independent log entry (CWE-117). Escaping
    keeps the entry on one physical line while staying human-readable. The
    JSON sinks (``_json_serializer``) do not need this: ``json.dumps`` already
    escapes control characters inside string values.
    """
    return _CONTROL_CHAR_PATTERN.sub(
        lambda m: _CONTROL_CHAR_ESCAPES.get(m.group(0), f"\\x{ord(m.group(0)):02x}"), text
    )


def _redaction_filter(record):
    """Loguru filter that redacts sensitive data and escapes control characters
    (log-injection) from log messages."""
    record["message"] = _escape_control_chars(redact_for_logging(record["message"]))
    return True


class _StdlibRedactionFilter(logging.Filter):
    """Standard-logging filter that redacts sensitive data from every record.

    The stdlib logging path (used by FastMCP and in-repo modules that call
    ``logging.getLogger(__name__)``) writes to ``server.log`` in parallel with the
    loguru sinks. Without this filter that sink would bypass ``redact_for_logging``
    and leak the same classes of sensitive data (ARNs, account ids, access keys,
    credential=value pairs, emails) the loguru sinks strip, defeating the
    secure-logging control for one of the two active sinks.

    The record's fully-rendered message (``record.getMessage()``, which merges any
    %-style ``args``) is redacted and stored back as the record message; ``args``
    is cleared so the handler's formatter does not re-apply the original
    unredacted substitution.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        # Escape control characters too: this sink's format string is
        # also pipe-delimited text, so an embedded CR/LF would forge a fake
        # separate log line just like the loguru file sinks (_redaction_filter).
        record.msg = _escape_control_chars(redact_for_logging(record.getMessage()))
        record.args = None
        return True


def _redact_value(value):
    """Recursively redact sensitive content from an ``extra`` field value.

    ``redact_for_logging`` only operates on strings, so nested dicts/lists
    (e.g. a ``details`` dict merged via ``log_security_event`` or a list of
    service names) must be walked leaf-by-leaf rather than redacted only when
    the top-level value happens to be a string; otherwise a credential nested
    one level deep escapes the control entirely.
    """
    if isinstance(value, str):
        return redact_for_logging(value)
    if isinstance(value, dict):
        return {k: _redact_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_redact_value(v) for v in value]
    return value


def _json_serializer(record):
    """Format log record as structured JSON for security analysis."""
    utc_time = record["time"].astimezone(UTC)
    subset = {
        "timestamp": utc_time.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
        "level": record["level"].name,
        "logger": record["name"],
        "message": redact_for_logging(record["message"]),
        "module": record["module"],
        "function": record["function"],
        "line": record["line"],
    }
    if record.get("extra"):
        safe_extra = {k: _redact_value(v) for k, v in record["extra"].items()}
        if safe_extra:
            subset["extra"] = safe_extra
    return json.dumps(subset, default=str) + "\n"


def _json_sink(message):
    """Loguru sink that outputs structured JSON."""
    record = message.record
    sys.stderr.write(_json_serializer(record))


def configure_mdaa_logging(component_name: str = "mdaa") -> None:
    """Configure logging for Secure AI Foundations components based on environment variables."""
    logger.remove()

    log_dir = os.environ.get("MDAA_LOG_DIR")
    log_level = os.environ.get("MDAA_LOG_LEVEL", "INFO")
    log_format = os.environ.get("MDAA_LOG_FORMAT", "json" if log_dir else "text")

    safe_dir = resolve_log_dir(log_dir)
    if safe_dir is not None:
        log_dir = str(safe_dir)

        # Application log (structured, redacted)
        app_log = os.path.join(log_dir, f"{component_name}.log")
        logger.add(
            app_log,
            level=log_level,
            format=STRUCTURED_FORMAT,
            filter=_redaction_filter,
            rotation="10 MB",
            retention="90 days",
            compression=_compress_private,
            opener=_private_opener,
        )

        # Security event log (separate stream for audit)
        security_log = os.path.join(log_dir, f"{component_name}-security.log")
        logger.add(
            security_log,
            level="WARNING",
            format=STRUCTURED_FORMAT,
            filter=_redaction_filter,
            rotation="10 MB",
            retention="3650 days",
            compression=_compress_private,
            opener=_private_opener,
        )
    else:
        if log_format == "json":
            logger.add(_json_sink, level=log_level, filter=_redaction_filter)
        else:
            logger.add(
                sys.stderr,
                level=log_level,
                format=STRUCTURED_FORMAT,
                filter=_redaction_filter,
            )


def configure_python_logging() -> None:
    """Configure Python logging (for FastMCP) based on environment variables."""
    log_dir = os.environ.get("MDAA_LOG_DIR")
    safe_dir = resolve_log_dir(log_dir)
    if safe_dir is not None:
        log_file = os.path.join(safe_dir, "server.log")
        os.close(_open_private(log_file, os.O_WRONLY | os.O_CREAT | os.O_APPEND))
        os.chmod(log_file, 0o600)
        # Attach the redaction filter to the stdlib file handler so this parallel
        # sink cannot bypass redact_for_logging and leak sensitive data into
        # server.log (the loguru sinks are already filtered via _redaction_filter).
        file_handler = logging.FileHandler(log_file)
        file_handler.addFilter(_StdlibRedactionFilter())
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
            handlers=[
                file_handler,
            ],
            force=True,
        )


def setup_logging(component_name: str = "conversational_server") -> None:
    """Setup logging for the conversational server."""
    configure_mdaa_logging(component_name)
    configure_python_logging()


def log_security_event(event_type: str, details: dict | None = None) -> None:
    """Log a security-relevant event to the security log stream.

    Security events include: authentication decisions, authorization checks,
    configuration changes, prompt injection attempts, policy validation failures.

    Raises:
        ValueError: If event_type is not in SECURITY_EVENT_TYPES.
    """
    if event_type not in SECURITY_EVENT_TYPES:
        raise ValueError(
            f"Unknown security event type: '{event_type}'. "
            f"Valid types: {sorted(SECURITY_EVENT_TYPES)}"
        )
    msg = f"SECURITY_EVENT: {event_type}"
    extra = {"event_type": event_type, "security_event": True}
    if details:
        extra.update(details)
    logger.warning(msg, **extra)
