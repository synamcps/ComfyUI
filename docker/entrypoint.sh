#!/bin/sh
set -eu

PORT="${PORT:-8080}"
DATA_ROOT="${COMFY_DATA_ROOT:-/data}"
TMP_ROOT="${COMFY_TMP_ROOT:-/tmp/comfy}"

mkdir -p \
  "${DATA_ROOT}/input" \
  "${DATA_ROOT}/output" \
  "${DATA_ROOT}/user/default/workflows" \
  "${DATA_ROOT}/user/default/subgraphs" \
  "${TMP_ROOT}/temp"

# --temp-directory ROOT becomes ROOT/temp inside ComfyUI.
exec python main.py \
  --listen 0.0.0.0 \
  --port "${PORT}" \
  --cpu \
  --disable-auto-launch \
  --feature-flag show_signin_button=false \
  --feature-flag partner_run_gate_enabled=false \
  --feature-flag partner_node_token=false \
  --feature-flag local_web_sso=false \
  --input-directory "${DATA_ROOT}/input" \
  --output-directory "${DATA_ROOT}/output" \
  --user-directory "${DATA_ROOT}/user" \
  --temp-directory "${TMP_ROOT}" \
  --database-url "sqlite:///${TMP_ROOT}/comfyui.db" \
  "$@"
