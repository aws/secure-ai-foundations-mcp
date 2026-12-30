# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Integration tests for GitHub repository sync with server initialization.
"""

import sys
from pathlib import Path
from unittest.mock import patch

import pytest

# Ensure proper imports by adding project root to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from ingestion.github_sync import (
    GitHubAPIError,
    fetch_mdaa_repository,
    get_repository_location,
)


class TestGitHubSyncIntegration:
    """Integration tests for GitHub sync functionality."""

    @patch("ingestion.github_sync.get_latest_commit_sha")
    @patch("ingestion.github_sync.download_repository_tarball")
    @patch("ingestion.github_sync.extract_tarball")
    def test_fetch_mdaa_repository_full_flow(
        self, mock_extract, mock_download, mock_get_sha, tmp_path
    ):
        """Test complete repository fetch flow."""
        # Setup mocks
        commit_sha = "abc123def456"  # pragma: allowlist secret
        mock_get_sha.return_value = commit_sha

        # Mock extraction to return a fake repo directory
        fake_repo = tmp_path / "extracted_repo"
        fake_repo.mkdir()
        (fake_repo / "packages").mkdir()
        mock_extract.return_value = fake_repo

        cache_dir = tmp_path / "cache"

        # Fetch repository
        result = fetch_mdaa_repository(cache_dir=cache_dir, force_refresh=True)

        # Verify calls
        mock_get_sha.assert_called_once()
        mock_download.assert_called_once()
        mock_extract.assert_called_once()

        # Verify result
        assert result == cache_dir
        assert cache_dir.exists()
        assert (cache_dir / "cache_metadata.json").exists()

    @patch("ingestion.github_sync.is_cache_up_to_date")
    def test_fetch_mdaa_repository_uses_cache(self, mock_is_up_to_date, tmp_path):
        """Test that fetch uses cache when up-to-date."""
        # Setup cache
        cache_dir = tmp_path / "cache"
        cache_dir.mkdir()
        (cache_dir / "packages").mkdir()

        # Mock cache as up-to-date
        mock_is_up_to_date.return_value = True

        # Fetch repository
        result = fetch_mdaa_repository(cache_dir=cache_dir)

        # Should return cache without fetching
        assert result == cache_dir
        mock_is_up_to_date.assert_called_once()

    def test_get_repository_location_priority_order(self, tmp_path):
        """Test that get_repository_location follows correct priority."""
        # Create a local repo
        local_repo = tmp_path / "local"
        local_repo.mkdir()

        # Should use local path first (highest priority)
        result = get_repository_location(local_path=str(local_repo))
        assert result == str(local_repo.absolute())

    @patch("ingestion.github_sync.fetch_mdaa_repository")
    def test_get_repository_location_github_fallback(self, mock_fetch, tmp_path):
        """Test fallback from local to GitHub."""
        # Setup GitHub fetch to succeed
        cache_dir = tmp_path / "cache"
        cache_dir.mkdir()
        mock_fetch.return_value = cache_dir

        # Call without local path
        result = get_repository_location()

        # Should fetch from GitHub
        mock_fetch.assert_called_once()
        assert result == str(cache_dir.absolute())

    @patch("ingestion.github_sync.fetch_mdaa_repository")
    def test_get_repository_location_cache_fallback(self, mock_fetch, tmp_path):
        """Test fallback to existing cache when GitHub fails."""
        # Setup existing cache
        cache_dir = tmp_path / "cache"
        cache_dir.mkdir()
        (cache_dir / "packages").mkdir()

        # Mock GitHub fetch to fail
        mock_fetch.side_effect = GitHubAPIError("Network error")

        # Should fall back to cache
        result = get_repository_location(cache_dir=cache_dir)
        assert result == str(cache_dir.absolute())

    @patch("ingestion.github_sync.get_latest_commit_sha")
    def test_github_api_error_handling(self, mock_get_sha):
        """Test proper error handling for GitHub API errors."""
        mock_get_sha.side_effect = GitHubAPIError("API error")

        with pytest.raises(GitHubAPIError):
            fetch_mdaa_repository(force_refresh=True)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
