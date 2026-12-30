# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Tests for GitHub repository sync functionality.
"""

import ssl
import sys
import tarfile
from pathlib import Path
from unittest.mock import patch

import pytest

# Ensure proper imports by adding project root to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from ingestion.github_sync import (
    CA_BUNDLE_ENV_VARS,
    MAX_TARBALL_DOWNLOAD_BYTES,
    MAX_TARBALL_MEMBER_BYTES,
    MAX_TARBALL_MEMBER_COUNT,
    GitHubAPIError,
    _build_ssl_context,
    download_repository_tarball,
    extract_tarball,
    get_repository_location,
    is_cache_up_to_date,
    load_cache_metadata,
    save_cache_metadata,
)


class TestGitHubSync:
    """Test GitHub repository sync functionality."""

    def test_save_and_load_cache_metadata(self, tmp_path):
        """Test saving and loading cache metadata."""
        commit_sha = "abc123def456"  # pragma: allowlist secret
        branch = "main"

        # Save metadata
        save_cache_metadata(tmp_path, commit_sha, branch)

        # Load metadata
        metadata = load_cache_metadata(tmp_path)

        assert metadata is not None
        assert metadata["commit_sha"] == commit_sha
        assert metadata["branch"] == branch
        assert "cached_at" in metadata

    def test_load_cache_metadata_missing_file(self, tmp_path):
        """Test loading metadata when file doesn't exist."""
        metadata = load_cache_metadata(tmp_path / "nonexistent")
        assert metadata is None

    def test_load_cache_metadata_invalid_json(self, tmp_path):
        """Test loading metadata with invalid JSON."""
        metadata_file = tmp_path / "cache_metadata.json"
        metadata_file.write_text("invalid json{")

        metadata = load_cache_metadata(tmp_path)
        assert metadata is None

    @patch("ingestion.github_sync.get_latest_commit_sha")
    def test_is_cache_up_to_date_no_cache(self, mock_get_sha, tmp_path):
        """Test cache check when cache doesn't exist."""
        result = is_cache_up_to_date(tmp_path / "nonexistent")
        assert result is False

    @patch("ingestion.github_sync.get_latest_commit_sha")
    def test_is_cache_up_to_date_no_metadata(self, mock_get_sha, tmp_path):
        """Test cache check when metadata doesn't exist."""
        tmp_path.mkdir(exist_ok=True)
        result = is_cache_up_to_date(tmp_path)
        assert result is False

    @patch("ingestion.github_sync.get_latest_commit_sha")
    def test_is_cache_up_to_date_same_sha(self, mock_get_sha, tmp_path):
        """Test cache check when SHA matches."""
        commit_sha = "abc123"
        branch = "main"

        # Setup cache
        tmp_path.mkdir(exist_ok=True)
        save_cache_metadata(tmp_path, commit_sha, branch)

        # Mock GitHub API to return same SHA
        mock_get_sha.return_value = commit_sha

        result = is_cache_up_to_date(tmp_path, branch)
        assert result is True

    @patch("ingestion.github_sync.get_latest_commit_sha")
    def test_is_cache_up_to_date_different_sha(self, mock_get_sha, tmp_path):
        """Test cache check when SHA differs."""
        old_sha = "abc123"
        new_sha = "def456"
        branch = "main"

        # Setup cache with old SHA
        tmp_path.mkdir(exist_ok=True)
        save_cache_metadata(tmp_path, old_sha, branch)

        # Mock GitHub API to return new SHA
        mock_get_sha.return_value = new_sha

        result = is_cache_up_to_date(tmp_path, branch)
        assert result is False

    @patch("ingestion.github_sync.get_latest_commit_sha")
    def test_is_cache_up_to_date_different_branch(self, mock_get_sha, tmp_path):
        """Test cache check when branch differs."""
        commit_sha = "abc123"

        # Setup cache for main branch
        tmp_path.mkdir(exist_ok=True)
        save_cache_metadata(tmp_path, commit_sha, "main")

        # Check against develop branch
        result = is_cache_up_to_date(tmp_path, "develop")
        assert result is False

    @patch("ingestion.github_sync.get_latest_commit_sha")
    def test_is_cache_up_to_date_github_error(self, mock_get_sha, tmp_path):
        """Test cache check fails CLOSED when GitHub API fails."""
        commit_sha = "abc123"
        branch = "main"

        # Setup cache
        tmp_path.mkdir(exist_ok=True)
        save_cache_metadata(tmp_path, commit_sha, branch)

        # Mock GitHub API to raise error
        mock_get_sha.side_effect = GitHubAPIError("API error")

        # Should fail CLOSED: freshness cannot be verified, so NOT confirmed
        # fresh (returns False) but must NOT raise.
        result = is_cache_up_to_date(tmp_path, branch)
        assert result is False

    def test_get_repository_location_with_valid_local_path(self, tmp_path):
        """Test getting repository location with valid local path."""
        local_repo = tmp_path / "local_repo"
        local_repo.mkdir()

        result = get_repository_location(local_path=str(local_repo))
        assert result == str(local_repo.absolute())

    def test_get_repository_location_with_invalid_local_path(self, tmp_path):
        """Test getting repository location with invalid local path raises error when no fallback."""
        with patch("ingestion.github_sync.fetch_mdaa_repository") as mock_fetch:
            mock_fetch.side_effect = GitHubAPIError("GitHub error")

            # Should raise error when no valid cache or local path
            with pytest.raises(GitHubAPIError) as exc_info:
                get_repository_location(
                    local_path="/nonexistent/path", cache_dir=tmp_path / "nonexistent"
                )

            assert "does not exist" in str(exc_info.value)

    @patch("ingestion.github_sync.fetch_mdaa_repository")
    def test_get_repository_location_github_success(self, mock_fetch, tmp_path):
        """Test getting repository location from GitHub."""
        cache_dir = tmp_path / "cache"
        cache_dir.mkdir()

        mock_fetch.return_value = cache_dir

        result = get_repository_location()
        assert result == str(cache_dir.absolute())

    @patch("ingestion.github_sync.fetch_mdaa_repository")
    def test_get_repository_location_fallback_to_cache(self, mock_fetch, tmp_path):
        """Test fallback to existing cache when GitHub fails."""
        cache_dir = tmp_path / "cache"
        cache_dir.mkdir()
        (cache_dir / "packages").mkdir()  # Make it look like a valid repo

        mock_fetch.side_effect = GitHubAPIError("GitHub error")

        result = get_repository_location(cache_dir=cache_dir)
        assert result == str(cache_dir.absolute())

    @patch("ingestion.github_sync.fetch_mdaa_repository")
    def test_get_repository_location_all_fail(self, mock_fetch, tmp_path):
        """Test when all strategies fail."""
        mock_fetch.side_effect = GitHubAPIError("GitHub error")

        with pytest.raises(GitHubAPIError) as exc_info:
            get_repository_location(cache_dir=tmp_path / "nonexistent")

        assert "Failed to get repository location" in str(exc_info.value)


