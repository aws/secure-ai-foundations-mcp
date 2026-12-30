#!/usr/bin/env bash
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
#
# Build a verifiable, build-time CycloneDX SBOM for the production dependency
# closure, rooted at this project's own component.
#
# Lockfile-based dependency scanners do not emit `dependsOn` edges from this
# project's own component, so their graph cannot prove completeness. This
# script instead:
#   1. Materializes a clean, production-only virtualenv from the locked
#      dependency set (`uv sync --frozen --no-dev`), so the scanned closure is
#      exactly what ships, no dev-only tooling.
#   2. Scans that *installed* environment with `cyclonedx-py environment`,
#      which reads each package's declared dependencies and emits a `dependsOn`
#      edge for every one of them. The root component is set from this
#      project's own `pyproject.toml` (PEP 621), so the resulting graph is
#      rooted at the target with every component reachable from it (verified
#      below; the build fails if any component is orphaned).
#   3. Marks the dependency graph as `complete` in the BOM's `compositions`
#      block (keyed on PURLs).
#
# Output: artifacts/sbom/cyclonedx-sbom.json (gitignored CI artifact).
#
# Usage: ./scripts/generate_sbom.sh [output-path]
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"

OUT="${1:-artifacts/sbom/cyclonedx-sbom.json}"
mkdir -p "$(dirname "$OUT")"

SCRATCH="$(mktemp -d)"
trap 'rm -rf "$SCRATCH"' EXIT
SBOM_VENV="$SCRATCH/sbom-venv"

echo "Materializing production-only dependency closure..."
UV_PROJECT_ENVIRONMENT="$SBOM_VENV" uv sync --frozen --no-dev --quiet

echo "Scanning environment to build the rooted dependency graph..."
uvx --from cyclonedx-bom==7.5.0 cyclonedx-py environment \
  --pyproject pyproject.toml \
  --output-reproducible \
  -o "$SCRATCH/sbom.raw.json" \
  "$SBOM_VENV"

python3 "$REPO_ROOT/scripts/mark_sbom_complete.py" "$SCRATCH/sbom.raw.json" "$OUT"

echo "SBOM written to $OUT"
