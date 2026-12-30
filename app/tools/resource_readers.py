# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

import os
import time
from pathlib import Path

from app.utils import repo_utils

# Configure logging
from app.utils.logging_config import configure_mdaa_logging
from app.utils.utils import get_allowed_config_dirs, resolve_within_base

configure_mdaa_logging("resource-readers")


def find_cdk_application_path(repo_location: str, module_path: str) -> str | None:
    # Containment (CWE-22): reject an absolute or traversal ``module_path`` so the
    # join below cannot escape ``repo_location``'s packages/apps tree.
    if os.path.isabs(module_path) or ".." in Path(module_path).parts:
        raise ValueError(f"Invalid module_path (absolute or contains '..'): {module_path!r}")
    return repo_utils.find_node_application(
        os.path.join(repo_location, "packages", "apps"), module_path
    )


def create_subfolder_safe(parent_folder: str) -> str:
    """
    Creates a new subfolder in parent_folder named with a timestamp (YYYYMMDD-HHMM).
    If that name already exists, appends a counter (_1, _2, ...).
    Returns the full path to the created subfolder.
    """
    # Containment (CWE-22): ``parent_folder`` may originate from untrusted input, so
    # confine directory creation to the allowed config/output directories. Mirrors
    # the resolve_within_base pattern used by the config tools. The folder is then
    # created under the RESOLVED path (not the raw parent_folder) so the directory
    # actually created is the exact path that was authorized — otherwise a symlink
    # or '..' component could make the authorization decision and the actual
    # mkdir target diverge (CWE-367/CWE-706/CWE-22).
    safe_parent = resolve_within_base(parent_folder, get_allowed_config_dirs())

    # Generate initial timestamp-based folder name
    timestamp = time.strftime("%Y%m%d-%H%M")
    subfolder_name = timestamp
    subfolder_path = safe_parent / subfolder_name
    counter = 1

    # If exists, append a counter suffix
    while subfolder_path.exists():
        subfolder_name = f"{timestamp}_{counter}"
        subfolder_path = safe_parent / subfolder_name
        counter += 1

    # Create the folder
    os.makedirs(subfolder_path)
    return str(subfolder_path)