class TestExtractTarballSecurity:
    """Test that tarball extraction is safe against path traversal (tar slip)."""

    def _make_tarball(self, tarball_path: Path, member_name: str, content: bytes = b"pwned"):
        import io

        with tarfile.open(tarball_path, "w:gz") as tar:
            data = io.BytesIO(content)
            info = tarfile.TarInfo(name=member_name)
            info.size = len(content)
            tar.addfile(info, data)

    def test_extract_tarball_rejects_path_traversal(self, tmp_path):
        """A member escaping the target dir (../evil) must be rejected."""
        tarball_path = tmp_path / "malicious.tar.gz"
        self._make_tarball(tarball_path, "../evil")

        extract_to = tmp_path / "extract"
        with pytest.raises(GitHubAPIError) as exc_info:
            extract_tarball(tarball_path, extract_to)

        assert "traversal" in str(exc_info.value).lower()

        # The malicious file must NOT have been written outside the target dir
        assert not (tmp_path / "evil").exists()

    def test_extract_tarball_rejects_absolute_path(self, tmp_path):
        """An absolute-path member must be rejected."""
        escape_target = tmp_path / "outside" / "evil"
        tarball_path = tmp_path / "malicious_abs.tar.gz"
        # tarfile strips a single leading slash, so build a path that still
        # resolves outside the extraction directory.
        self._make_tarball(tarball_path, f"../../{escape_target.name}")

        extract_to = tmp_path / "extract_abs"
        with pytest.raises(GitHubAPIError):
            extract_tarball(tarball_path, extract_to)

    def test_extract_tarball_accepts_safe_members(self, tmp_path):
        """A well-formed tarball extracts normally."""
        tarball_path = tmp_path / "safe.tar.gz"
        self._make_tarball(tarball_path, "repo-sha/file.txt", content=b"hello")

        extract_to = tmp_path / "extract_safe"
        repo_root = extract_tarball(tarball_path, extract_to)

        assert repo_root.is_dir()
        assert (extract_to / "repo-sha" / "file.txt").read_text() == "hello"

    def test_extract_tarball_rejects_too_many_members(self, tmp_path):
        """A tarball with more than MAX_TARBALL_MEMBER_COUNT entries is rejected."""
        import io

        tarball_path = tmp_path / "manymembers.tar.gz"
        with tarfile.open(tarball_path, "w:gz") as tar:
            for i in range(MAX_TARBALL_MEMBER_COUNT + 1):
                data = io.BytesIO(b"x")
                info = tarfile.TarInfo(name=f"repo-sha/f{i}")
                info.size = 1
                tar.addfile(info, data)

        extract_to = tmp_path / "extract_many"
        with pytest.raises(GitHubAPIError) as exc_info:
            extract_tarball(tarball_path, extract_to)
        assert "member count" in str(exc_info.value).lower()

    def test_extract_tarball_rejects_oversized_member(self, tmp_path):
        """A single member larger than MAX_TARBALL_MEMBER_BYTES is rejected."""
        tarball_path = tmp_path / "bigmember.tar.gz"
        with tarfile.open(tarball_path, "w:gz") as tar:
            info = tarfile.TarInfo(name="repo-sha/huge.bin")
            info.size = MAX_TARBALL_MEMBER_BYTES + 1
            # Use a sparse-ish approach: addfile requires a fileobj with that
            # many readable bytes, so build one that reports the size via
            # TarInfo without materializing the full content on disk.
            import io

            class _FakeBig(io.RawIOBase):
                def __init__(self, size):
                    super().__init__()
                    self._remaining = size

                def readable(self):
                    return True

                def readinto(self, b):
                    n = min(len(b), self._remaining)
                    b[:n] = b"\0" * n
                    self._remaining -= n
                    return n

            tar.addfile(info, io.BufferedReader(_FakeBig(info.size), buffer_size=1024 * 1024))

        extract_to = tmp_path / "extract_big"
        with pytest.raises(GitHubAPIError) as exc_info:
            extract_tarball(tarball_path, extract_to)
        assert "per-entry cap" in str(exc_info.value).lower()


