#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PKG_DIR="/opt/package"
REQ_FILE=""
OUT_ZIP=""
MAX_ZIP_MB=""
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
    --max-zip-mb)
      MAX_ZIP_MB="$2"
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
  "${ROOT_DIR}/scripts/lambda_smoke.py"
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
python3 - "$PKG_DIR" <<'PY'
import os
import shutil
import sys

root = sys.argv[1]
for dirpath, dirnames, filenames in os.walk(root):
    for d in list(dirnames):
        if d == "__pycache__":
            shutil.rmtree(os.path.join(dirpath, d))
            dirnames.remove(d)
    for f in filenames:
        if f.endswith((".pyc", ".pyo", ".pyi")):
            os.remove(os.path.join(dirpath, f))
PY

if [[ -n "$OUT_ZIP" ]]; then
  python3 - "$PKG_DIR" "$OUT_ZIP" <<'PY'
import os
import stat
import sys
import zipfile

pkg_dir, out_zip = sys.argv[1], sys.argv[2]
with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
    for dirpath, dirnames, filenames in os.walk(pkg_dir):
        dirnames.sort()
        for fname in sorted(filenames):
            full_path = os.path.join(dirpath, fname)
            rel_path = os.path.relpath(full_path, pkg_dir)
            info = zipfile.ZipInfo.from_file(full_path, arcname=rel_path)
            info.compress_type = zipfile.ZIP_DEFLATED
            mode = os.lstat(full_path).st_mode
            if stat.S_ISLNK(mode):
                info.external_attr = (mode & 0xFFFF) << 16
                zf.writestr(info, os.readlink(full_path))
            else:
                info.external_attr = (mode & 0xFFFF) << 16
                with open(full_path, "rb") as fh:
                    zf.writestr(info, fh.read())
PY
  if [[ -n "$MAX_ZIP_MB" ]]; then
    python3 "${ROOT_DIR}/scripts/lambda_smoke.py" --zip "$OUT_ZIP" --max-zip-mb "$MAX_ZIP_MB" --skip-handler
  fi
fi
