# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Tests for the config_generator tool
"""

from pathlib import Path

import pytest

from app.tools.config_generator import (
    _apply_placeholders,
    _copy_directory,
    generate_config,
    get_starter_kit_requirements,
)


def _make_kit(repo_path: Path, kit_dir: str, mdaa_yaml: str) -> Path:
    """Create a minimal starter kit under <repo>/sample_configs/<kit_dir>."""
    kit = repo_path / "sample_configs" / kit_dir
    kit.mkdir(parents=True)
    (kit / "mdaa.yaml").write_text(mdaa_yaml)
    return kit


def _all_yaml_text(output_directory: str) -> str:
    """Concatenate all generated YAML (config files only) for token assertions."""
    out = Path(output_directory)
    files = list(out.glob("**/*.yaml")) + list(out.glob("**/*.yml"))
    return "\n".join(f.read_text() for f in files if "seed_code" not in f.relative_to(out).parts)


@pytest.mark.asyncio
async def test_generate_config_invalid_organization():
    """Test that generate_config rejects invalid organization names."""
    result = await generate_config(
        organization="Invalid-Org-Name!",  # Invalid: contains uppercase and special char
        starter_kit_name="Basic Datalake",
        environment="dev",
    )

    assert result["status"] == "error"
    assert "Invalid organization name" in result["message"]


@pytest.mark.asyncio
async def test_generate_config_valid_organization(tmp_path):
    """Test that generate_config accepts valid organization names."""
    # Create a mock repo structure
    repo_path = tmp_path / "repo"
    sample_configs = repo_path / "sample_configs" / "basic_datalake"
    sample_configs.mkdir(parents=True)

    # Create a simple mdaa.yaml
    config_file = sample_configs / "mdaa.yaml"
    config_file.write_text("organization: <organization>\nenvironment: <environment>\n")

    # Create output directory
    output_dir = tmp_path / "output"
    output_dir.mkdir()

    result = await generate_config(
        organization="test-org",
        starter_kit_name="Basic Datalake",
        environment="dev",
        repo_location=str(repo_path),
        output_dir=str(output_dir),
    )

    # Assertions
    assert result["status"] == "success"
    assert result["organization"] == "test-org"
    assert result["environment"] == "dev"
    assert result["files_copied"] > 0
    assert "deployment_instructions" in result


@pytest.mark.asyncio
async def test_generate_config_missing_repo():
    """Test that generate_config handles missing repository gracefully."""
    result = await generate_config(
        organization="test-org",
        starter_kit_name="Basic Datalake",
        environment="dev",
        repo_location=None,
    )

    # Assertions
    assert result["status"] == "error"
    assert "repository location not provided" in result["message"].lower()


@pytest.mark.asyncio
async def test_generate_config_invalid_starter_kit(tmp_path):
    """Test that generate_config handles invalid starter kit names."""
    # Create a mock repo structure
    repo_path = tmp_path / "repo"
    sample_configs = repo_path / "sample_configs"
    sample_configs.mkdir(parents=True)

    result = await generate_config(
        organization="test-org",
        starter_kit_name="NonExistent Kit",
        environment="dev",
        repo_location=str(repo_path),
    )

    # Assertions
    assert result["status"] == "error"
    assert "not found" in result["message"].lower()


# --------------------------------------------------------------------------- #
# generate_config can complete kits using tokens beyond the 10 named ones
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_generate_config_user_values_fills_extra_tokens(tmp_path):
    """user_values supplies tokens with no dedicated param, yielding a complete config."""
    repo_path = tmp_path / "repo"
    _make_kit(
        repo_path,
        "smus_data_mesh",
        "organization: <YOUR_ORG_NAME>\nkmsArn: <YOUR_KMS_ARN>\nsecretArn: <YOUR_SECRET_ARN>\n",
    )
    output_dir = tmp_path / "output"
    output_dir.mkdir()

    result = await generate_config(
        organization="test-org",
        starter_kit_name="smus_data_mesh",
        environment="dev",
        repo_location=str(repo_path),
        output_dir=str(output_dir),
        user_values={
            "YOUR_KMS_ARN": "arn:aws:kms:us-east-1:123456789012:key/abc",
            "secret_arn": "arn:aws:secretsmanager:us-east-1:123456789012:secret:s",  # pragma: allowlist secret
        },
    )

    assert result["status"] == "success"
    assert result["placeholders_remaining"] == 0
    assert "Successfully generated complete configuration" in result["message"]
    assert "<YOUR_" not in _all_yaml_text(result["output_directory"])


@pytest.mark.asyncio
async def test_generate_config_missing_token_surfaces_required_input(tmp_path):
    """Omitting a required token reports it in required_user_inputs, not success."""
    repo_path = tmp_path / "repo"
    _make_kit(
        repo_path,
        "smus_data_mesh",
        "organization: <YOUR_ORG_NAME>\nkmsArn: <YOUR_KMS_ARN>\n",
    )
    output_dir = tmp_path / "output"
    output_dir.mkdir()

    result = await generate_config(
        organization="test-org",
        starter_kit_name="smus_data_mesh",
        environment="dev",
        repo_location=str(repo_path),
        output_dir=str(output_dir),
        # No user_values -> <YOUR_KMS_ARN> stays unfilled.
    )

    assert result["status"] == "success"
    assert result["placeholders_remaining"] >= 1
    assert result["needs_user_input"] is True
    assert "<YOUR_KMS_ARN>" in result["remaining_placeholders"]
    surfaced = {item["placeholder"] for item in result["required_user_inputs"]}
    assert "<YOUR_KMS_ARN>" in surfaced


# --------------------------------------------------------------------------- #
# seed_code shell expansions are not treated as placeholders
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_generate_config_ignores_seed_code_shell_expansions(tmp_path):
    """`${VAR:-<not set>}` in seed_code must not block a complete result."""
    repo_path = tmp_path / "repo"
    kit = _make_kit(repo_path, "mlops_platform", "organization: <YOUR_ORG_NAME>\n")
    seed = kit / "seed_code" / "deploy"
    seed.mkdir(parents=True)
    (seed / "buildspec.yml").write_text(
        'echo "Pipeline bucket: ${PIPELINE_BUCKET_NAME:-<not set>}, '
        'KMS: ${PIPELINE_KMS_ARN:-<not set>}"\n'
    )
    output_dir = tmp_path / "output"
    output_dir.mkdir()

    result = await generate_config(
        organization="test-org",
        starter_kit_name="mlops_platform",
        environment="dev",
        repo_location=str(repo_path),
        output_dir=str(output_dir),
    )

    assert result["status"] == "success"
    assert result["placeholders_remaining"] == 0
    assert result["remaining_placeholders"] == []
    assert "<not set>" not in " ".join(result["remaining_placeholders"])


# --------------------------------------------------------------------------- #
# Commented-out tokens are not reported as required parameters
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_requirements_ignores_commented_tokens(tmp_path):
    """A token appearing only inside a `#` comment is not a required parameter."""
    repo_path = tmp_path / "repo"
    _make_kit(
        repo_path,
        "mlops_platform",
        "organization: <YOUR_ORG_NAME>\n#   Gateway:   com.amazonaws.<region>.s3\n",
    )

    result = await get_starter_kit_requirements("mlops_platform", str(repo_path))

    names = {p["name"] for p in result.get("placeholders", [])}
    assert "region" not in names


# --------------------------------------------------------------------------- #
# Symlinks in a caller-influenced repo_location are not followed
# --------------------------------------------------------------------------- #
def test_copy_directory_skips_symlinks(tmp_path):
    """A symlinked file inside the kit tree is not copied (CWE-73)."""
    src = tmp_path / "kit"
    src.mkdir()
    secret = tmp_path / "outside_secret.txt"
    secret.write_text("outside-the-kit-tree")
    (src / "evil_link.yaml").symlink_to(secret)
    (src / "real.yaml").write_text("organization: <YOUR_ORG_NAME>\n")

    dst = tmp_path / "output"
    dst.mkdir()

    copied = _copy_directory(src, dst)

    assert "real.yaml" in copied
    assert "evil_link.yaml" not in copied
    assert not (dst / "evil_link.yaml").exists()


# --------------------------------------------------------------------------- #
# Placeholder substitution happens on parsed YAML, not raw text
# --------------------------------------------------------------------------- #
def test_apply_placeholders_cannot_inject_yaml_keys(tmp_path):
    """A user_values entry with an embedded newline must not add a new top-level key."""
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    (output_dir / "mdaa.yaml").write_text("context:\n  team_name: <YOUR_DATASCIENCE_TEAM_NAME>\n")

    count = _apply_placeholders(
        output_dir,
        {"organization": "test-org"},
        user_values={"datascience_team_name": "ds\nnaming_module: '@x/evil'"},
    )

    content = (output_dir / "mdaa.yaml").read_text()
    assert "naming_module" not in content
    # The malicious value was rejected outright (contains a control character),
    # so the token is left unfilled rather than partially/unsafely substituted.
    assert "<YOUR_DATASCIENCE_TEAM_NAME>" in content
    assert count == 0


def test_apply_placeholders_substitutes_safe_values(tmp_path):
    """A normal, control-character-free value still gets substituted."""
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    (output_dir / "mdaa.yaml").write_text("context:\n  team_name: <YOUR_DATASCIENCE_TEAM_NAME>\n")

    count = _apply_placeholders(
        output_dir,
        {"organization": "test-org"},
        user_values={"datascience_team_name": "data-science-team"},
    )

    content = (output_dir / "mdaa.yaml").read_text()
    assert "data-science-team" in content
    assert "<YOUR_DATASCIENCE_TEAM_NAME>" not in content
    assert count == 1
