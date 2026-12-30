#!/usr/bin/env bash
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
#
# Generate a license inventory for the OS / base-image package graph that the
# Dockerfile ships to customers. This complements the Python
# dependency license report (THIRD-PARTY-NOTICE.md), which only
# covers the uv.lock closure. Together they cover the full shipped runtime image.
#
# It reproduces the exact shipped OS layers — the python:3.13-slim base plus the
# `apt-get install curl git` edge from the Dockerfile — then enumerates every
# installed dpkg package with its version and declared license(s), read from the
# Debian machine-readable copyright files (/usr/share/doc/<pkg>/copyright).
#
# Output: docs/licenses/OS_BASE_IMAGE_LICENSES.md
#
# Usage: ./scripts/generate_os_licenses.sh
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"

# Keep in sync with Dockerfile: FROM line and the apt-get install list.
BASE_IMAGE="$(grep -m1 '^FROM ' Dockerfile | awk '{print $2}')"
APT_PACKAGES="curl git"
OUT="docs/licenses/OS_BASE_IMAGE_LICENSES.md"

mkdir -p "$(dirname "$OUT")"

# Enumerate packages + licenses inside a container built from the same layers the
# Dockerfile ships. Emits TSV: package<TAB>version<TAB>licenses.
raw="$(docker run --rm --entrypoint /bin/sh "$BASE_IMAGE" -c '
  set -e
  apt-get update >/dev/null 2>&1
  apt-get install -y --no-install-recommends '"$APT_PACKAGES"' >/dev/null 2>&1
  for pkg in $(dpkg-query -W -f="\${Package}\n"); do
    ver="$(dpkg-query -W -f="\${Version}" "$pkg" 2>/dev/null || echo "")"
    cp="/usr/share/doc/$pkg/copyright"
    if [ -f "$cp" ]; then
      # DEP-5 machine-readable "License:" fields; fall back to common tokens.
      lic="$(grep -h "^License:" "$cp" 2>/dev/null | sed "s/^License:[[:space:]]*//" \
             | sort -u | paste -sd "," - )"
      if [ -z "$lic" ]; then
        lic="$(grep -hoE "GPL-[0-9.]+|LGPL-[0-9.]+|Apache-2\.0|MIT|BSD-[0-9]-Clause|ISC|MPL-[0-9.]+|Public Domain|Zlib|curl|OpenSSL" "$cp" 2>/dev/null \
               | sort -u | paste -sd "," - )"
      fi
      [ -z "$lic" ] && lic="see-copyright-file"
    else
      lic="no-copyright-file"
    fi
    printf "%s\t%s\t%s\n" "$pkg" "$ver" "$lic"
  done
')"

count="$(printf "%s\n" "$raw" | grep -c . || true)"
generated="$(date -u +%Y-%m-%d)"

{
  echo "# OS / Base-Image Package License Inventory"
  echo
  echo "**Scope:** Operating-system and base-image packages shipped in the container"
  echo "runtime — the \`${BASE_IMAGE}\` base plus the \`apt-get install"
  echo "${APT_PACKAGES}\` edge in \`Dockerfile\`. This is the shipped runtime/base-image"
  echo "package graph. Python \`uv.lock\` dependencies are covered separately in"
  echo "[\`THIRD-PARTY-NOTICE.md\`](../../THIRD-PARTY-NOTICE.md); the two reports together cover the full shipped image."
  echo
  echo "**Generated:** ${generated} · \`dpkg-query\` + Debian copyright files, inside a"
  echo "container reproducing the shipped OS layers."
  echo "**Package count:** ${count} OS packages."
  echo
  echo "## Policy posture"
  echo
  echo "These are **standalone operating-system tools** present in the base image under"
  echo "their own licenses (mere aggregation), **not** libraries linked or bundled into"
  echo "the first-party Python solution. GPL/copyleft-licensed OS utilities (e.g. \`git\`,"
  echo "\`bash\`, \`coreutils\`) are distributed unmodified as separate executables, which"
  echo "does not create a derivative work of, or impose copyleft obligations on, this"
  echo "project. The copyleft-**deny** gate (\`license-check\` in \`.pre-commit-config.yaml\`)"
  echo "therefore applies to the Python link/bundle closure, where linking risk is real —"
  echo "not to this mere-aggregation OS graph, which is inventoried here for completeness."
  echo
  echo "## Package inventory"
  echo
  echo "| Package | Version | License(s) |"
  echo "|---------|---------|------------|"
  printf "%s\n" "$raw" | sort | while IFS=$'\t' read -r pkg ver lic; do
    [ -z "$pkg" ] && continue
    echo "| ${pkg} | ${ver} | ${lic} |"
  done
} > "$OUT"

echo "Wrote $OUT (${count} packages)"
