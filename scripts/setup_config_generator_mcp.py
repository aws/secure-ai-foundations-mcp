#!/usr/bin/env python3
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Setup script for Secure AI Foundations MCP integration.
This script automatically configures the MCP server for Kiro CLI.
"""

import datetime
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


def find_python_executable() -> str:
    """Find the current Python executable path."""
    return sys.executable


def find_server_script() -> str:
    """Find the server script path."""
    script_dir = Path(__file__).parent
    server_script = script_dir / "run_config_generator_server.py"

    if server_script.exists():
        return str(server_script.absolute())
    else:
        raise FileNotFoundError(f"Server script not found at {server_script}")


def get_mcp_config_path() -> Path:
    """Get the MCP configuration file path."""
    kiro_config_path = Path.home() / ".kiro" / "settings" / "mcp.json"
    kiro_config_path.parent.mkdir(parents=True, exist_ok=True)

    return kiro_config_path


def load_existing_config(config_path: Path) -> dict[str, Any]:
    """Load existing MCP configuration if it exists.

    A parse error must not be treated as "no config" — doing so would
    cause the save step below to silently overwrite the file with one holding
    only this server, wiping every other configured MCP server. Refuse and
    stop instead; the user can fix or remove the malformed file and re-run.
    """
    if config_path.exists():
        try:
            with open(config_path) as f:
                return json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            print(f"Error: Could not read existing config at {config_path}: {e}")
            print("Refusing to proceed — fix or remove the malformed file and re-run.")
            sys.exit(1)
    return {}


def save_config(config_path: Path, config: dict[str, Any]) -> None:
    """Save the MCP configuration.

    Back up an existing file before overwriting it, and write through
    a same-directory temp file with an atomic replace so a crash mid-write
    cannot leave a truncated config, preserving the original file's mode.
    """
    import stat
    import tempfile

    if config_path.exists():
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = config_path.with_name(f"{config_path.name}.backup.{timestamp}")
        shutil.copy2(config_path, backup_path)
        print(f"Backed up existing config to: {backup_path}")
        orig_mode = stat.S_IMODE(config_path.stat().st_mode)
    else:
        orig_mode = 0o600

    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{config_path.name}.", suffix=".tmp", dir=str(config_path.parent)
    )
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(config, f, indent=2)
        os.chmod(tmp_name, orig_mode)
        os.replace(tmp_name, config_path)
    except Exception:
        os.unlink(tmp_name)
        raise


def get_user_input(prompt: str, default: str = "") -> str:
    """Get user input with optional default value."""
    if default:
        user_input = input(f"{prompt} [{default}]: ").strip()
        return user_input if user_input else default
    else:
        return input(f"{prompt}: ").strip()


def test_configuration(python_path: str, server_script: str) -> bool:
    """Test the MCP server configuration."""
    print("\nTesting configuration...")

    try:
        # Test that the server script exists and is executable
        script_path = Path(server_script)
        if not script_path.exists():
            print(f"✗ Server script not found: {server_script}")
            return False

        # Test that the repository structure is correct
        repo_root = script_path.parent.parent
        app_dir = repo_root / "app"
        config_server = app_dir / "config_server.py"

        if not app_dir.exists():
            print(f"✗ app directory not found: {app_dir}")
            return False

        if not config_server.exists():
            print(f"✗ config_server.py not found: {config_server}")
            return False

        print("✓ Server script structure validated")

        # Try to import (this will fail if dependencies aren't installed, which is OK)
        env = os.environ.copy()
        env["PYTHONPATH"] = str(repo_root)

        result = subprocess.run(
            [
                python_path,
                "-c",
                "from app.config_server import main; print('✓ Server import successful')",
            ],
            cwd=repo_root,
            capture_output=True,
            text=True,
            env=env,
            timeout=5,
        )

        if result.returncode == 0:
            print("✓ Configuration test passed")
            return True
        elif "ModuleNotFoundError" in result.stderr or "ImportError" in result.stderr:
            print("⚠️  Dependencies not installed yet (this is OK)")
            print("   Run 'uv sync' in the repository to install dependencies")
            return True  # Consider this a pass since structure is correct
        else:
            print(f"✗ Configuration test failed: {result.stderr}")
            return False

    except subprocess.TimeoutExpired:
        print("⚠️  Import test timed out (dependencies may not be installed)")
        return True  # Consider this a pass
    except Exception as e:
        print(f"✗ Configuration test failed: {e}")
        return False


def main():
    """Main setup function."""
    print("Secure AI Foundations MCP Setup")
    print("=" * 60)

    try:
        python_path = find_python_executable()
        print(f"✓ Found Python: {python_path}")

        server_script = find_server_script()
        print(f"✓ Found server script: {server_script}")

        config_path = get_mcp_config_path()
        print(f"✓ MCP config path: {config_path}")

        config = load_existing_config(config_path)
        if "mcpServers" not in config:
            config["mcpServers"] = {}

        print("\nConfiguration Setup")
        print("-" * 30)
        print(
            "The server will automatically fetch the Secure AI Foundations repository from GitHub."
        )
        print("No manual repository setup required!")

        # Default to a per-user log directory rather than the shared,
        # world-creatable system temp directory.
        default_log_dir = os.path.join(str(Path.home()), ".local", "state", "mdaa-mcp", "logs")
        log_dir = get_user_input("Enter log directory (optional)", default_log_dir)

        print("\nAuto-approve tools (read-only, deterministic tools only; Bedrock-calling,")
        print("subprocess-spawning, and upstream-content tools still prompt per call):")
        print("- get_starter_kit_requirements")
        print("- list_modules_tool")
        print("- get_schema_tool")
        print("- recommend_module_tool")
        print("- check_config_completeness_tool")

        auto_approve = (
            get_user_input("Enable auto-approve for safe tools? (y/n)", "y").lower() == "y"
        )

        # Build server configuration (no --repo-location)
        server_config = {
            "command": python_path,
            "args": [server_script],
            "disabled": False,
            "env": {
                "AWS_REGION": "us-east-1",
                "FASTMCP_LOG_LEVEL": "ERROR",
            },
        }

        if log_dir:
            server_config["env"]["MDAA_LOG_DIR"] = log_dir

        if auto_approve:
            # Bedrock-calling (analyze_requirements_tool,
            # get_recommended_starter_kits), subprocess-spawning
            # (validate_config_tool), and verbatim-upstream-content
            # (get_starter_kit_details_tool) tools are deliberately excluded
            # so the client still prompts for per-call confirmation.
            server_config["autoApprove"] = [
                "get_starter_kit_requirements",
                "list_modules_tool",
                "get_schema_tool",
                "recommend_module_tool",
                "check_config_completeness_tool",
            ]

        # Add to configuration
        config["mcpServers"]["secure-ai-foundations-mcp"] = server_config

        # Save configuration
        save_config(config_path, config)
        print(f"\n✓ Configuration saved to: {config_path}")

        # Test configuration
        if test_configuration(python_path, server_script):
            print("\n🎉 Setup completed successfully!")
            print("\nHow it works:")
            print(
                "1. On first startup, the server will fetch the Secure AI Foundations repository from GitHub"
            )
            print("2. The repository will be cached locally for fast subsequent startups")
            print("3. The cache will be automatically updated when new versions are available")
            print("\nNext steps:")
            print("1. Restart Kiro CLI if it's currently running")
            print("2. Run 'kiro-cli mcp list' to verify the server is listed")
            print("3. Start using: 'kiro-cli chat'")
            print("\nExample usage:")
            print('   "I need a data lake for customer analytics with real-time processing"')
            print("\nNote: First startup may take 5-10 seconds to fetch the repository.")
            print("      Subsequent startups will be much faster (~200-300ms).")

        else:
            print("\n⚠️  Setup completed but configuration test failed.")
            print("Please check the configuration manually.")

    except KeyboardInterrupt:
        print("\n\nSetup cancelled by user.")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Setup failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
