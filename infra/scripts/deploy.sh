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

# Prefer environment tfvars defaults over active gcloud config so switching gcloud projects
# locally cannot accidentally deploy `hackathon` into an unintended GCP project.
if [[ -n "${PROJECT_ID:-}" && -n "${TFVARS_PROJECT_ID}" && "${PROJECT_ID}" != "${TFVARS_PROJECT_ID}" ]]; then
  echo "ERROR: PROJECT_ID=${PROJECT_ID} conflicts with project_id=${TFVARS_PROJECT_ID} in ${ENV_TFVARS}." >&2
  echo "       Use a separate ENVIRONMENT (e.g. ENVIRONMENT=dev PROJECT_ID=${PROJECT_ID}) to deploy elsewhere." >&2
  exit 1
fi

PROJECT_ID="${PROJECT_ID:-${TFVARS_PROJECT_ID:-$(gcloud config get-value project 2>/dev/null || true)}}"
REGION="${REGION:-${TFVARS_REGION:-asia-south1}}"
ZONE="${ZONE:-${TFVARS_ZONE:-${REGION}-a}}"
NAME_PREFIX="${NAME_PREFIX:-${TFVARS_NAME_PREFIX:-caliber}}"
TF_STATE_BUCKET="${TF_STATE_BUCKET:-caliber-ai-tfstate-${PROJECT_ID}}"
TF_STATE_PREFIX="${TF_STATE_PREFIX:-caliber-ai/${ENVIRONMENT}}"
SKIP_BUILD="${SKIP_BUILD:-false}"
SKIP_MIGRATE="${SKIP_MIGRATE:-false}"

if [[ -z "${PROJECT_ID}" ]]; then
  echo "ERROR: PROJECT_ID is required (set PROJECT_ID=... or run 'gcloud config set project <id>')." >&2
  exit 1
fi

if [[ "${SKIP_BUILD}" == "true" ]]; then
  if [[ -z "${IMAGE_TAG:-}" ]]; then
    echo "ERROR: IMAGE_TAG must be explicitly set when SKIP_BUILD=true to avoid deploying an unbuilt tag." >&2
    echo "       Example: IMAGE_TAG=<existing-tag> SKIP_BUILD=true ./infra/scripts/deploy.sh" >&2
    exit 1
  fi
else
  IMAGE_TAG="${IMAGE_TAG:-$(git -C "${ROOT_DIR}" rev-parse --short HEAD 2>/dev/null || echo manual)-$(date -u +%Y%m%d%H%M%S)}"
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
  -var="image_tag=${IMAGE_TAG}"
)

if [[ -n "${WEB_DOMAIN+x}" ]]; then
  TF_VARS+=(-var="web_domain=${WEB_DOMAIN}")
fi
if [[ -n "${API_DOMAIN+x}" ]]; then
  TF_VARS+=(-var="api_domain=${API_DOMAIN}")
fi

echo "==> [1/8] Ensuring GCS remote Terraform state bucket (gs://${TF_STATE_BUCKET})"
if ! gcloud storage buckets describe "gs://${TF_STATE_BUCKET}" --project="${PROJECT_ID}" >/dev/null 2>&1; then
  gcloud storage buckets create "gs://${TF_STATE_BUCKET}" \
    --project="${PROJECT_ID}" \
    --location="${REGION}" \
    --uniform-bucket-level-access \
    --public-access-prevention
  gcloud storage buckets update "gs://${TF_STATE_BUCKET}" --versioning
fi

echo "==> [2/8] Initializing Terraform (${PROJECT_ID} / ${REGION} / env=${ENVIRONMENT} / state=gs://${TF_STATE_BUCKET}/${TF_STATE_PREFIX})"
terraform -chdir="${TF_DIR}" init \
  -input=false \
  -reconfigure \
  -backend-config="bucket=${TF_STATE_BUCKET}" \
  -backend-config="prefix=${TF_STATE_PREFIX}"

# Fail closed on state reads: never swallow errors from `terraform state list`, and never run
# `deploy_services=false` once any live service exists in state.
STATE_LIST="$(terraform -chdir="${TF_DIR}" state list)"

HAS_LIVE_SERVICES=false
if grep -Eq '^(google_cloud_run_v2_service\.|google_compute_instance\.|google_compute_global_forwarding_rule\.)' <<< "${STATE_LIST}"; then
  HAS_LIVE_SERVICES=true
fi

FOUNDATION_READY=true
MISSING_SECRET_SHELLS=()
for res in \
  google_artifact_registry_repository.repo \
  google_secret_manager_secret.sarvam_api_key \
  google_secret_manager_secret.firecrawl_api_key \
  google_secret_manager_secret.livekit_url \
  google_secret_manager_secret.livekit_api_key \
  google_secret_manager_secret.livekit_api_secret; do
  if ! grep -Fxq "${res}" <<< "${STATE_LIST}"; then
    FOUNDATION_READY=false
    if [[ "${res}" == google_secret_manager_secret.* ]]; then
      MISSING_SECRET_SHELLS+=(-target="${res}")
    fi
  fi
