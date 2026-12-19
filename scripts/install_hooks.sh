#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET_REPO="$ROOT_DIR"
CHECK_ONLY=false
HOOK_NAMES=(pre-commit pre-push)

while [[ $# -gt 0 ]]; do
  case "$1" in
    --repo)
      TARGET_REPO="$2"
      shift 2
      ;;
    --check)
      CHECK_ONLY=true
      shift
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

HOOKS_DIR="$(git -C "$TARGET_REPO" rev-parse --git-path hooks)"
if [[ "$HOOKS_DIR" != /* ]]; then
  HOOKS_DIR="${TARGET_REPO}/${HOOKS_DIR}"
fi

if [[ "$CHECK_ONLY" == "true" ]]; then
  for hook in "${HOOK_NAMES[@]}"; do
    src="${ROOT_DIR}/scripts/hooks/${hook}"
    dst="${HOOKS_DIR}/${hook}"
    if [[ ! -f "$dst" ]]; then
      echo "MISSING: hook not installed at $dst" >&2
      exit 1
    fi
    if [[ ! -x "$dst" ]]; then
      echo "NOT EXECUTABLE: $dst" >&2
      exit 1
    fi
    if ! cmp -s "$src" "$dst"; then
      echo "OUT OF SYNC: $dst differs from $src" >&2
      exit 1
    fi
  done
  echo "OK: pre-commit and pre-push hooks installed and synchronized"
  exit 0
fi

mkdir -p "$HOOKS_DIR"
for hook in "${HOOK_NAMES[@]}"; do
  src="${ROOT_DIR}/scripts/hooks/${hook}"
  dst="${HOOKS_DIR}/${hook}"
  cp "$src" "$dst"
  chmod +x "$dst"
done
echo "Installed SpecOps pre-commit and pre-push hooks into ${HOOKS_DIR}"
