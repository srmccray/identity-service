# Getting Started with `identity-service`

Set up `identity-service` locally, run the API and Hosted Portal (`auth.stephenmccray.com` equivalent), install parity git hooks, and verify all invariants.

## Prerequisites
- **Python 3.13+**
- **[`uv`](https://docs.astral.sh/uv/)** (workspace & lockfile package manager)
- **Node.js 22+** (Portal SPA and AWS CDK tests)
- **Git**

## Step 1: Install Locked Dependencies & Git Hooks
```bash
uv sync --locked
bash scripts/install_hooks.sh
```

## Step 2: Start the Local Sandbox (Recommended)
Run one command to start a local PostgreSQL 16 container, persist dev signing keys, run migrations, and seed `config/dev-seed.json`:

```bash
uv run python scripts/dev.py up
```

(Pass `--db sqlite` if Docker is unavailable.) For manual uvicorn startup against `.local_dev.db`:

```bash
uv run alembic upgrade head
uv run uvicorn composition.app:app --app-dir src --reload
```

- Hosted Portal: `http://127.0.0.1:8000` (`/login`, `/register`, `/account`, `/workspaces`, `/mfa-challenge`, `/admin`)
- Interactive OpenAPI docs: `http://127.0.0.1:8000/docs`
- Readiness probe: `http://127.0.0.1:8000/healthz?check_db=true`

## Step 4: Verify Quality & Supply-Chain Gates
```bash
uv run spec-ops health --security
uv run python scripts/ci_invariants.py --file-limits --numbering --registries --links --supply-chain
uv run ruff check src tests scripts packages alembic examples
uv run mypy src packages/identity-client/src scripts
uv run pytest --ignore=tests/e2e
node --test portal/tests/*.test.mjs infra/tests/stack.test.mjs
```

## Next Steps
- Integrate a downstream FastAPI or non-Python service: [End-to-End Integration Guide](../how-to/sdk/integration-guide.md)
- Authenticate M2M workers or scripts: [M2M & Automation Guide](../how-to/authn/m2m-and-automation.md)
- Deploy to AWS: [AWS CDK & Go-Live Runbook](../how-to/infra/index.md)
