#!/usr/bin/env python3
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Simple test script to verify HTTP mode functionality.

This script starts the server in HTTP mode and performs basic health checks.
"""

import json
import subprocess
import sys
import time
from pathlib import Path

import requests

# Add repository root to Python path
repo_root = Path(__file__).parent.parent
sys.path.insert(0, str(repo_root))


HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
}


def parse_mcp_response(response: requests.Response) -> dict:
    """Return the JSON-RPC body of a plain JSON or event-stream response."""
    for line in response.text.splitlines():
        if line.startswith("data: "):
            return json.loads(line.removeprefix("data: "))
    return response.json()


def test_http_mode(port: int = 8000, timeout: int = 30):
    """Test the server in HTTP mode."""
    print(f"🚀 Starting server on port {port}...")

    # Start server process
    server_process = subprocess.Popen(
        [
            sys.executable,
            str(repo_root / "scripts" / "run_config_generator_server.py"),
            "--mode",
            "http",
            "--port",
            str(port),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

    try:
        # Wait for server to start
        print(f"⏳ Waiting for server to start (timeout: {timeout}s)...")
        start_time = time.time()
        server_ready = False

        while time.time() - start_time < timeout:
            try:
                # Try to connect to server with a proper MCP request
                response = requests.post(
                    f"http://localhost:{port}/mcp",
                    json={
                        "jsonrpc": "2.0",
                        "method": "initialize",
                        "params": {
                            "protocolVersion": "2024-11-05",
                            "capabilities": {},
                            "clientInfo": {"name": "test", "version": "1.0"},
                        },
                        "id": 1,
                    },
                    headers=HEADERS,
                    timeout=2,
                )
                if response.status_code == 200:
                    server_ready = True
                    print("✅ Server is ready!")
                    break
            except requests.exceptions.RequestException:
                pass
            time.sleep(1)

        if not server_ready:
            print("❌ Server failed to start within timeout")
            return False

        # Test MCP protocol endpoint
        print("\n🔍 Testing MCP tools/list endpoint...")
        try:
            response = requests.post(
                f"http://localhost:{port}/mcp",
                json={"jsonrpc": "2.0", "method": "tools/list", "id": 2},
                headers=HEADERS,
                timeout=5,
            )

            if response.status_code == 200:
                print("✅ MCP endpoint is responding")
                data = parse_mcp_response(response)
                if "result" in data:
                    tools = data.get("result", {}).get("tools", [])
                    print(f"📋 Found {len(tools)} tools")
                    for tool in tools[:3]:  # Show first 3 tools
                        print(f"   - {tool.get('name', 'unknown')}")
                    if len(tools) > 3:
                        print(f"   ... and {len(tools) - 3} more")
            else:
                print(f"⚠️  MCP endpoint returned status {response.status_code}")
                print(f"Response: {response.text}")
        except Exception as e:
            print(f"❌ Error testing MCP endpoint: {e}")

        return True

    finally:
        # Cleanup - always terminate the server process
        print("\n🛑 Stopping server...")
        server_process.terminate()
        try:
            server_process.wait(timeout=5)
            print("✅ Server stopped")
        except subprocess.TimeoutExpired:
            print("⚠️  Server didn't stop gracefully, killing...")
            server_process.kill()
            server_process.wait()
            print("✅ Server killed")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Test HTTP mode functionality")
    parser.add_argument("--port", type=int, default=8000, help="Port to test on")
    parser.add_argument("--timeout", type=int, default=30, help="Startup timeout in seconds")

    args = parser.parse_args()

    success = test_http_mode(port=args.port, timeout=args.timeout)
    sys.exit(0 if success else 1)
