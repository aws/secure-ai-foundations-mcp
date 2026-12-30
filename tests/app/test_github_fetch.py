#!/usr/bin/env python3
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Simple test script to demonstrate GitHub repository fetching.
This will actually fetch the repository from GitHub and cache it.
"""

import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from ingestion.github_sync import CACHE_DIR, get_repository_location


def main():
    print("=" * 70)
    print("Secure AI Foundations Repository Fetch Test")
    print("=" * 70)
    print()

    print(f"Cache directory: {CACHE_DIR}")
    print(f"Cache exists before fetch: {CACHE_DIR.exists()}")
    print()

    print("Attempting to fetch Secure AI Foundations repository from GitHub...")
    print("(This may take a few seconds on first run)")
    print()

    try:
        repo_location = get_repository_location()
        print("✓ Repository fetch successful!")
        print()
        print(f"Repository location: {repo_location}")
        print()

        # Check what's in the cache
        repo_path = Path(repo_location)
        if repo_path.exists():
            print("Cache contents:")
            print(f"  - packages/ exists: {(repo_path / 'packages').exists()}")
            print(f"  - README.md exists: {(repo_path / 'README.md').exists()}")
            print(f"  - cache_metadata.json exists: {(repo_path / 'cache_metadata.json').exists()}")

            # Show metadata
            metadata_file = repo_path / "cache_metadata.json"
            if metadata_file.exists():
                import json

                with open(metadata_file) as f:
                    metadata = json.load(f)
                print()
                print("Cache metadata:")
                print(f"  - Commit SHA: {metadata.get('commit_sha', 'N/A')}")
                print(f"  - Branch: {metadata.get('branch', 'N/A')}")
                print(f"  - Cached at: {metadata.get('cached_at', 'N/A')}")

        print()
        print("=" * 70)
        print("Test completed successfully!")
        print("=" * 70)

    except Exception as e:
        print(f"✗ Repository fetch failed: {e}")
        print()
        print("This is expected if:")
        print("  - You don't have internet connection")
        print("  - GitHub is unreachable")
        print("  - GitHub API rate limit is exceeded")
        print()
        print("Solutions:")
        print("  - Check your internet connection")
        print("  - Wait a few minutes and try again")
        print("  - Use a local repository: --repo-location /path/to/repo")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
