#!/usr/bin/env python3
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""
Post-process a cyclonedx-py `environment` scan into a completeness-asserted SBOM.

Hard-fails (rather than silently emitting an incomplete SBOM) if any component
in the scan is not reachable from the root component via `dependsOn` edges,
since an unreachable component is exactly the "not rooted at the target"
failure this tooling exists to prevent (see scripts/generate_sbom.sh).
"""

import json
import sys


def main() -> None:
    if len(sys.argv) != 3:
        print("usage: mark_sbom_complete.py <input.json> <output.json>", file=sys.stderr)
        raise SystemExit(2)

    src_path, dst_path = sys.argv[1], sys.argv[2]

    with open(src_path, encoding="utf-8") as f:
        bom = json.load(f)

    root_ref = bom.get("metadata", {}).get("component", {}).get("bom-ref")
    if not root_ref:
        raise SystemExit("SBOM has no metadata.component.bom-ref to root the graph at")

    edges = {entry["ref"]: set(entry.get("dependsOn", [])) for entry in bom.get("dependencies", [])}
    all_component_refs = {c["bom-ref"] for c in bom.get("components", [])}

    visited: set[str] = set()
    stack = [root_ref]
    while stack:
        node = stack.pop()
        if node in visited:
            continue
        visited.add(node)
        stack.extend(edges.get(node, ()))

    unreachable = all_component_refs - visited
    if unreachable:
        raise SystemExit(
            f"SBOM dependency graph is not fully rooted at '{root_ref}': "
            f"{len(unreachable)} component(s) unreachable: {sorted(unreachable)[:10]}"
        )

    # Assert completeness of the now-verified rooted graph (CycloneDX
    # `compositions`), addressing the "not marked complete" gap.
    bom["compositions"] = [
        {
            "aggregate": "complete",
            "dependencies": [root_ref],
        }
    ]

    with open(dst_path, "w", encoding="utf-8") as f:
        json.dump(bom, f, indent=2)
        f.write("\n")

    print(
        f"Verified {len(all_component_refs)} component(s) all reachable from root "
        f"'{root_ref}'; marked dependency graph complete."
    )


if __name__ == "__main__":
    main()
