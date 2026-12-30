# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

import json
import os
import re
from pathlib import Path

from app.utils import utils

# Entries that live inside the starter_kits directory but are not starter kits
# (build/test artifacts). Excluded when enumerating available kits.
_NON_KIT_ENTRIES = {"coverage", "node_modules", "test", "jest.config.js", "package.json"}

# Candidate locations for starter kits, in priority order. The real repo keeps
# maintained kits in the top-level ``starter_kits`` directory; the remaining
# entries are legacy fallbacks kept for back-compat only.
_STARTER_KIT_ROOTS: tuple[tuple[str, ...], ...] = (
    ("starter_kits",),
    ("packages", "starter-kits"),
    ("sample_configs",),
    ("packages", "cli", "sample_configs"),
)

# Explicit aliases mapping a friendly kit name (as advertised in
# app/prompts/mdaa_assistant.md) or a legacy identifier to the actual snake_case
# directory name in the repo's ``starter_kits`` folder. Keys are normalized (see
# ``normalize_kit_name``) so they are space/hyphen/underscore and case
# insensitive. Direct directory-name matches are resolved before this map, so it
# only needs to cover friendly/legacy names that differ from the dir name.
_KIT_NAME_ALIASES = {
    # Data lake
    "basic_data_lake": "basic_datalake",
    "governed_lakehouse": "datazone_governed_lakehouse",
    "governed_datalake": "datazone_governed_lakehouse",
    # Data science & ML
    "basic_data_science_platform": "basic_datascience_platform",
    "datascience_platform": "basic_datascience_platform",
    "data_science_platform": "basic_datascience_platform",
    "sagemaker_unified_studio": "smus_research_environment",
    "smus": "smus_research_environment",
    "mlops": "mlops_platform",
    # GenAI
    "genai_accelerator": "genai_foundation",
    "genai": "genai_foundation",
    "basic_gaia": "genai_gaia_chatbot",
    "gaia": "genai_gaia_chatbot",
    "gaia_chatbot": "genai_gaia_chatbot",
    # Data warehouse / lakehouse
    "lakehouse": "lakehouse_analytics",
}


def normalize_kit_name(name: str) -> str:
    """Normalize a starter-kit identifier for case/separator-insensitive matching.

    Lowercases, collapses runs of spaces/hyphens/underscores to a single
    underscore, and trims leading/trailing underscores. E.g. "Basic Datalake",
    "basic-datalake" and "basic_datalake" all normalize to "basic_datalake".
    """
    normalized = re.sub(r"[\s\-_]+", "_", name.strip().lower())
    return normalized.strip("_")


def get_starter_kits_root(repo_location: str) -> Path | None:
    """Return the directory containing starter kits for the given repo.

    Prefers the real repo layout (``<repo>/starter_kits``) and falls back to
    legacy locations only if it is absent. Returns None if none exist.
    """
    repo_path = Path(repo_location)
    for parts in _STARTER_KIT_ROOTS:
        candidate = repo_path.joinpath(*parts)
        if candidate.is_dir():
            return candidate
    return None


def list_starter_kit_dirs(root: Path) -> list[str]:
    """Return the sorted names of actual starter-kit directories under ``root``.

    Non-kit entries (build/test artifacts) are excluded.
    """
    return sorted(
        item.name for item in root.iterdir() if item.is_dir() and item.name not in _NON_KIT_ENTRIES
    )


def resolve_starter_kit_path(repo_location: str, starter_kit_name: str) -> Path | None:
    """Resolve a starter-kit identifier to its directory in the repo.

    Accepts either a friendly name (e.g. "Basic Datalake") or a snake_case
    directory name (e.g. "basic_datalake"), matched case-insensitively and
    ignoring space/hyphen/underscore differences. Returns None if the starter
    kits root is missing or no kit matches.
    """
    root = get_starter_kits_root(repo_location)
    if root is None:
        return None

    normalized = normalize_kit_name(starter_kit_name)
    available = list_starter_kit_dirs(root)
    available_by_norm = {normalize_kit_name(name): name for name in available}

    # 1. Direct (normalized) directory-name match.
    if normalized in available_by_norm:
        return root / available_by_norm[normalized]

    # 2. Explicit friendly/legacy alias -> directory name.
    alias_target = _KIT_NAME_ALIASES.get(normalized)
    if alias_target and (root / alias_target).is_dir():
        return root / alias_target

    # 3. Fuzzy fallback: all significant words of the identifier appear in a dir.
    key_words = [word for word in normalized.split("_") if len(word) > 3]
    if key_words:
        for norm_dir, actual in available_by_norm.items():
            if all(word in norm_dir for word in key_words):
                return root / actual

    return None


def get_node_package_name(node_project_path: str) -> str:
    """
    Returns the node package name for this node project
    Args:
        node_project_path: location of the cloned repo

    Returns:
        the node package name
    """
    with open(os.path.join(node_project_path, "package.json")) as f:
        package_info = json.load(f)
        return package_info.get("name")


def list_cdk_application_paths(repo_location: str):
    """
    Returns a list of all cdk applications in the repository.
    Args:
        repo_location: location of the cloned repo

    Returns:
        a list of all Node applications in the repository
    """
    root_folder = os.path.join(repo_location, "packages", "apps")
    node_apps = []
    for dirpath, dirnames, filenames in os.walk(root_folder):
        if "package.json" in filenames:
            node_apps.append(dirpath)
            # Prevent descending into subdirectories of this Node app
            dirnames.clear()
    return node_apps


def find_node_application(top_folder_path: str, node_path: str) -> str | None:
    for root, dirs, files in os.walk(top_folder_path):
        if "node_modules" in dirs:
            # noinspection PyUnresolvedReferences
            dirs.remove("node_modules")
        # Check for package.json
        if "package.json" in files:
            try:
                if get_node_package_name(root) == node_path:
                    return root
            except (json.JSONDecodeError, KeyError):
                continue
    return None


def find_ancestor_folder(start_path: str, target_folder_name: str):
    """
    Searches up to 5 levels above the given start_path for a folder named 'constructs'.
    Returns the path to the 'constructs' folder if found, otherwise returns None.
    """
    if not target_folder_name:
        raise ValueError("Target folder name cannot be empty")
    current_path = os.path.abspath(start_path)
    for _ in range(5):
        constructs_path = os.path.join(current_path, target_folder_name)
        if os.path.isdir(constructs_path):
            return constructs_path
        # Move up one directory level
        parent_path = os.path.dirname(current_path)
        if parent_path == current_path:  # Reached the root directory
            break
        current_path = parent_path
    return None


def retrieve_l3construct_file_path(start_path: str, l3_construct_node_path: str) -> str | None:
    """
    Given a starting folder and an l3 construct node path, find the file path of this L3 construct
    """
    return (
        None
        if (constructs_path := find_ancestor_folder(start_path, "constructs")) is None
        else find_node_application(constructs_path, l3_construct_node_path)
    )


def read_architecture_diagram(node_project_folder: str) -> str | None:
    drawio_files = utils.find_files_by_extensions(Path(node_project_folder) / "docs", ".drawio")
    return utils.safe_read_text(drawio_files[0]) if drawio_files else None
