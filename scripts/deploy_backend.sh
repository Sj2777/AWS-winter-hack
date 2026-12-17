#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STACK_NAME="${1:-${STACK_NAME:-shaadi-dev}}"
REGION="${2:-${AWS_REGION:-ap-south-1}}"
RESERVED_CONCURRENCY="${3:-${RESERVED_CONCURRENCY:-0}}"

echo "Building SAM application from ${REPO_ROOT}/infra/template.yaml..."
sam build \
  --template-file "${REPO_ROOT}/infra/template.yaml" \
  --build-dir "${REPO_ROOT}/.aws-sam/build"

echo "Deploying stack '${STACK_NAME}' to region '${REGION}' (ReservedConcurrency=${RESERVED_CONCURRENCY})..."
sam deploy \
  --template-file "${REPO_ROOT}/.aws-sam/build/template.yaml" \
  --stack-name "${STACK_NAME}" \
  --region "${REGION}" \
  --capabilities CAPABILITY_IAM \
  --resolve-s3 \
  --resolve-image-repos \
  --parameter-overrides "ReservedConcurrency=${RESERVED_CONCURRENCY}" \
  --no-confirm-changeset \
  --no-fail-on-empty-changeset
