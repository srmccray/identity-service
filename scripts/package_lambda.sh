#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PKG_DIR="/opt/package"
REQ_FILE=""
OUT_ZIP=""
CHECK_ONLY=false

while [[ $# -gt 0 ]]; do
  case "$1" in
    --check)
      CHECK_ONLY=true
      shift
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

if [[ -z "$REQ_FILE" ]]; then
  REQ_FILE="${ROOT_DIR}/requirements-lambda.txt"
  uv export --frozen --no-dev --no-editable --no-emit-workspace --no-hashes -o "$REQ_FILE"
fi

mkdir -p "$PKG_DIR"
shopt -s dotglob nullglob
rm -rf "${PKG_DIR:?}"/*
shopt -u dotglob nullglob

pip install --no-cache-dir -r "$REQ_FILE" -t "$PKG_DIR"
pip install --no-cache-dir --no-deps \
  "${ROOT_DIR}/packages/identity-client" \
  "${ROOT_DIR}" \
  -t "$PKG_DIR"
cp "${ROOT_DIR}/lambda_handler.py" "$PKG_DIR/"

if [[ -n "$OUT_ZIP" ]]; then
  (cd "$PKG_DIR" && zip -qr "$OUT_ZIP" .)
fi
