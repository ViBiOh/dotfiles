#!/usr/bin/env bash

set -o nounset -o pipefail

main() {
  local target
  target="$(jq --raw-output '.tool_input.file_path // .tool_input.path // empty')"

  local name="${target##*/}"

  if [[ ${name} == .env.example ]]; then
    exit 0
  fi

  if [[ ${name} == .env || ${name} == .env.* ]]; then
    printf -- "Blocked: %s\n" "${target}" >&2
    exit 2
  fi
}

main "$@"
