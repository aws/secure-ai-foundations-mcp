# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Secure AI Foundations MCP Server - Main Entry Point

This is the main entry point for the MCP server.
It imports and runs the server from config_server.py
"""

from app.config_server import main

if __name__ == "__main__":
    main()
