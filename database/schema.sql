-- =============================================================================
-- Three-Tier AWS Web Application - PostgreSQL Schema & Seed Script
-- Target Engine: Amazon RDS PostgreSQL 16
-- Idempotent: Safe to execute repeatedly during instance bootstrap
-- =============================================================================

CREATE TABLE IF NOT EXISTS items (
    id          SERIAL PRIMARY KEY,
    title       VARCHAR(200) NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    category    VARCHAR(80) NOT NULL DEFAULT 'General',
    status      VARCHAR(30) NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'in_progress', 'completed')),
    priority    VARCHAR(20) NOT NULL DEFAULT 'medium'
                CHECK (priority IN ('low', 'medium', 'high')),
    quantity    INTEGER NOT NULL DEFAULT 1
                CHECK (quantity >= 0),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_items_status ON items (status);
CREATE INDEX IF NOT EXISTS idx_items_category ON items (category);
CREATE INDEX IF NOT EXISTS idx_items_created_at ON items (created_at DESC);

-- Seed initial inventory & task records only if the table is empty
INSERT INTO items (title, description, category, status, priority, quantity)
SELECT title, description, category, status, priority, quantity
FROM (
    VALUES
        (
            'Provision Multi-AZ VPC Subnets',
            'Configure public, private application, and isolated database subnets across two Availability Zones.',
            'Networking',
            'completed',
            'high',
            6
        ),
        (
            'Configure Least-Privilege Security Groups',
            'Chain External ALB -> Web Tier -> Internal ALB -> App Tier -> RDS DB Tier using Security Group IDs.',
            'Security',
            'completed',
            'high',
            5
        ),
        (
            'Verify Auto Scaling Group Policies',
            'Run load testing against the External ALB to confirm target tracking scales EC2 instances from 2 to 4.',
            'Compute',
            'in_progress',
            'medium',
            2
        ),
        (
            'Audit Secrets Manager Rotation',
            'Confirm App Tier EC2 instances retrieve RDS PostgreSQL credentials securely via IAM Instance Profile.',
            'Database',
            'pending',
            'high',
            1
        ),
        (
            'Review CloudWatch ALB Access Metrics',
            'Inspect 5XX error rates, target response time, and healthy host counts across both AZs.',
            'Operations',
            'pending',
            'low',
            4
        )
) AS seed(title, description, category, status, priority, quantity)
WHERE NOT EXISTS (SELECT 1 FROM items);
