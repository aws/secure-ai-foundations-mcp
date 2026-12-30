#!/usr/bin/env bash
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
#
# Enforce — not just document — that the two subnets configured for
# the AgentCore runtime's networkConfiguration span distinct Availability
# Zones. This repo creates no VPC/subnet resources (the deployer supplies
# pre-existing ones via infra/mdaa.yaml's context.subnet_id_1/subnet_id_2),
# so AZ coverage can never be a build-time/IaC-authoring-time fact — it only
# exists as live AWS state in the deployer's own account, at the moment they
# fill in those two subnet ids. This script is how that fact gets checked:
# at deploy time, against whatever the deployer actually supplied, failing
# the deploy outright if both land in the same AZ.
#
# Usage: ./scripts/validate_subnet_azs.sh [path/to/mdaa.yaml]
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MDAA_YAML="${1:-$REPO_ROOT/infra/mdaa.yaml}"

read -r SUBNET_1 SUBNET_2 <<EOF
$(cd "$REPO_ROOT" && uv run python3 - "$MDAA_YAML" <<'PY'
import sys

import yaml

with open(sys.argv[1], encoding="utf-8") as f:
    config = yaml.safe_load(f)

context = config.get("context", {})
print(context.get("subnet_id_1", ""), context.get("subnet_id_2", ""))
PY
)
EOF

for subnet in "$SUBNET_1" "$SUBNET_2"; do
  if [[ -z "$subnet" || "$subnet" == "<subnet_id_"* ]]; then
    echo "ERROR: $MDAA_YAML's context.subnet_id_1/subnet_id_2 is still an unresolved placeholder ('$subnet')." >&2
    echo "Replace both with real subnet ids before deploying." >&2
    exit 1
  fi
done

AZ_1="$(aws ec2 describe-subnets --subnet-ids "$SUBNET_1" --query 'Subnets[0].AvailabilityZone' --output text)"
AZ_2="$(aws ec2 describe-subnets --subnet-ids "$SUBNET_2" --query 'Subnets[0].AvailabilityZone' --output text)"

echo "subnet_id_1=$SUBNET_1 -> $AZ_1"
echo "subnet_id_2=$SUBNET_2 -> $AZ_2"

if [[ "$AZ_1" == "$AZ_2" ]]; then
  echo "ERROR: both configured subnets are in the same Availability Zone ($AZ_1)." >&2
  echo "The AgentCore runtime needs 2 private subnets in DIFFERENT AZs for high availability." >&2
  echo "Update context.subnet_id_1/subnet_id_2 in infra/mdaa.yaml and re-run." >&2
  exit 1
fi

echo "OK: subnets span distinct Availability Zones ($AZ_1, $AZ_2)."
