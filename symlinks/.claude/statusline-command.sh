#!/usr/bin/env bash

input=$(cat)

PCT=$(printf "%s" "${input}" | jq -r '.context_window.used_percentage // 0' | cut -d. -f1)

BAR_WIDTH=10
FILLED=$((PCT * BAR_WIDTH / 100))
EMPTY=$((BAR_WIDTH - FILLED))
BAR=""

[[ $FILLED -gt 0 ]] && printf -v FILL "%${FILLED}s" && BAR="${FILL// /▓}"
[[ $EMPTY -gt 0 ]] && printf -v PAD "%${EMPTY}s" && BAR="${BAR}${PAD// /░}"

PROJECT_DIR=$(printf "%s" "${input}" | jq -r '.workspace.project_dir // .cwd')

MODEL=$(printf "%s" "${input}" | jq -r '.model.display_name')
EFFORT=$(printf "%s" "${input}" | jq -r '.effort.level // empty')

if [[ -n ${EFFORT} ]]; then
  MODEL="${MODEL} (${EFFORT})"
fi

printf "\033[32m%s\033[0m \033[34m%s\033[0m %s \033[33m%s\033[0m" \
  "${PROJECT_DIR##*/}" \
  "${MODEL}" \
  "${BAR}" \
  "$(printf "%s" "${input}" | jq -r '(.cost.total_cost_usd // 0) | . * 10000 | round | . / 10000' | awk '{printf "$%.2f", $1}')"