class TestDownloadTarballSizeCap:
    """Test that the tarball download enforces the byte-count budgets."""

    def test_rejects_oversized_content_length(self, tmp_path):
        """An over-cap Content-Length header is rejected before any bytes are read."""

        class _FakeResponse:
            headers = {"Content-Length": str(MAX_TARBALL_DOWNLOAD_BYTES + 1)}

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read(self, n):
                raise AssertionError("must not read body after Content-Length rejection")

        with patch("ingestion.github_sync.urllib.request.urlopen", return_value=_FakeResponse()):
            with pytest.raises(GitHubAPIError) as exc_info:
                download_repository_tarball("deadbeef", tmp_path / "out.tar.gz")
        assert "content-length" in str(exc_info.value).lower()
        assert not (tmp_path / "out.tar.gz").exists()

    def test_rejects_when_running_total_exceeds_cap(self, tmp_path):
        """No/understated Content-Length still gets caught by the byte-counted read."""
        chunk = b"\0" * 8192
        # Enough chunks to exceed the cap; no Content-Length header at all.
        n_chunks = (MAX_TARBALL_DOWNLOAD_BYTES // len(chunk)) + 2

        class _FakeResponse:
            headers: dict[str, str] = {}

            def __init__(self):
                self._left = n_chunks

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read(self, n):
                if self._left <= 0:
                    return b""
                self._left -= 1
                return chunk

        with patch("ingestion.github_sync.urllib.request.urlopen", return_value=_FakeResponse()):
            with pytest.raises(GitHubAPIError) as exc_info:
                download_repository_tarball("deadbeef", tmp_path / "out2.tar.gz")
        assert "byte cap" in str(exc_info.value).lower()
        # Partial file must be cleaned up, not left half-written.
        assert not (tmp_path / "out2.tar.gz").exists()


class TestTLSVerification:
    """Test TLS certificate verification is always enforced."""

    def test_ssl_context_verified_by_default(self, monkeypatch):
        """By default, the context must verify certs."""
        for env_var in CA_BUNDLE_ENV_VARS:
            monkeypatch.delenv(env_var, raising=False)
        context = _build_ssl_context()
        assert context.verify_mode == ssl.CERT_REQUIRED
        assert context.check_hostname is True

    def test_ssl_context_stays_verified_even_with_legacy_insecure_var(self, monkeypatch):
        """The removed insecure opt-out env var can no longer weaken verification."""
        for env_var in CA_BUNDLE_ENV_VARS:
            monkeypatch.delenv(env_var, raising=False)
        monkeypatch.setenv("MDAA_GITHUB_INSECURE_TLS", "true")
        context = _build_ssl_context()
        assert context.verify_mode == ssl.CERT_REQUIRED
        assert context.check_hostname is True

    def test_ssl_context_loads_custom_ca_bundle(self, monkeypatch):
        """A custom CA bundle env var is honored while keeping verification on."""
        ca_file = ssl.get_default_verify_paths().cafile
        if not ca_file or not Path(ca_file).is_file():
            pytest.skip("no system CA bundle available to point the env var at")
        for env_var in CA_BUNDLE_ENV_VARS:
            monkeypatch.delenv(env_var, raising=False)
        monkeypatch.setenv("MDAA_GITHUB_CA_BUNDLE", ca_file)
        context = _build_ssl_context()
        assert context.verify_mode == ssl.CERT_REQUIRED
        assert context.check_hostname is True

    def test_ssl_context_invalid_ca_bundle_falls_back_to_verified(self, monkeypatch):
        """An unreadable CA bundle falls back to the verifying system trust store."""
        for env_var in CA_BUNDLE_ENV_VARS:
            monkeypatch.delenv(env_var, raising=False)
        monkeypatch.setenv("MDAA_GITHUB_CA_BUNDLE", "/no/such/ca-bundle.pem")
        context = _build_ssl_context()
        assert context.verify_mode == ssl.CERT_REQUIRED
        assert context.check_hostname is True


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
