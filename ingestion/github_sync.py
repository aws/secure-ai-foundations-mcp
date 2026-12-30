# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

import json
import os
import shutil
import ssl
import tarfile
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

# Use try/except to handle both test and production imports
try:
    from app.utils.logger import logger
    from app.utils.utils import find_files_by_extensions, safe_read_text
except (ImportError, ModuleNotFoundError):
    # Fallback for test environment
    import sys

    sys.path.insert(0, str(Path(__file__).parent.parent))
    from app.utils.logger import logger
    from app.utils.utils import find_files_by_extensions, safe_read_text

# TLS certificate verification is ALWAYS enabled for GitHub requests; there is
# no supported way to disable it. Environments that intercept TLS with a
# corporate proxy must add the proxy's CA to the trust store rather than turning
# verification off: point ``MDAA_GITHUB_CA_BUNDLE`` (or the standard
# ``SSL_CERT_FILE`` / ``REQUESTS_CA_BUNDLE``) at the trusted CA bundle. This
# keeps the channel authenticated and defeats man-in-the-middle tampering of the
# externally fetched repository tarball (CWE-295).
CA_BUNDLE_ENV_VARS = ("MDAA_GITHUB_CA_BUNDLE", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE")


def _build_ssl_context() -> ssl.SSLContext:
    """
    Build the certificate-verifying SSL context used for GitHub requests.

    Always verifies server certificates. If one of ``MDAA_GITHUB_CA_BUNDLE``,
    ``SSL_CERT_FILE``, or ``REQUESTS_CA_BUNDLE`` points at a readable CA bundle,
    that bundle is loaded (in addition to the system trust store) so trusted
    interception proxies can be supported without weakening verification.
    """
    for env_var in CA_BUNDLE_ENV_VARS:
        ca_bundle = os.environ.get(env_var, "").strip()
        if ca_bundle:
            try:
                context = ssl.create_default_context(cafile=ca_bundle)
                # A custom CA bundle changes the trust anchor for the upstream Secure AI Foundations
                # fetch — a malicious bundle enables a MITM proxy to substitute the
                # repository content that feeds generated infra configs. Warn loudly
                # so this override is never silent; only set it to a CA you trust.
                logger.warning(
                    f"Using a CUSTOM CA bundle for GitHub fetches from {env_var}={ca_bundle}. "
                    "This overrides the default trust anchor for upstream repository "
                    "integrity; ensure the bundle is trusted (a malicious CA enables MITM)."
                )
                return context
            except (OSError, ssl.SSLError) as e:
                logger.warning(
                    f"Failed to load CA bundle from {env_var}={ca_bundle}: {e}. "
                    "Falling back to the system trust store."
                )
                break
    return ssl.create_default_context()


_ssl_context = _build_ssl_context()


def get_node_package_name(node_project_path: str) -> str:
    """
    Returns the node package name for this node project
    Args:
        node_project_path: location of the cloned repo

    Returns:
        the node package name
    """
    with open(os.path.join(node_project_path, "package.json")) as f:
        package_info = json.load(f)
        return package_info.get("name")


def list_cdk_application_paths(repo_location: str):
    """
    Returns a list of all cdk applications in the repository.
    Args:
        repo_location: location of the cloned repo

    Returns:
        a list of all Node applications in the repository
    """
    root_folder = os.path.join(repo_location, "packages", "apps")
    node_apps = []
    for dirpath, dirnames, filenames in os.walk(root_folder):
        if "package.json" in filenames:
            node_apps.append(dirpath)
            # Prevent descending into subdirectories of this Node app
            dirnames.clear()
    return node_apps


def find_node_application(top_folder_path: str, node_path: str) -> str | None:
    for root, dirs, files in os.walk(top_folder_path):
        if "node_modules" in dirs:
            # noinspection PyUnresolvedReferences
            dirs.remove("node_modules")
        # Check for package.json
        if "package.json" in files:
            try:
                if get_node_package_name(root) == node_path:
                    return root
            except (json.JSONDecodeError, KeyError):
                continue
    return None


def find_ancestor_folder(start_path: str, target_folder_name: str):
    """
    Searches up to 5 levels above the given start_path for a folder named 'constructs'.
    Returns the path to the 'constructs' folder if found, otherwise returns None.
    """
    if not target_folder_name:
        raise ValueError("Target folder name cannot be empty")
    current_path = os.path.abspath(start_path)
    for _ in range(5):
        constructs_path = os.path.join(current_path, target_folder_name)
        if os.path.isdir(constructs_path):
            return constructs_path
        # Move up one directory level
        parent_path = os.path.dirname(current_path)
        if parent_path == current_path:  # Reached the root directory
            break
        current_path = parent_path
    return None


def retrieve_l3construct_file_path(start_path: str, l3_construct_node_path: str) -> str | None:
    """
    Given a starting folder and an l3 construct node path, find the file path of this L3 construct
    """
    return (
        None
        if (constructs_path := find_ancestor_folder(start_path, "constructs")) is None
        else find_node_application(constructs_path, l3_construct_node_path)
    )


def read_architecture_diagram(node_project_folder: str) -> str | None:
    drawio_files = find_files_by_extensions(Path(node_project_folder) / "docs", ".drawio")
    return safe_read_text(drawio_files[0]) if drawio_files else None


# GitHub Repository Fetcher
GITHUB_REPO_OWNER = "aws"
GITHUB_REPO_NAME = "secure-ai-foundations"
GITHUB_API_BASE = "https://api.github.com"
GITHUB_REPO_URL = f"https://github.com/{GITHUB_REPO_OWNER}/{GITHUB_REPO_NAME}"
# Runtime sync always tracks the `main` branch HEAD. The image build still pins
# MDAA_REPO_REF; this governs only the runtime sync.
DEFAULT_BRANCH = "main"
# Budgets bounding the upstream tarball download/extraction so a
# compromised/mitm'd upstream byte stream (or a lying Content-Length) can't
# exhaust memory or disk on this process.
MAX_TARBALL_DOWNLOAD_BYTES = 500 * 1024 * 1024  # 500 MiB compressed
MAX_TARBALL_MEMBER_COUNT = 200_000
MAX_TARBALL_MEMBER_BYTES = 200 * 1024 * 1024  # 200 MiB for any single entry
MAX_TARBALL_EXPANDED_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB total expanded
MAX_TARBALL_COMPRESSION_RATIO = 100  # expanded:compressed heuristic, zip-bomb guard
# Use local .cache directory in project root instead of user home
CACHE_DIR = Path(__file__).parent.parent / ".cache" / "mdaa_repo"
CACHE_METADATA_FILE = "cache_metadata.json"


class GitHubAPIError(Exception):
    """Exception raised for GitHub API errors."""

    pass


class GitHubRateLimitError(GitHubAPIError):
    """Exception raised when GitHub API rate limit is exceeded."""

    pass


def _make_github_request(url: str) -> dict[str, Any]:
    """
    Make a request to GitHub API with proper error handling.

    Args:
        url: GitHub API URL to request

    Returns:
        JSON response from GitHub API

    Raises:
        GitHubRateLimitError: If rate limit is exceeded
        GitHubAPIError: For other API errors
    """
    headers = {
        "Accept": "application/vnd.github.v3+json",
        "User-Agent": "secure-ai-foundations-mcp",
    }

    if not url.lower().startswith("https://"):
        raise GitHubAPIError(f"Refusing non-HTTPS URL: {url}")
    request = urllib.request.Request(url, headers=headers)

    try:
        # scheme validated to be https above (guards file:/custom schemes)
        with urllib.request.urlopen(request, timeout=30, context=_ssl_context) as response:  # nosec B310
            return json.loads(response.read().decode())
    except urllib.error.HTTPError as e:
        if e.code == 403:
            # Check if it's a rate limit error
            rate_limit_remaining = e.headers.get("X-RateLimit-Remaining")
            if rate_limit_remaining == "0":
                reset_time = e.headers.get("X-RateLimit-Reset", "unknown")
                raise GitHubRateLimitError(
                    f"GitHub API rate limit exceeded. Resets at: {reset_time}. "
                    "Use --repo-location with a local Secure AI Foundations checkout to skip the fetch."
                ) from e
        error_msg = f"GitHub API request failed: {e.code} {e.reason}"
        try:
            error_body = json.loads(e.read().decode())
            error_msg += f" - {error_body.get('message', '')}"
        except Exception:  # Catch specific exception instead of bare except
            pass
        raise GitHubAPIError(error_msg) from e
    except urllib.error.URLError as e:
        raise GitHubAPIError(f"Network error accessing GitHub API: {e.reason}") from e
    except Exception as e:
        raise GitHubAPIError(f"Unexpected error accessing GitHub API: {str(e)}") from e


def get_latest_commit_sha(branch: str = DEFAULT_BRANCH) -> str:
    """
    Get the latest commit SHA for a specific branch.

    Args:
        branch: Branch name to check (default: main)

    Returns:
        Latest commit SHA

    Raises:
        GitHubAPIError: If API request fails
    """
    url = f"{GITHUB_API_BASE}/repos/{GITHUB_REPO_OWNER}/{GITHUB_REPO_NAME}/commits/{branch}"
    logger.info(f"Fetching latest commit SHA for branch: {branch}")

    try:
        data = _make_github_request(url)
        commit_sha = data["sha"]
        logger.info(f"Latest commit SHA: {commit_sha}")
        return commit_sha
    except Exception as e:
        logger.error(f"Failed to get latest commit SHA: {e}")
        raise


def download_repository_tarball(commit_sha: str, output_path: Path) -> None:
    """
    Download repository as tarball for a specific commit.

    Args:
        commit_sha: Commit SHA to download
        output_path: Path where tarball should be saved

    Raises:
        GitHubAPIError: If download fails
    """
    # Use GitHub's tarball URL (public repo, no authentication required)
    tarball_url = f"{GITHUB_REPO_URL}/archive/{commit_sha}.tar.gz"
    logger.info(f"Downloading repository tarball from: {tarball_url}")

    headers = {"User-Agent": "secure-ai-foundations-mcp"}

    if not tarball_url.lower().startswith("https://"):
        raise GitHubAPIError(f"Refusing non-HTTPS URL: {tarball_url}")
    request = urllib.request.Request(tarball_url, headers=headers)

    try:
        # scheme validated to be https above (guards file:/custom schemes)
        with urllib.request.urlopen(request, timeout=300, context=_ssl_context) as response:  # nosec B310
            # Reject an over-cap Content-Length up front; don't trust it
            # alone though, since it's attacker-controlled and may be absent or
            # wrong — the running-total check below is the real enforcement.
            content_length = response.headers.get("Content-Length")
            if content_length is not None:
                try:
                    if int(content_length) > MAX_TARBALL_DOWNLOAD_BYTES:
                        raise GitHubAPIError(
                            f"Tarball Content-Length ({content_length} bytes) exceeds "
                            f"the {MAX_TARBALL_DOWNLOAD_BYTES} byte cap"
                        )
                except ValueError:
                    pass  # malformed header; fall through to the byte-counted read below

            output_path.parent.mkdir(parents=True, exist_ok=True)
            total_bytes = 0
            with open(output_path, "wb") as f:
                # Download in chunks to handle large files
                chunk_size = 8192
                while True:
                    chunk = response.read(chunk_size)
                    if not chunk:
                        break
                    total_bytes += len(chunk)
                    if total_bytes > MAX_TARBALL_DOWNLOAD_BYTES:
                        raise GitHubAPIError(
                            f"Tarball download exceeded the {MAX_TARBALL_DOWNLOAD_BYTES} "
                            "byte cap; aborting"
                        )
                    f.write(chunk)
        logger.info(f"Repository tarball downloaded to: {output_path}")
    except GitHubAPIError:
        output_path.unlink(missing_ok=True)
        raise
    except urllib.error.HTTPError as e:
        raise GitHubAPIError(f"Failed to download tarball: {e.code} {e.reason}") from e
    except urllib.error.URLError as e:
        raise GitHubAPIError(f"Network error downloading tarball: {e.reason}") from e
    except Exception as e:
        raise GitHubAPIError(f"Unexpected error downloading tarball: {str(e)}") from e


def _safe_tar_members(
    tar: tarfile.TarFile, extract_to: Path, compressed_size_bytes: int
) -> list[tarfile.TarInfo]:
    """
    Validate tarball members to prevent path-traversal ("tar slip") attacks, and
    enforce size/count/ratio budgets so a hostile or corrupted archive
    can't exhaust memory or disk before extraction even starts.

    Each member is resolved against the extraction directory and rejected if it
    would escape that directory. Symlink/hardlink targets are validated the same
    way so a malicious archive cannot point a link outside the target tree.

    Members are iterated lazily via the TarFile's own iterator (``for member in
    tar``, which calls ``tar.next()`` under the hood) rather than
    ``tar.getmembers()``, which eagerly parses and buffers the full member index
    before this function can even start checking it. Lazy iteration lets the
    count/size caps below abort immediately without first paying the cost of
    indexing a pathological archive.

    Args:
        tar: Open TarFile to inspect
        extract_to: Directory members will be extracted into
        compressed_size_bytes: On-disk size of the tarball, for the
            compression-ratio zip-bomb heuristic

    Returns:
        List of members that are safe to extract

    Raises:
        GitHubAPIError: If any member escapes the extraction directory, or any
            budget (count, per-entry size, total expanded size, compression
            ratio) is exceeded
    """
    dest = extract_to.resolve()

    def _is_within(target: Path) -> bool:
        resolved = target.resolve()
        return resolved == dest or dest in resolved.parents

    safe_members: list[tarfile.TarInfo] = []
    member_count = 0
    total_expanded_bytes = 0
    for member in tar:
        member_count += 1
        if member_count > MAX_TARBALL_MEMBER_COUNT:
            raise GitHubAPIError(f"Tarball member count exceeds the {MAX_TARBALL_MEMBER_COUNT} cap")

        if member.isfile():
            if member.size > MAX_TARBALL_MEMBER_BYTES:
                raise GitHubAPIError(
                    f"Tarball member {member.name!r} ({member.size} bytes) exceeds "
                    f"the {MAX_TARBALL_MEMBER_BYTES} byte per-entry cap"
                )
            total_expanded_bytes += member.size
            if total_expanded_bytes > MAX_TARBALL_EXPANDED_BYTES:
                raise GitHubAPIError(
                    f"Tarball total expanded size exceeds the {MAX_TARBALL_EXPANDED_BYTES} byte cap"
                )
            if (
                compressed_size_bytes > 0
                and total_expanded_bytes / compressed_size_bytes > MAX_TARBALL_COMPRESSION_RATIO
            ):
                raise GitHubAPIError(
                    "Tarball compression ratio exceeds the "
                    f"{MAX_TARBALL_COMPRESSION_RATIO}:1 zip-bomb heuristic"
                )

        member_path = extract_to / member.name
        if not _is_within(member_path):
            raise GitHubAPIError(
                f"Unsafe path in tarball (path traversal detected): {member.name!r}"
            )

        if member.issym() or member.islnk():
            link_target = member_path.parent / member.linkname
            if not _is_within(link_target):
                raise GitHubAPIError(
                    f"Unsafe link target in tarball: {member.name!r} -> {member.linkname!r}"
                )

        if member.isdev():
            # Device/FIFO/block-special members have no legitimate place in a
            # source tarball and existing sparse-file size accounting doesn't
            # apply to them; reject outright rather than extract.
            raise GitHubAPIError(f"Refusing device/special file member in tarball: {member.name!r}")

        safe_members.append(member)

    return safe_members


def extract_tarball(tarball_path: Path, extract_to: Path) -> Path:
    """
    Extract tarball to specified directory.

    Args:
        tarball_path: Path to tarball file
        extract_to: Directory to extract to

    Returns:
        Path to extracted repository root

    Raises:
        GitHubAPIError: If extraction fails
    """
    logger.info(f"Extracting tarball to: {extract_to}")

    try:
        extract_to.mkdir(parents=True, exist_ok=True)
        compressed_size_bytes = tarball_path.stat().st_size

        with tarfile.open(tarball_path, "r:gz") as tar:
            # Sanitize members to prevent path-traversal ("tar slip") and enforce
            # size/count/ratio budgets before extracting
            safe_members = _safe_tar_members(tar, extract_to, compressed_size_bytes)
            # Also apply the stdlib "data" filter (Python 3.12+) for defense in
            # depth; it neutralizes absolute paths, traversal and unsafe links.
            extract_kwargs: dict[str, Any] = {"path": extract_to, "members": safe_members}
            if hasattr(tarfile, "data_filter"):
                extract_kwargs["filter"] = "data"
            # Members are sanitized via _safe_tar_members (rejects
            # absolute/traversal paths) and the stdlib "data" filter is applied above.
            tar.extractall(**extract_kwargs)  # nosec B202 # members sanitized by _safe_tar_members; stdlib "data" filter also applied

        # GitHub tarballs extract to a directory named {repo}-{sha}
        # Find the extracted directory
        extracted_dirs = [d for d in extract_to.iterdir() if d.is_dir()]
        if not extracted_dirs:
            raise GitHubAPIError("No directory found after extraction")

        repo_root = extracted_dirs[0]
        logger.info(f"Repository extracted to: {repo_root}")
        return repo_root

    except GitHubAPIError:
        # Preserve explicit extraction/security errors (e.g. path traversal)
        raise
    except tarfile.TarError as e:
        raise GitHubAPIError(f"Failed to extract tarball: {str(e)}") from e
    except Exception as e:
        raise GitHubAPIError(f"Unexpected error extracting tarball: {str(e)}") from e


def save_cache_metadata(cache_dir: Path, commit_sha: str, branch: str) -> None:
    """
    Save cache metadata to track repository version.

    Args:
        cache_dir: Cache directory
        commit_sha: Commit SHA that was cached
        branch: Branch name that was cached
    """
    metadata = {
        "commit_sha": commit_sha,
        "branch": branch,
        "cached_at": str(Path(cache_dir).stat().st_mtime),
    }

    metadata_path = cache_dir / CACHE_METADATA_FILE
    with open(metadata_path, "w") as f:
        json.dump(metadata, f, indent=2)

    logger.info(f"Cache metadata saved: {metadata}")


def load_cache_metadata(cache_dir: Path) -> dict[str, str] | None:
    """
    Load cache metadata to check repository version.

    Args:
        cache_dir: Cache directory

    Returns:
        Cache metadata dict or None if not found
    """
    metadata_path = cache_dir / CACHE_METADATA_FILE

    if not metadata_path.exists():
        return None

    try:
        with open(metadata_path) as f:
            metadata = json.load(f)
        logger.info(f"Loaded cache metadata: {metadata}")
        return metadata
    except Exception as e:
        logger.warning(f"Failed to load cache metadata: {e}")
        return None


def is_cache_up_to_date(cache_dir: Path, branch: str = DEFAULT_BRANCH) -> bool:
    """
    Check if cached repository is up-to-date with remote.

    Args:
        cache_dir: Cache directory
        branch: Branch to check against

    Returns:
        True if cache is up-to-date, False otherwise
    """
    if not cache_dir.exists():
        logger.info("Cache directory does not exist")
        return False

    metadata = load_cache_metadata(cache_dir)
    if not metadata:
        logger.info("No cache metadata found")
        return False

    cached_sha = metadata.get("commit_sha")
    cached_branch = metadata.get("branch")

    if cached_branch != branch:
        logger.info(f"Cached branch ({cached_branch}) differs from requested ({branch})")
        return False

    try:
        latest_sha = get_latest_commit_sha(branch)
        is_up_to_date = cached_sha == latest_sha

        if is_up_to_date:
            logger.info("Cache is up-to-date")
        else:
            logger.info(f"Cache is outdated. Cached: {cached_sha}, Latest: {latest_sha}")

        return is_up_to_date
    except GitHubAPIError as e:
        # Fail CLOSED: a network/rate-limit blip must NOT be treated as
        # "cache is fresh". We cannot confirm freshness, so report the cache as
        # NOT confirmed fresh. We do not raise here so the server can still
        # proceed using the local cache, but the freshness is unverified.
        logger.warning(f"Could not verify cache freshness against GitHub: {e}")
        logger.warning(
            "Failing closed: treating cache as NOT confirmed fresh "
            "(freshness could not be verified). Local cache will still be used."
        )
        return False


def fetch_mdaa_repository(
    cache_dir: Path = CACHE_DIR,
    branch: str = DEFAULT_BRANCH,
    force_refresh: bool = False,
) -> Path:
    """
    Fetch Secure AI Foundations repository from GitHub, using cache if available and up-to-date.

    Args:
        cache_dir: Directory to cache repository (default: ~/.cache/mdaa_repo)
        branch: Branch to fetch (default: main)
        force_refresh: Force re-download even if cache exists

    Returns:
        Path to cached repository root

    Raises:
        GitHubAPIError: If fetch fails
    """
    logger.info(f"Fetching Secure AI Foundations repository (branch: {branch})")

    # Check if cache is up-to-date
    if not force_refresh and is_cache_up_to_date(cache_dir, branch):
        logger.info(f"Using cached repository at: {cache_dir}")
        return cache_dir

    logger.info("Cache is outdated or doesn't exist, fetching from GitHub")

    try:
        # Get latest commit SHA
        commit_sha = get_latest_commit_sha(branch)

        # Create temporary directory for download
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            tarball_path = temp_path / "repo.tar.gz"

            # Download tarball
            download_repository_tarball(commit_sha, tarball_path)

            # Extract to temporary location
            extract_path = temp_path / "extracted"
            repo_root = extract_tarball(tarball_path, extract_path)

            # Remove old cache if exists
            if cache_dir.exists():
                logger.info(f"Removing old cache at: {cache_dir}")
                shutil.rmtree(cache_dir)

            # Move extracted repo to cache location
            cache_dir.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(repo_root), str(cache_dir))

            # Save cache metadata
            save_cache_metadata(cache_dir, commit_sha, branch)

        logger.info(f"Repository successfully cached at: {cache_dir}")
        return cache_dir

    except Exception as e:
        logger.error(f"Failed to fetch repository from GitHub: {e}")
        raise


