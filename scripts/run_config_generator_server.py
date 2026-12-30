#!/usr/bin/env python3
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Startup script for the Secure AI Foundations MCP Server
"""

import sys
from pathlib import Path

# Add repository root to Python path (parent of scripts folder)
repo_root = Path(__file__).parent.parent
sys.path.insert(0, str(repo_root))

from app.config_server import main  # noqa: E402

if __name__ == "__main__":
    main()
