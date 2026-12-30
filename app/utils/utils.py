# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

import os
import shutil
from pathlib import Path
from typing import get_args

from fastmcp.server.server import Transport
from loguru import logger

from app.utils.logging_config import configure_mdaa_logging

configure_mdaa_logging("utils")

DEFAULT_MODE: Transport = "stdio"

SUPPORTED_MODES: tuple[str, ...] = ("stdio", "http", "streamable-http")

# Default interface for http/streamable-http transports. Loopback only: this
# server performs no application-layer authentication, so it must not expose a
# network listener by default. Binding to a routable interface (e.g. 0.0.0.0)
# requires an explicit --allow-non-local-http opt-in and is intended only for
# isolated, platform-authenticated runtimes such as AWS AgentCore.
DEFAULT_HTTP_HOST: str = "127.0.0.1"

# Hosts considered loopback (safe to bind without an explicit opt-in).
LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "::1", "localhost"})

# Connection-layer DoS bounds for the uvicorn server underlying the
# http/streamable-http transports. Uvicorn has no request-read timeout by
# default, so without these a slow-body/slowloris client can hold worker
# capacity indefinitely and there is no cap on concurrent connections.
HTTP_TIMEOUT_KEEP_ALIVE: int = 5
HTTP_LIMIT_CONCURRENCY: int = 100
HTTP_LIMIT_MAX_REQUESTS: int = 10_000
HTTP_H11_MAX_INCOMPLETE_EVENT_SIZE: int = 64 * 1024

# Server-enforced upper bound on the client-tunable Secure AI Foundations CLI synth timeout
# (diagnose_config_tool). The subprocess timeout defense is useless if its
# bound is attacker-controlled: a caller could otherwise pass an arbitrarily
# large value to effectively disable the timeout and hold a synth process
# (and its worker/process resources) open indefinitely.
MAX_SYNTH_TIMEOUT_SECONDS: int = 300

# Fallback base directory for generated configurations when MDAA_OUTPUT_DIR is
# unset. A cwd-relative default means any directory the server happens
# to be launched from can plant a lookalike ``generated_config/<x>/mdaa.yaml``
# that the auto-detect/containment logic then treats as the server's own
# output. Default to an absolute, per-user directory the server owns instead,
# so a client/MCP host's chosen working directory cannot shadow it.
DEFAULT_OUTPUT_DIR: str = str(Path.home() / ".secure-ai-foundations-mcp" / "generated_config")


def get_output_base_dir() -> str:
    """Resolve the base directory for generated configurations.

    Honors the ``MDAA_OUTPUT_DIR`` environment variable so deployments can point
    generation at a writable location. Containerized runtimes (e.g. AgentCore)
    run as a non-root user with a read-only working directory, where a
    cwd-relative path is not creatable; those deployments set
    ``MDAA_OUTPUT_DIR`` to a writable path such as ``/app/.cache/generated_config``.
    Local/stdio use defaults to a per-user, absolute directory (``DEFAULT_OUTPUT_DIR``)
    rather than a cwd-relative path, so the server's output base cannot be
    shadowed by files planted in whatever directory an MCP client happens to
    launch it from.

    All producers (generation) and consumers (validation, diagnosis,
    auto-detect) must resolve the base through this function so they agree.
    """
    return os.environ.get("MDAA_OUTPUT_DIR", DEFAULT_OUTPUT_DIR)


def resolve_within_base(user_path: str | Path, allowed_bases: list[str | Path]) -> Path:
    """Resolve ``user_path`` and confirm it stays inside one of ``allowed_bases``.

    Untrusted tool arguments (the model/client can choose any string) are the
    primary trust boundary for this server. This helper canonicalizes the path
    (expanding ``~`` and resolving symlinks / ``..`` segments) and requires the
    result to live under at least one allowed base directory, defeating path
    traversal and symlink escapes.

    Args:
        user_path: The caller-supplied path (may be relative, absolute, contain
            ``..`` or ``~``, or be a symlink).
        allowed_bases: Directories the path is permitted to resolve within.

    Returns:
        The canonicalized :class:`Path`.

    Raises:
        ValueError: If the resolved path is outside every allowed base.
    """
    resolved = Path(user_path).expanduser().resolve()
    for base in allowed_bases:
        base_resolved = Path(base).expanduser().resolve()
        if resolved == base_resolved or base_resolved in resolved.parents:
            return resolved
    # Deliberately generic: the resolved absolute path and the
    # allowed-directories list are server-side filesystem layout details that
    # must not be echoed back to a caller via a ToolError.
    raise ValueError("Path is outside the allowed directories.")


def get_allowed_config_dirs() -> list[str]:
    """Directories from which config-path tools may read/write mdaa.yaml files.

    Untrusted tool arguments (``config_path``) reach the filesystem in the
    validation, diagnosis, error-assist, and editing tools. Containing them to
    the generated-config output base prevents a model/client from pointing the
    tools at arbitrary files (e.g. ``/etc/passwd``, ``~/.aws/credentials``) to
    read their contents or feed them into the Secure AI Foundations CLI. Additional directories
    can be allowlisted via ``MDAA_ALLOWED_CONFIG_DIRS`` (os.pathsep-separated)
    for users who keep configs outside the default output base.
    """
    dirs = [get_output_base_dir()]
    extra = os.environ.get("MDAA_ALLOWED_CONFIG_DIRS", "")
    dirs.extend(p for p in extra.split(os.pathsep) if p.strip())
    return dirs


def get_allowed_image_dirs() -> list[str]:
    """Directories from which ``analyze_architecture_diagram_tool`` may read images.

    Defaults to the current working directory and the generated-config output
    base. Additional directories can be allowlisted via the
    ``MDAA_ALLOWED_IMAGE_DIRS`` env var (os.pathsep-separated), so users can point
    at a diagrams folder without the model being able to read arbitrary files
    (e.g. ``~/.aws/credentials``) and exfiltrate them to Bedrock.
    """
    dirs = [os.getcwd(), get_output_base_dir()]
    extra = os.environ.get("MDAA_ALLOWED_IMAGE_DIRS", "")
    dirs.extend(p for p in extra.split(os.pathsep) if p.strip())
    return dirs


def safe_read_text(text_file_path: Path, backup: str = None) -> str | None:
    try:
        return text_file_path.read_text() if text_file_path.exists() else backup
    except Exception as ex:
        logger.warning(f"Error reading text file {text_file_path}: {ex}")
        return backup


def find_files_by_extensions(path: Path, extension: str):
    """
    retrieves files with the given extension in the path
    """
    return [file for file in path.iterdir() if file.suffix == extension]


def ensure_new_folder(folder_path: Path) -> Path:
    # Delete target folder if it exists to start clean
    if folder_path.exists():
        shutil.rmtree(folder_path)

    # Create target folder
    folder_path.mkdir(exist_ok=True)
    return folder_path


def find_first_folder(folder_path: Path) -> Path:
    extracted_folders = [f for f in folder_path.iterdir() if f.is_dir()]
    return extracted_folders[0]


def is_valid_transport_mode(value: str) -> bool:
    return value in get_args(Transport)


def get_valid_transport_modes() -> tuple[str, ...]:
    return get_args(Transport)