def get_repository_location(
    local_path: str | None = None,
    cache_dir: Path = CACHE_DIR,
    branch: str = DEFAULT_BRANCH,
    force_refresh: bool = False,
) -> str:
    """
    Get Secure AI Foundations repository location, with fallback strategy.

    Strategy:
    1. If local_path is provided and exists, use it
    2. Otherwise, try to fetch from GitHub and use cache
    3. If GitHub fetch fails and cache exists, use cache
    4. If all fails, raise error

    Args:
        local_path: Optional local repository path to use as fallback
        cache_dir: Directory to cache repository
        branch: Branch to fetch from GitHub
        force_refresh: Force re-download from GitHub

    Returns:
        Path to repository (as string)

    Raises:
        GitHubAPIError: If all strategies fail
    """
    # Strategy 1: Use provided local path if it exists
    if local_path:
        local_path_obj = Path(local_path)
        if local_path_obj.exists() and local_path_obj.is_dir():
            logger.info(f"Using provided local repository path: {local_path}")
            return str(local_path_obj.absolute())
        else:
            logger.warning(f"Provided local path does not exist: {local_path}")

    # Strategy 2: Try to fetch from GitHub
    try:
        repo_path = fetch_mdaa_repository(cache_dir, branch, force_refresh)
        logger.info(f"Using GitHub-fetched repository at: {repo_path}")
        return str(repo_path.absolute())
    except GitHubAPIError as e:
        logger.warning(f"Failed to fetch from GitHub: {e}")

        # Strategy 3: Use existing cache if available
        if cache_dir.exists() and (cache_dir / "packages").exists():
            logger.info(f"GitHub fetch failed, using existing cache at: {cache_dir}")
            return str(cache_dir.absolute())

        # Strategy 4: All strategies failed
        error_msg = (
            "Failed to get repository location. "
            "GitHub fetch failed and no valid cache or local path available. "
        )
        if local_path:
            error_msg += f"Provided local path '{local_path}' does not exist. "
        error_msg += "Please provide a valid --repo-location path or ensure GitHub is accessible."
        logger.error(error_msg)
        raise GitHubAPIError(error_msg) from e
