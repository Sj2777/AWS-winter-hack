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

PARAM_OVERRIDES=("ReservedConcurrency=${RESERVED_CONCURRENCY}")
if [[ -z "${GUEST_TOKEN_SECRET:-}" ]]; then
  echo "GUEST_TOKEN_SECRET must be set to a strong secret before deployment." >&2
  exit 1
fi
PARAM_OVERRIDES+=("GuestTokenSecret=${GUEST_TOKEN_SECRET}")
if [[ -n "${ALLOWED_ORIGINS:-}" ]]; then
  PARAM_OVERRIDES+=("AllowedOrigins=${ALLOWED_ORIGINS}")
fi
if [[ -n "${COGNITO_CALLBACK_URLS:-}" ]]; then
  PARAM_OVERRIDES+=("CognitoCallbackUrls=${COGNITO_CALLBACK_URLS}")
fi
if [[ -n "${COGNITO_LOGOUT_URLS:-}" ]]; then
  PARAM_OVERRIDES+=("CognitoLogoutUrls=${COGNITO_LOGOUT_URLS}")
fi

echo "Deploying stack '${STACK_NAME}' to region '${REGION}' (ReservedConcurrency=${RESERVED_CONCURRENCY})..."
sam deploy \
  --template-file "${REPO_ROOT}/.aws-sam/build/template.yaml" \
  --stack-name "${STACK_NAME}" \
  --region "${REGION}" \
  --capabilities CAPABILITY_IAM \
  --resolve-s3 \
  --resolve-image-repos \
  --parameter-overrides "${PARAM_OVERRIDES[@]}" \
  --no-confirm-changeset \
  --no-fail-on-empty-changeset
