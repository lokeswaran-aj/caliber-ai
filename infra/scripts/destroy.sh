#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TF_DIR="${ROOT_DIR}/infra/terraform"

ENVIRONMENT="${ENVIRONMENT:-hackathon}"
ENV_TFVARS="${TF_DIR}/environments/${ENVIRONMENT}.tfvars"

read_tfvar() {
  local key="$1"
  local file="$2"
  if [[ -f "${file}" ]]; then
    sed -nE "s/^[[:space:]]*${key}[[:space:]]*=[[:space:]]*\"([^\"]*)\".*/\1/p" "${file}" | tail -n 1
  fi
}

TFVARS_PROJECT_ID="$(read_tfvar "project_id" "${ENV_TFVARS}")"
TFVARS_REGION="$(read_tfvar "region" "${ENV_TFVARS}")"
TFVARS_ZONE="$(read_tfvar "zone" "${ENV_TFVARS}")"
TFVARS_NAME_PREFIX="$(read_tfvar "name_prefix" "${ENV_TFVARS}")"

if [[ -n "${PROJECT_ID:-}" && -n "${TFVARS_PROJECT_ID}" && "${PROJECT_ID}" != "${TFVARS_PROJECT_ID}" ]]; then
  echo "ERROR: PROJECT_ID=${PROJECT_ID} conflicts with project_id=${TFVARS_PROJECT_ID} in ${ENV_TFVARS}." >&2
  echo "       Use a separate ENVIRONMENT (e.g. ENVIRONMENT=dev PROJECT_ID=${PROJECT_ID}) to target another project." >&2
  exit 1
fi

PROJECT_ID="${PROJECT_ID:-${TFVARS_PROJECT_ID:-$(gcloud config get-value project 2>/dev/null || true)}}"
REGION="${REGION:-${TFVARS_REGION:-asia-south1}}"
ZONE="${ZONE:-${TFVARS_ZONE:-${REGION}-a}}"
NAME_PREFIX="${NAME_PREFIX:-${TFVARS_NAME_PREFIX:-caliber}}"
TF_STATE_BUCKET="${TF_STATE_BUCKET:-caliber-ai-tfstate-${PROJECT_ID}}"
TF_STATE_PREFIX="${TF_STATE_PREFIX:-caliber-ai/${ENVIRONMENT}}"
AUTO_APPROVE=""

for arg in "$@"; do
  case "${arg}" in
    -y|--yes|--auto-approve)
      AUTO_APPROVE="-auto-approve"
      ;;
    *)
      echo "Unknown argument: ${arg}" >&2
      echo "Usage: $0 [--yes]" >&2
      exit 1
      ;;
  esac
done

if [[ -z "${PROJECT_ID}" ]]; then
  echo "ERROR: PROJECT_ID is required (set PROJECT_ID=... or run 'gcloud config set project <id>')." >&2
  exit 1
fi

TF_VARS=()
if [[ -f "${ENV_TFVARS}" ]]; then
  TF_VARS+=(-var-file="${ENV_TFVARS}")
fi

TF_VARS+=(
  -var="project_id=${PROJECT_ID}"
  -var="region=${REGION}"
  -var="zone=${ZONE}"
  -var="name_prefix=${NAME_PREFIX}"
  -var="environment=${ENVIRONMENT}"
  -var="deploy_services=true"
)

if [[ -n "${WEB_DOMAIN+x}" ]]; then
  TF_VARS+=(-var="web_domain=${WEB_DOMAIN}")
fi
if [[ -n "${API_DOMAIN+x}" ]]; then
  TF_VARS+=(-var="api_domain=${API_DOMAIN}")
fi

echo "==> Destroying Caliber AI environment '${ENVIRONMENT}' in project '${PROJECT_ID}' (${REGION})"
echo "==> Remote state: gs://${TF_STATE_BUCKET}/${TF_STATE_PREFIX}"
terraform -chdir="${TF_DIR}" init \
  -input=false \
  -reconfigure \
  -backend-config="bucket=${TF_STATE_BUCKET}" \
  -backend-config="prefix=${TF_STATE_PREFIX}"

terraform -chdir="${TF_DIR}" destroy \
  ${AUTO_APPROVE} \
  "${TF_VARS[@]}"

echo ""
echo "Deprovision complete for environment '${ENVIRONMENT}'."
echo "IMPORTANT (Security): Immediately delete any Vercel DNS A records pointing to the released"
echo "                      static Load Balancer IP (caliber, caliber.backend) to prevent dangling DNS."
echo "Note: GCS state bucket gs://${TF_STATE_BUCKET} is preserved for state history."
