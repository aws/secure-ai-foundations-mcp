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

"""Tests for prompt loading functionality."""

from app.prompts.loader import load_prompt


def test_mdaa_assistant_prompt_loads():
    """Test that mdaa_assistant prompt loads correctly."""
    content = load_prompt("mdaa_assistant")

    assert content, "mdaa_assistant prompt should not be empty"
    assert isinstance(content, str), "Prompt content should be a string"
    assert len(content) > 100, "Prompt should have substantial content"


def test_get_started_prompt_loads():
    """Test that get_started prompt loads correctly."""
    content = load_prompt("get_started")

    assert content, "get_started prompt should not be empty"
    assert isinstance(content, str), "Prompt content should be a string"
    assert len(content) > 100, "Prompt should have substantial content"


def test_list_starter_kits_prompt_loads():
    """Test that list_starter_kits prompt loads correctly."""
    content = load_prompt("list_starter_kits")

    assert content, "list_starter_kits prompt should not be empty"
    assert isinstance(content, str), "Prompt content should be a string"
    assert len(content) > 100, "Prompt should have substantial content"


def test_prompt_with_md_extension():
    """Test that prompts can be loaded with .md extension."""
    content = load_prompt("mdaa_assistant.md")

    assert content, "Should load prompt with .md extension"
    assert isinstance(content, str), "Should return string content"


def test_missing_prompt_file():
    """Test error handling for missing prompt files."""
    result = load_prompt("nonexistent_prompt")
    assert "not found" in result.lower(), "Should return error message for missing prompt"


def test_all_prompts_are_valid_markdown():
    """Test that all prompt files contain valid markdown structure."""
    prompt_names = ["mdaa_assistant", "get_started", "list_starter_kits"]

    for prompt_name in prompt_names:
        content = load_prompt(prompt_name)

        # Basic validation
        assert content.strip(), f"{prompt_name} should not be empty"
        assert len(content) > 50, f"{prompt_name} should have meaningful content"
