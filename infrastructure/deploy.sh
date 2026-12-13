#!/usr/bin/env bash
set -euo pipefail

# =============================================================================
# Three-Tier AWS Web Application - Sequential CloudFormation Deployment Script
# Sequence: S3 Artifacts Sync -> Network -> Security -> Database -> Compute/ALB
# =============================================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

ENV_NAME="${ENV_NAME:-three-tier-app}"
AWS_REGION="${AWS_REGION:-$(aws configure get region 2>/dev/null || echo us-east-1)}"
INSTANCE_TYPE="${INSTANCE_TYPE:-t3.micro}"
DB_INSTANCE_CLASS="${DB_INSTANCE_CLASS:-db.t3.micro}"
APP_VERSION="${APP_VERSION:-$(date -u +%Y%m%d%H%M%S)}"

NETWORK_STACK="${ENV_NAME}-network"
SECURITY_STACK="${ENV_NAME}-security"
DATABASE_STACK="${ENV_NAME}-database"
COMPUTE_STACK="${ENV_NAME}-compute-alb"

echo "==================================================================="
echo " AWS Three-Tier Web Application Deployment"
echo " Environment : ${ENV_NAME}"
echo " Region      : ${AWS_REGION}"
echo " App Version : ${APP_VERSION}"
echo "==================================================================="

echo "[0/5] Verifying AWS CLI identity..."
ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)"
ARTIFACTS_BUCKET="${ARTIFACTS_BUCKET:-${ENV_NAME}-artifacts-${ACCOUNT_ID}-${AWS_REGION}}"
echo "      AWS Account      : ${ACCOUNT_ID}"
echo "      Artifacts Bucket : s3://${ARTIFACTS_BUCKET}"

if ! aws s3api head-bucket --bucket "${ARTIFACTS_BUCKET}" --region "${AWS_REGION}" 2>/dev/null; then
  echo "      Creating S3 artifacts bucket..."
  if [ "${AWS_REGION}" = "us-east-1" ]; then
    aws s3api create-bucket \
      --bucket "${ARTIFACTS_BUCKET}" \
      --region "${AWS_REGION}" >/dev/null
  else
    aws s3api create-bucket \
      --bucket "${ARTIFACTS_BUCKET}" \
      --region "${AWS_REGION}" \
      --create-bucket-configuration "LocationConstraint=${AWS_REGION}" >/dev/null
  fi
  aws s3api put-public-access-block \
    --bucket "${ARTIFACTS_BUCKET}" \
    --public-access-block-configuration \
    "BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true"
fi

echo "      Syncing frontend/, backend/, and database/ to S3..."
aws s3 sync "${ROOT_DIR}/frontend" "s3://${ARTIFACTS_BUCKET}/frontend" --delete --region "${AWS_REGION}"
aws s3 sync "${ROOT_DIR}/backend" "s3://${ARTIFACTS_BUCKET}/backend" --delete --exclude "__pycache__/*" --exclude "*.pyc" --region "${AWS_REGION}"
aws s3 sync "${ROOT_DIR}/database" "s3://${ARTIFACTS_BUCKET}/database" --delete --region "${AWS_REGION}"

echo "[1/5] Deploying Network stack (${NETWORK_STACK})..."
aws cloudformation deploy \
  --region "${AWS_REGION}" \
  --stack-name "${NETWORK_STACK}" \
  --template-file "${SCRIPT_DIR}/01-network.yaml" \
  --parameter-overrides \
    "EnvironmentName=${ENV_NAME}" \
  --no-fail-on-empty-changeset

echo "[2/5] Deploying Security & IAM stack (${SECURITY_STACK})..."
aws cloudformation deploy \
  --region "${AWS_REGION}" \
  --stack-name "${SECURITY_STACK}" \
  --template-file "${SCRIPT_DIR}/02-security.yaml" \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides \
    "EnvironmentName=${ENV_NAME}" \
    "ArtifactsBucketName=${ARTIFACTS_BUCKET}" \
  --no-fail-on-empty-changeset

echo "[3/5] Deploying Amazon RDS & Secrets Manager stack (${DATABASE_STACK})..."
aws cloudformation deploy \
  --region "${AWS_REGION}" \
  --stack-name "${DATABASE_STACK}" \
  --template-file "${SCRIPT_DIR}/03-database.yaml" \
  --parameter-overrides \
    "EnvironmentName=${ENV_NAME}" \
    "DBInstanceClass=${DB_INSTANCE_CLASS}" \
  --no-fail-on-empty-changeset

echo "[4/5] Deploying Compute & Dual ALB stack (${COMPUTE_STACK})..."
aws cloudformation deploy \
  --region "${AWS_REGION}" \
  --stack-name "${COMPUTE_STACK}" \
  --template-file "${SCRIPT_DIR}/04-compute-alb.yaml" \
  --parameter-overrides \
    "EnvironmentName=${ENV_NAME}" \
    "ArtifactsBucketName=${ARTIFACTS_BUCKET}" \
    "AppVersion=${APP_VERSION}" \
    "InstanceType=${INSTANCE_TYPE}" \
  --no-fail-on-empty-changeset

echo "[5/5] Fetching deployment outputs..."
EXTERNAL_ALB_URL="$(aws cloudformation describe-stacks \
  --region "${AWS_REGION}" \
  --stack-name "${COMPUTE_STACK}" \
  --query "Stacks[0].Outputs[?OutputKey=='ExternalALBUrl'].OutputValue" \
  --output text)"

INTERNAL_ALB_DNS="$(aws cloudformation describe-stacks \
  --region "${AWS_REGION}" \
  --stack-name "${COMPUTE_STACK}" \
  --query "Stacks[0].Outputs[?OutputKey=='InternalALBDNS'].OutputValue" \
  --output text)"

DB_ENDPOINT="$(aws cloudformation describe-stacks \
  --region "${AWS_REGION}" \
  --stack-name "${DATABASE_STACK}" \
  --query "Stacks[0].Outputs[?OutputKey=='DBEndpoint'].OutputValue" \
  --output text)"

echo ""
echo "==================================================================="
echo " Deployment Complete!"
echo " External ALB URL : ${EXTERNAL_ALB_URL}"
echo " Internal ALB DNS : ${INTERNAL_ALB_DNS}"
echo " RDS Endpoint     : ${DB_ENDPOINT}"
echo " Artifacts Bucket : s3://${ARTIFACTS_BUCKET}"
echo ""
echo " Note: EC2 Auto Scaling instances may take 2-3 minutes to finish"
echo "       bootstrapping and pass ALB target group health checks."
echo "==================================================================="
