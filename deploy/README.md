# Deploying Floodline to Google Cloud Run

Floodline deploys directly from source using **Google Cloud Run Buildpacks** (`Procfile` + `requirements.txt`), serving both the FastAPI API and the same-origin static frontend from a single stateless service. Run results are keyed by content hash so any Cloud Run instance can serve any request without shared local disk.

## Prerequisites

- Google Cloud CLI (`gcloud`) authenticated with a project that has **billing enabled** (Cloud Run and Cloud Build require an active billing account; Cloud Run offers a generous monthly free tier, and `min-instances=0` avoids idle compute charges).
- Enabled APIs:

```bash
gcloud services enable \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  secretmanager.googleapis.com
```

Cloud Run `--source .` automatically invokes Google Cloud Buildpacks, detects Python from `requirements.txt`, and uses the `web` entrypoint declared in `Procfile`:

```text
web: uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-8080}
```

## IAM & Secret Manager Setup

Never commit API keys or bake them into build artifacts. Store `GEMINI_API_KEY` in Google Cloud Secret Manager and grant the Cloud Run runtime service account least-privilege access (`roles/secretmanager.secretAccessor`).

1. Create the secret (pipe from stdin to avoid shell history):

```bash
printf '%s' "${GEMINI_API_KEY}" | gcloud secrets create floodline-gemini-api-key \
  --project="${GCP_PROJECT_ID}" \
  --replication-policy="automatic" \
  --data-file=-
```

2. Create a dedicated runtime service account (or use the default compute service account) and grant `roles/secretmanager.secretAccessor`:

```bash
gcloud iam service-accounts create floodline-runner \
  --project="${GCP_PROJECT_ID}" \
  --display-name="Floodline Cloud Run Runtime"

gcloud secrets add-iam-policy-binding floodline-gemini-api-key \
  --project="${GCP_PROJECT_ID}" \
  --member="serviceAccount:floodline-runner@${GCP_PROJECT_ID}.iam.gserviceaccount.com" \
  --role="roles/secretmanager.secretAccessor"
```

> **Degraded mode without a Gemini key:** If `GEMINI_API_KEY` is omitted or the secret is unavailable, Floodline still starts and runs end-to-end using deterministic geometry, flood analysis, spatial routing, and clearly labelled template rationales.

## Build & Deploy from Source

Run the scripted source deployment (or `make deploy`), which executes `gcloud run deploy --source .` with Secret Manager flags and Cloud Run resource limits:

```bash
export GCP_PROJECT_ID="your-gcp-project-id"
export GCP_REGION="asia-south1"
bash deploy/cloudrun.sh
```

Alternatively, apply the declarative Knative specification (`deploy/service.yaml`) after substituting `PROJECT_ID` and the source-built image URI:

```bash
gcloud run services replace deploy/service.yaml \
  --project="${GCP_PROJECT_ID}" \
  --region="${GCP_REGION}"
```

## Verify Deployment

```bash
SERVICE_URL="$(gcloud run services describe floodline --region="${GCP_REGION}" --format='value(status.url)')"
curl -fsS "${SERVICE_URL}/healthz"
curl -fsSI "${SERVICE_URL}/"
```

Confirm that `/` loads signed-out without authentication and returns the security headers documented in `SECURITY.md`.

## Rollback

List recent revisions and shift 100% of traffic back to a known-good revision:

```bash
gcloud run revisions list \
  --service=floodline \
  --project="${GCP_PROJECT_ID}" \
  --region="${GCP_REGION}"

gcloud run services update-traffic floodline \
  --project="${GCP_PROJECT_ID}" \
  --region="${GCP_REGION}" \
  --to-revisions="REVISION_NAME=100"
```
