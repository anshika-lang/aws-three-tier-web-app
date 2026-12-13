# Three-Tier Web Application on AWS

A production-ready, high-availability **Three-Tier Web Application** built exclusively on **Amazon Web Services (AWS)** using modular **AWS CloudFormation** templates, **Amazon Linux 2023 EC2 Auto Scaling**, **Dual Application Load Balancers**, **AWS Secrets Manager**, **AWS Systems Manager (SSM)**, and **Amazon RDS (PostgreSQL 16)**.

---

## Architecture Overview

```text
                                  Internet Users
                                        |
                                   HTTP :80
                                        v
                     +-------------------------------------+
                     |   External ALB (Internet-Facing)    |
                     |   [External-ALB-SG: 80,443 <- 0/0]  |
                     +------------------+------------------+
                                        |
           +----------------------------+----------------------------+
           | AZ-a (Public-Subnet-1)                                  | AZ-b (Public-Subnet-2)
           | 10.0.1.0/24  |  NAT Gateway + EIP                       | 10.0.2.0/24
           v                                                         v
+-------------------------------------------------------------------------------+
|                         Custom VPC (10.0.0.0/16)                              |
|                                                                               |
|  TIER 1: Presentation / Web Tier (Auto Scaling Group: min 2, max 4)           |
|  [Private-App-Subnet-1: 10.0.11.0/24]   [Private-App-Subnet-2: 10.0.12.0/24]  |
|  +-------------------------------+     +-------------------------------+      |
|  |  EC2 (t3.micro) - Nginx :80   |     |  EC2 (t3.micro) - Nginx :80   |      |
|  |  [Web-Tier-SG <- Ext-ALB-SG]  |     |  [Web-Tier-SG <- Ext-ALB-SG]  |      |
|  +---------------+---------------+     +---------------+---------------+      |
|                  |  /api/* -> http://<Internal-ALB>:8080 |                      |
|                  +------------------+-------------------+                      |
|                                     v                                         |
|                  +-------------------------------------+                      |
|                  |       Internal ALB (Private)        |                      |
|                  |   [Internal-ALB-SG: 8080 <- Web-SG] |                      |
|                  +------------------+------------------+                      |
|                                     |                                         |
|  TIER 2: Application / Logic Tier (Auto Scaling Group: min 2, max 4)          |
|                  +------------------+------------------+                      |
|                  v                                     v                      |
|  +-------------------------------+     +-------------------------------+      |
|  | EC2 (t3.micro) - Flask :5000  |     | EC2 (t3.micro) - Flask :5000  |      |
|  | [App-Tier-SG <- Int-ALB-SG]   |     | [App-Tier-SG <- Int-ALB-SG]   |      |
|  +---------------+---------------+     +---------------+---------------+      |
|                  |  Secrets Manager (IAM Role)         |                      |
|                  +------------------+------------------+                      |
|                                     | PostgreSQL :5432                        |
|                                     v                                         |
|  TIER 3: Data Tier (Isolated Subnets - No Internet Route)                     |
|  [Private-DB-Subnet-1: 10.0.21.0/24]    [Private-DB-Subnet-2: 10.0.22.0/24]   |
|                  +-------------------------------------+                      |
|                  |  Amazon RDS PostgreSQL 16 (Private) |                      |
|                  |  [DB-Tier-SG: 5432 <- App-Tier-SG]  |                      |
|                  +-------------------------------------+                      |
+-------------------------------------------------------------------------------+
```

---

## Project Structure

```text
.
├── infrastructure/
│   ├── 01-network.yaml       # VPC (10.0.0.0/16), 6 Subnets (2 AZs), IGW, NAT GW, Route Tables
│   ├── 02-security.yaml      # Least-privilege SG chaining & EC2 IAM Instance Profile
│   ├── 03-database.yaml      # Private RDS PostgreSQL 16, DB Subnet Group, Secrets Manager
│   ├── 04-compute-alb.yaml   # External & Internal ALBs, Launch Templates, Web & App ASGs
│   └── deploy.sh             # Sequential AWS CLI deployment script
├── frontend/
│   ├── index.html            # Responsive SPA dashboard + ALB telemetry panel
│   ├── styles.css            # Modern dark UI styling
│   └── app.js                # CRUD client + live 6x ALB load-balancing probe
├── backend/
│   ├── app.py                # Flask REST API (/api/health, /api/items CRUD)
│   ├── db.py                 # Threaded psycopg2 pool + AWS Secrets Manager loader
│   ├── metadata.py           # IMDSv2 EC2 instance ID, private IP & AZ reader
│   ├── init_db.py            # Idempotent RDS schema & seed runner with advisory lock
│   └── requirements.txt      # Python dependencies
├── database/
│   └── schema.sql            # PostgreSQL schema & initial seed records
└── README.md
```

---

## Prerequisites

- **AWS CLI v2** configured with permissions for VPC, EC2, ELBv2, Auto Scaling, RDS, IAM, Secrets Manager, S3, SSM, and CloudFormation (`aws configure`).
- **Bash** shell (Linux, macOS, WSL, or Git Bash on Windows) to run `infrastructure/deploy.sh`.

---

## Step-by-Step Deployment

### 1. Make the deployment script executable and run it

