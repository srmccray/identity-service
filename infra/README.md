# Serverless Infrastructure (`infra/`)

AWS CDK stack provisioning CloudFront (`auth.stephenmccray.com`), S3 + OAC for the Hosted Portal, edge-cached `/.well-known/*` (`openid-configuration`, `jwks.json`), API Gateway HTTP API, ARM64 Python 3.13 Lambda (`FastAPI + Mangum`), and SSM SecureString parameter access.
