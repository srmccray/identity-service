#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PKG_DIR="/opt/package"
REQ_FILE=""
OUT_ZIP=""
CHECK_ONLY=false
FILTER_FILE=""

# AWS Lambda Python 3.13 includes boto3/botocore and deps; alembic/uvicorn are CI/local-only.
EXCLUDED_PACKAGES=(
  boto3
  botocore
  s3transfer
  jmespath
  python-dateutil
  tzdata
  urllib3
  alembic
  mako
  markupsafe
  uvicorn
  click
)

filter_requirements() {
  local input_file="$1"
  local joined
  joined="$(IFS='|'; echo "${EXCLUDED_PACKAGES[*]}")"
  grep -Ev '^[[:space:]]*(#|$)' "$input_file" | grep -Eiv "^(${joined})([[:space:]]*==|[[:space:]]*;|$)" || true
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --check)
      CHECK_ONLY=true
      shift
      ;;
    --filter-requirements)
      FILTER_FILE="$2"
      shift 2
      ;;
    --requirements)
      REQ_FILE="$2"
      shift 2
      ;;
    --package-dir)
      PKG_DIR="$2"
      shift 2
      ;;
    --out)
      OUT_ZIP="$2"
      shift 2
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

REQUIRED_FILES=(
  "${ROOT_DIR}/pyproject.toml"
  "${ROOT_DIR}/packages/identity-client/pyproject.toml"
  "${ROOT_DIR}/lambda_handler.py"
  "${ROOT_DIR}/alembic.ini"
)

for required in "${REQUIRED_FILES[@]}"; do
  if [[ ! -f "$required" ]]; then
    echo "Missing required packaging file: $required" >&2
    exit 1
  fi
done

if [[ "$CHECK_ONLY" == "true" ]]; then
  grep -q 'identity-client' "${ROOT_DIR}/pyproject.toml"
  grep -q 'workspace = true' "${ROOT_DIR}/pyproject.toml"
  echo "OK: offline workspace packaging prerequisites verified (--no-emit-workspace + --no-deps)"
  exit 0
fi

if [[ -n "$FILTER_FILE" ]]; then
  filter_requirements "$FILTER_FILE"
  exit 0
fi

if [[ -z "$REQ_FILE" ]]; then
  REQ_FILE="${ROOT_DIR}/requirements-lambda.txt"
  uv export --frozen --no-dev --no-editable --no-emit-workspace --no-hashes -o "$REQ_FILE"
fi

FILTERED_REQ="$(mktemp)"
trap 'rm -f "${FILTERED_REQ:-}"' EXIT
filter_requirements "$REQ_FILE" > "$FILTERED_REQ"

mkdir -p "$PKG_DIR"
shopt -s dotglob nullglob
rm -rf "${PKG_DIR:?}"/*
shopt -u dotglob nullglob

pip install --no-cache-dir --no-compile --no-deps -r "$FILTERED_REQ" -t "$PKG_DIR"
pip install --no-cache-dir --no-compile --no-deps \
  "${ROOT_DIR}/packages/identity-client" \
  "${ROOT_DIR}" \
  -t "$PKG_DIR"
cp "${ROOT_DIR}/lambda_handler.py" "$PKG_DIR/"

rm -rf "${PKG_DIR}/bin"
find "$PKG_DIR" -type d -name "__pycache__" -exec rm -rf {} +
find "$PKG_DIR" -type f \( -name "*.pyc" -o -name "*.pyo" -o -name "*.pyi" \) -delete

if [[ -n "$OUT_ZIP" ]]; then
  (cd "$PKG_DIR" && zip -qr "$OUT_ZIP" .)
fi