```bash
chmod +x infrastructure/deploy.sh
./infrastructure/deploy.sh
```

Optional environment overrides:

```bash
AWS_REGION=us-east-1 ENV_NAME=three-tier-app ./infrastructure/deploy.sh
```

The script automatically:
1. Creates a private S3 artifacts bucket (`<env>-artifacts-<account>-<region>`) and syncs `frontend/`, `backend/`, and `database/`.
2. Deploys `01-network.yaml` -> `three-tier-app-network`.
3. Deploys `02-security.yaml` -> `three-tier-app-security`.
4. Deploys `03-database.yaml` -> `three-tier-app-database` (RDS takes ~5–8 minutes on first creation).
5. Deploys `04-compute-alb.yaml` -> `three-tier-app-compute-alb`.
6. Prints the final **External ALB URL**, **Internal ALB DNS**, and **RDS Endpoint**.

> **Note:** After CloudFormation finishes, wait ~2–3 minutes for the Auto Scaling EC2 instances to finish installing packages, initializing `database/schema.sql` against RDS, and passing ALB health checks.

---

## Verification Commands

Set your External ALB URL from the `deploy.sh` output:

```bash
ALB_URL=$(aws cloudformation describe-stacks \
  --stack-name three-tier-app-compute-alb \
  --query "Stacks[0].Outputs[?OutputKey=='ExternalALBUrl'].OutputValue" \
  --output text)
echo "Application URL: $ALB_URL"
```

### 1. Verify Web Tier & App Tier Health

```bash
# Tier 1 (Web Tier Nginx health)
curl -i "${ALB_URL}/healthz"

# Tier 1 -> Internal ALB -> Tier 2 (App Tier API + RDS connectivity + AZ/IP metadata)
curl -s "${ALB_URL}/api/health"
```

### 2. Verify Multi-AZ Load Balancing

Run repeated requests against both tiers to observe responses rotating across `AZ-a` and `AZ-b`:

```bash
for i in {1..6}; do
  echo "--- Request $i ---"
  curl -s "${ALB_URL}/web-instance.json"
  curl -s "${ALB_URL}/api/health"
done
```

You can also open `${ALB_URL}` in a browser and click **Probe Load Balancers (6x)** to inspect the live AZ and Private IP distribution across both the External ALB and Internal ALB.

### 3. Verify CRUD Persistence in Amazon RDS

```bash
# List seeded records from PostgreSQL
curl -s "${ALB_URL}/api/items"

# Create a new record
curl -s -X POST "${ALB_URL}/api/items" \
  -H "Content-Type: application/json" \
  -d '{"title":"Verify Multi-AZ Failover","description":"Tested via CLI","category":"Operations","priority":"high","status":"in_progress","quantity":2}'

# Confirm the new record persists across subsequent requests
curl -s "${ALB_URL}/api/items"
```

### 4. Inspect Target Group Health & Auto Scaling Instances

```bash
# Check Web Tier and App Tier ASG instances
aws autoscaling describe-auto-scaling-groups \
  --auto-scaling-group-names three-tier-app-Web-Tier-ASG three-tier-app-App-Tier-ASG \
  --query "AutoScalingGroups[].{ASG:AutoScalingGroupName,Instances:Instances[].{Id:InstanceId,AZ:AvailabilityZone,Health:HealthStatus,State:LifecycleState}}" \
  --output table
```

### 5. Optional: Connect via AWS SSM Session Manager (No Bastion / No SSH Keys)

```bash
# Replace <instance-id> with an instance ID from the ASG output above
aws ssm start-session --target <instance-id>
```

---

## Teardown (Clean Up All AWS Resources)

Delete the CloudFormation stacks in reverse dependency order (`compute-alb` -> `database` -> `security` -> `network`) and remove the S3 artifacts bucket to avoid ongoing AWS charges.

Single teardown command (deletes all 4 stacks cleanly in sequence and removes the S3 artifacts bucket):

```bash
ENV_NAME=three-tier-app AWS_REGION=$(aws configure get region || echo us-east-1) ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text) && \
aws cloudformation delete-stack --region "$AWS_REGION" --stack-name "${ENV_NAME}-compute-alb" && \
aws cloudformation wait stack-delete-complete --region "$AWS_REGION" --stack-name "${ENV_NAME}-compute-alb" && \
aws cloudformation delete-stack --region "$AWS_REGION" --stack-name "${ENV_NAME}-database" && \
aws cloudformation wait stack-delete-complete --region "$AWS_REGION" --stack-name "${ENV_NAME}-database" && \
aws cloudformation delete-stack --region "$AWS_REGION" --stack-name "${ENV_NAME}-security" && \
aws cloudformation wait stack-delete-complete --region "$AWS_REGION" --stack-name "${ENV_NAME}-security" && \
aws cloudformation delete-stack --region "$AWS_REGION" --stack-name "${ENV_NAME}-network" && \
aws cloudformation wait stack-delete-complete --region "$AWS_REGION" --stack-name "${ENV_NAME}-network" && \
aws s3 rb "s3://${ENV_NAME}-artifacts-${ACCOUNT_ID}-${AWS_REGION}" --force --region "$AWS_REGION"
```

To delete an individual stack manually with the native command:

```bash
aws cloudformation delete-stack --stack-name three-tier-app-compute-alb
```