done

if [[ "${HAS_LIVE_SERVICES}" == "true" ]]; then
  if (( ${#MISSING_SECRET_SHELLS[@]} > 0 )); then
    echo "==> [3/8] Live services detected; creating missing external secret shell(s) without touching running services"
    terraform -chdir="${TF_DIR}" apply -input=false -auto-approve "${TF_VARS[@]}" "${MISSING_SECRET_SHELLS[@]}"
  else
    echo "==> [3/8] Live services detected in state (zero-downtime update path)"
  fi
elif [[ "${FOUNDATION_READY}" == "false" ]]; then
  echo "==> [3/8] Bootstrapping foundation resources (APIs, Artifact Registry, Cloud SQL, Redis, GCS, Secret Manager, IAM)"
  terraform -chdir="${TF_DIR}" apply -input=false -auto-approve "${TF_VARS[@]}" -var="deploy_services=false"
else
  echo "==> [3/8] Foundation resources already bootstrapped"
fi

AR_REPO="$(terraform -chdir="${TF_DIR}" output -raw artifact_registry_url)"

# Resolve target API_URL before building apps/web so NEXT_PUBLIC_API_URL always matches
# the target custom domain on the first build (even before Terraform outputs update).
RESOLVED_API_DOMAIN=""
if [[ -n "${API_DOMAIN+x}" ]]; then
  RESOLVED_API_DOMAIN="${API_DOMAIN}"
elif [[ -f "${ENV_TFVARS}" ]]; then
  RESOLVED_API_DOMAIN="$(read_tfvar "api_domain" "${ENV_TFVARS}")"
fi

if [[ -n "${RESOLVED_API_DOMAIN}" ]]; then
  API_URL="https://${RESOLVED_API_DOMAIN}"
else
  API_URL="$(terraform -chdir="${TF_DIR}" output -raw api_run_url 2>/dev/null || terraform -chdir="${TF_DIR}" output -raw api_url)"
fi

echo "==> [4/8] Checking external provider secrets in Secret Manager"
MISSING_SECRETS=()
for key in sarvam-api-key firecrawl-api-key livekit-url livekit-api-key livekit-api-secret; do
  secret_id="${NAME_PREFIX}-${ENVIRONMENT}-${key}"
  enabled_version="$(gcloud secrets versions list "${secret_id}" \
    --project="${PROJECT_ID}" \
    --filter="state=ENABLED" \
    --limit=1 \
    --format="value(name)" 2>/dev/null || true)"
  if [[ -z "${enabled_version}" ]]; then
    MISSING_SECRETS+=("${secret_id}")
  fi
done

if (( ${#MISSING_SECRETS[@]} > 0 )); then
  echo "ERROR: The following Secret Manager secrets have no enabled version yet:" >&2
  for s in "${MISSING_SECRETS[@]}"; do
    echo "  - ${s}" >&2
  done
  echo "" >&2
  echo "Populate them with:" >&2
  echo "  printf '%s' \"\$SARVAM_API_KEY\"     | gcloud secrets versions add ${NAME_PREFIX}-${ENVIRONMENT}-sarvam-api-key     --project=${PROJECT_ID} --data-file=-" >&2
  echo "  printf '%s' \"\$FIRECRAWL_API_KEY\"  | gcloud secrets versions add ${NAME_PREFIX}-${ENVIRONMENT}-firecrawl-api-key  --project=${PROJECT_ID} --data-file=-" >&2
  echo "  printf '%s' \"\$LIVEKIT_URL\"        | gcloud secrets versions add ${NAME_PREFIX}-${ENVIRONMENT}-livekit-url        --project=${PROJECT_ID} --data-file=-" >&2
  echo "  printf '%s' \"\$LIVEKIT_API_KEY\"    | gcloud secrets versions add ${NAME_PREFIX}-${ENVIRONMENT}-livekit-api-key    --project=${PROJECT_ID} --data-file=-" >&2
  echo "  printf '%s' \"\$LIVEKIT_API_SECRET\" | gcloud secrets versions add ${NAME_PREFIX}-${ENVIRONMENT}-livekit-api-secret --project=${PROJECT_ID} --data-file=-" >&2
  exit 1
fi

if [[ "${SKIP_BUILD}" != "true" ]]; then
  echo "==> [5/8] Building and pushing linux/amd64 images via Cloud Build (tag=${IMAGE_TAG}, api=${API_URL})"
  gcloud builds submit "${ROOT_DIR}" \
    --project="${PROJECT_ID}" \
    --region="${REGION}" \
    --config="${ROOT_DIR}/infra/cloudbuild/build-images.yaml" \
    --substitutions="_AR_REPO=${AR_REPO},_IMAGE_TAG=${IMAGE_TAG},_API_URL=${API_URL}"
else
  echo "==> [5/8] Skipping image build (SKIP_BUILD=true, image_tag=${IMAGE_TAG})"
fi

if [[ "${SKIP_MIGRATE}" != "true" ]]; then
  echo "==> [6/8] Updating and executing database migration jobs before rolling out services"
  terraform -chdir="${TF_DIR}" apply -input=false -auto-approve "${TF_VARS[@]}" -var="deploy_services=true" \
    -target='google_cloud_run_v2_job.migrate_auth[0]' \
    -target='google_cloud_run_v2_job.migrate_api[0]'

  MIGRATE_AUTH_JOB="${NAME_PREFIX}-${ENVIRONMENT}-migrate-auth"
  MIGRATE_API_JOB="${NAME_PREFIX}-${ENVIRONMENT}-migrate-api"

  gcloud run jobs execute "${MIGRATE_AUTH_JOB}" --project="${PROJECT_ID}" --region="${REGION}" --wait
  gcloud run jobs execute "${MIGRATE_API_JOB}" --project="${PROJECT_ID}" --region="${REGION}" --wait
else
  echo "==> [6/8] Skipping database migrations (SKIP_MIGRATE=true)"
fi

echo "==> [7/8] Deploying Cloud Run services, Load Balancer, worker pool, and LiveKit agent VM"
terraform -chdir="${TF_DIR}" apply -input=false -auto-approve "${TF_VARS[@]}" -var="deploy_services=true"

WEB_URL="$(terraform -chdir="${TF_DIR}" output -raw web_url)"
API_URL="$(terraform -chdir="${TF_DIR}" output -raw api_url)"
WEB_RUN_URL="$(terraform -chdir="${TF_DIR}" output -raw web_run_url)"
API_RUN_URL="$(terraform -chdir="${TF_DIR}" output -raw api_run_url)"
LB_IP="$(terraform -chdir="${TF_DIR}" output -raw custom_domains_lb_ip 2>/dev/null || true)"
CERT_NAMES="$(terraform -chdir="${TF_DIR}" output -json custom_domains_ssl_cert_names 2>/dev/null | tr '[],' '   ' | tr -d '"' || true)"

echo "==> [8/8] Verifying SSL certificates and live health endpoints"
ALL_CERTS_ACTIVE=true
for cert in ${CERT_NAMES}; do
  cert_status="$(gcloud compute ssl-certificates describe "${cert}" \
    --global \
    --project="${PROJECT_ID}" \
    --format="value(managed.status)" 2>/dev/null || echo "UNKNOWN")"
  echo "  SSL cert ${cert}: ${cert_status}"
  if [[ "${cert_status}" != "ACTIVE" ]]; then
    ALL_CERTS_ACTIVE=false
  fi
done

if [[ "${ALL_CERTS_ACTIVE}" == "true" ]]; then
  health_body="$(curl -fsS --max-time 10 "${API_URL}/health" 2>/dev/null || true)"
  if [[ -n "${health_body}" ]]; then
    echo "  Live API /health: ${health_body}"
  else
    echo "  WARNING: ${API_URL}/health did not respond yet." >&2
  fi
  web_code="$(curl -sS --max-time 10 -o /dev/null -w '%{http_code}' "${WEB_URL}/" 2>/dev/null || echo "000")"
  echo "  Live Web /: HTTP ${web_code}"
else
  echo "  NOTE: One or more Google-managed SSL certificates are still PROVISIONING."
  echo "        Ensure DNS A records point to ${LB_IP} and wait for status=ACTIVE (typically 15-60 min)."
fi

echo ""
echo "Deployment complete!"
echo "  Image Tag:    ${IMAGE_TAG}"
echo "  Web App:      ${WEB_URL} (Cloud Run: ${WEB_RUN_URL})"
echo "  FastAPI API:  ${API_URL} (Cloud Run: ${API_RUN_URL})"
echo "  Health Check: ${API_URL}/health"
if [[ -n "${LB_IP}" && "${LB_IP}" != "null" ]]; then
  echo "  LB Static IP: ${LB_IP} (point custom domain A records here)"
fi
echo "  Worker Pool:  $(terraform -chdir="${TF_DIR}" output -raw worker_pool_name) (${REGION})"
echo "  Uploads GCS:  gs://$(terraform -chdir="${TF_DIR}" output -raw uploads_bucket_name)"
echo "  Redis Queue:  $(terraform -chdir="${TF_DIR}" output -raw redis_instance_name) (${REGION})"
echo "  Agent VM:     $(terraform -chdir="${TF_DIR}" output -raw agent_vm_name) (${ZONE})"
echo "  TF State:     gs://${TF_STATE_BUCKET}/${TF_STATE_PREFIX}/default.tfstate"
