# identity-service Documentation

Welcome to **identity-service**, managed via **SpecOps**—the autonomous Project Management as Code (PMaC) engine.

This documentation follows the 4-quadrant **Diataxis framework**:

- **Tutorials**: Step-by-step onboarding walkthroughs.
- **How-To Guides**: Practical recipes solving everyday operational challenges.
- **Technical Reference**: Authoritative documentation of CLI interfaces and architecture.
- **Explanation**: In-depth design philosophy, domain boundaries, and hard invariants.

---

## Start Here by Use Case

| Goal / Consumer | Guide |
|---|---|
| **Boot the Local Sandbox in 5 Minutes (`scripts/dev.py up`)** | [Local Sandbox in 5 Minutes](tutorials/02-local-sandbox-in-5-minutes.md) |
| **Prototype & Test a New Downstream App Locally (`identity_client.testing`)** | [Test a New System Locally](how-to/sdk/test-new-system-locally.md) |
| **Connect a Web / FastAPI App (or non-Python service)** | [End-to-End Integration Guide](how-to/sdk/integration-guide.md) |
| **Authenticate M2M Workers, Cron Jobs & Scripts** | [M2M & Automation Guide](how-to/authn/m2m-and-automation.md) |
| **Browse All HTTP Endpoints, Headers, Claims & Errors** | [Complete HTTP API Reference](reference/api-endpoints.md) · [`openapi.json`](openapi.json) |
| **Inspect Environment Tiers & Production Promotion** | [Environment Tiers & Promotion](explanation/environment-tiers-and-promotion.md) |
| **Admin Console, Audit Search & Webhook DLQ Replay** | [Admin & DLQ Runbook](how-to/audit/index.md) |
| **Deploy, Roll Back & Operate AWS Infrastructure** | [AWS CDK & Go-Live Runbook](how-to/infra/index.md) |
| **Review & Refresh Pinned Dependencies (`ADR-0020`)** | [Periodic Dependency Review Runbook](how-to/infra/dependency-review.md) |
| **Run Locally & Contribute** | [Getting Started Tutorial](tutorials/01-getting-started.md) |

---

## Interactive 2D Graph Visualizer

Explore our living project dependency graph in real time:

👉 **[Launch Interactive 2D Graph Visualizer](visualizer/)**

---

## Bounded Contexts

### Local Developer Sandbox & Testing Kit (`devkit`)
- [Local Sandbox Tutorial](tutorials/02-local-sandbox-in-5-minutes.md)
- [How-To: Test a New System Locally](how-to/sdk/test-new-system-locally.md)
- [Reference](reference/devkit/index.md)
- [Explanation: Environment Tiers & Promotion](explanation/environment-tiers-and-promotion.md)


### AWS CDK Serverless Infrastructure (`infra`)
- [Tutorials](tutorials/infra/index.md)
- [How-To Guides](how-to/infra/index.md)
- [Reference](reference/infra/index.md)
- [Explanation](explanation/infra/index.md)
- 👉 **[Launch Visualizer for AWS CDK Serverless Infrastructure](visualizer/?focus=infra#tab=canvas&focus=infra)**


### Python & FastAPI Resource-Server SDK (`sdk`)
- [Tutorials](tutorials/sdk/index.md)
- [How-To Guides](how-to/sdk/index.md)
- [Reference](reference/sdk/index.md)
- [Explanation](explanation/sdk/index.md)
- 👉 **[Launch Visualizer for Python & FastAPI Resource-Server SDK](visualizer/?focus=sdk#tab=canvas&focus=sdk)**


### Hosted Auth & Account Portal (auth.stephenmccray.com) (`portal`)
- [Tutorials](tutorials/portal/index.md)
- [How-To Guides](how-to/portal/index.md)
- [Reference](reference/portal/index.md)
- [Explanation](explanation/portal/index.md)
- 👉 **[Launch Visualizer for Hosted Auth & Account Portal (auth.stephenmccray.com)](visualizer/?focus=portal#tab=canvas&focus=portal)**


### Security Events & Audit Trail (`audit`)
- [Tutorials](tutorials/audit/index.md)
- [How-To Guides](how-to/audit/index.md)
- [Reference](reference/audit/index.md)
- [Explanation](explanation/audit/index.md)
- 👉 **[Launch Visualizer for Security Events & Audit Trail](visualizer/?focus=audit#tab=canvas&focus=audit)**


### Tenants & Organization Memberships (`tenants`)
- [Tutorials](tutorials/tenants/index.md)
- [How-To Guides](how-to/tenants/index.md)
- [Reference](reference/tenants/index.md)
- [Explanation](explanation/tenants/index.md)
- 👉 **[Launch Visualizer for Tenants & Organization Memberships](visualizer/?focus=tenants#tab=canvas&focus=tenants)**


### Authorization & RBAC Policies (`authz`)
- [Tutorials](tutorials/authz/index.md)
- [How-To Guides](how-to/authz/index.md)
- [Reference](reference/authz/index.md)
- [Explanation](explanation/authz/index.md)
- 👉 **[Launch Visualizer for Authorization & RBAC Policies](visualizer/?focus=authz#tab=canvas&focus=authz)**


### Authentication, Sessions & Federation (`authn`)
- [Tutorials](tutorials/authn/index.md)
- [How-To Guides](how-to/authn/index.md)
- [Reference](reference/authn/index.md)
- [Explanation](explanation/authn/index.md)
- 👉 **[Launch Visualizer for Authentication, Sessions & Federation](visualizer/?focus=authn#tab=canvas&focus=authn)**


### Identity & User Lifecycle (`identity`)
- [Tutorials](tutorials/identity/index.md)
- [How-To Guides](how-to/identity/index.md)
- [Reference](reference/identity/index.md)
- [Explanation](explanation/identity/index.md)
- 👉 **[Launch Visualizer for Identity & User Lifecycle](visualizer/?focus=identity#tab=canvas&focus=identity)**
