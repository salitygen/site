#!/usr/bin/env bash
set -euo pipefail

TARGET_DIR="/mnt/hdd/SERVER/domen0.sinaudio.ru/public_html"
REPO_URL="${REPO_URL:-https://github.com/salitygen/site.git}"
BRANCH="${BRANCH:-cursor/appliance-repair-template-a8af}"
WORK_DIR="${WORK_DIR:-/tmp/site-deploy-$$}"

cleanup() {
  rm -rf "$WORK_DIR"
}
trap cleanup EXIT

mkdir -p "$TARGET_DIR"
git clone --depth 1 --branch "$BRANCH" "$REPO_URL" "$WORK_DIR"

rsync -av --delete \
  --exclude='.git' \
  --exclude='deploy.sh' \
  --exclude='README.md' \
  "$WORK_DIR/" "$TARGET_DIR/"

echo "Deployed to $TARGET_DIR"
ls -la "$TARGET_DIR"
