#!/usr/bin/env bash

set -o nounset -o pipefail

is_dotenv() {
  case "${1##*/}" in
    .env.example)
      return 1
      ;;
    .env | .env.* | ".env*")
      return 0
      ;;
  esac

  return 1
}

main() {
  local target

  # Grep reads through its glob as well as its path.
  while IFS= read -r target; do
    if is_dotenv "${target}"; then
      printf -- "Blocked: %s\n" "${target}" >&2
      exit 2
    fi
  done < <(jq --raw-output '.tool_input | .file_path, .path, .glob | values')
}

main
