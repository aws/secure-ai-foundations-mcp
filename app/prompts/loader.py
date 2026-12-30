# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Prompt loader for Secure AI Foundations MCP
"""

import re
from pathlib import Path

PROMPTS_DIR = Path(__file__).parent.resolve()

# Prompt names are simple filesystem-safe identifiers, never a path. Reject
# anything containing '/', '..', or other path-significant characters before
# it is ever concatenated into a filename, so a caller cannot traverse out of
# PROMPTS_DIR (CWE-22) regardless of where prompt_name ultimately comes from.
_VALID_PROMPT_NAME = re.compile(r"^[a-zA-Z0-9_-]+$")


def load_prompt(prompt_name: str) -> str:
    """
    Load a prompt template by name.

    Args:
        prompt_name: Name of the prompt file (without .md extension)

    Returns:
        The prompt content as a string
    """
    if not _VALID_PROMPT_NAME.match(prompt_name):
        return f"Prompt '{prompt_name}' not found."

    prompt_file = (PROMPTS_DIR / f"{prompt_name}.md").resolve()

    # Defense in depth: confirm the resolved path still lives directly inside
    # PROMPTS_DIR even if the name check above were ever loosened.
    if prompt_file.parent != PROMPTS_DIR or not prompt_file.exists():
        return f"Prompt '{prompt_name}' not found."

    with open(prompt_file) as f:
        return f.read()
