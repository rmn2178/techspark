#!/usr/bin/env bash
# Build and deploy Floodline to Google Cloud Run with Secret Manager integration.
# Usage:
#   GCP_PROJECT_ID=my-project GCP_REGION=asia-south1 ./deploy/cloudrun.sh
set -euo pipefail

PROJECT_ID="${GCP_PROJECT_ID:?Set GCP_PROJECT_ID before deploying}"
REGION="${GCP_REGION:-asia-south1}"
SERVICE_NAME="${CLOUDRUN_SERVICE:-floodline}"
AR_REPO="${AR_REPO:-floodline}"
SECRET_NAME="${GEMINI_SECRET_NAME:-floodline-gemini-api-key}"
IMAGE_TAG="${IMAGE_TAG:-$(git rev-parse --short HEAD 2>/dev/null || echo latest)}"
IMAGE_URI="${REGION}-docker.pkg.dev/${PROJECT_ID}/${AR_REPO}/${SERVICE_NAME}:${IMAGE_TAG}"

echo "==> Building container image via Cloud Build: ${IMAGE_URI}"
gcloud builds submit \
  --project="${PROJECT_ID}" \
  --tag="${IMAGE_URI}" \
  .

echo "==> Deploying ${SERVICE_NAME} to Cloud Run (${REGION})"
gcloud run deploy "${SERVICE_NAME}" \
  --project="${PROJECT_ID}" \
  --region="${REGION}" \
  --image="${IMAGE_URI}" \
  --platform=managed \
  --memory=2Gi \
  --cpu=2 \
  --concurrency=40 \
  --timeout=120s \
  --min-instances=0 \
  --max-instances=4 \
  --port=8080 \
  --allow-unauthenticated \
  --set-env-vars="APP_ENV=production,LOG_LEVEL=INFO,GCP_PROJECT_ID=${PROJECT_ID},GEMINI_MODEL=gemini-2.5-flash,DETECTOR_BACKEND=reference,EDGE_PROFILE=cpu" \
  --set-secrets="GEMINI_API_KEY=${SECRET_NAME}:latest"

SERVICE_URL="$(gcloud run services describe "${SERVICE_NAME}" \
  --project="${PROJECT_ID}" \
  --region="${REGION}" \
  --format='value(status.url)')"

echo "==> Deployed successfully: ${SERVICE_URL}"
echo "==> Health check: curl -fsS ${SERVICE_URL}/healthz"
