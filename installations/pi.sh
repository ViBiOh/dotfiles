#!/usr/bin/env bash

set -o nounset -o pipefail -o errexit

symlink() {
  symlink_home ".config/AGENTS.md" ".pi/agent/AGENTS.md"
  symlink_home ".config/skills" ".pi/agent/skills"

  symlink_home ".pi/agent/agents/go-reviewer.md"
  symlink_home ".pi/agent/extensions/harness.ts"
}

clean() {
  SYMLINK_ONLY_CLEAN=true symlink
}

install() {
  symlink

  if command -v npm >/dev/null 2>&1; then
    npm install --ignore-scripts --global "@earendil-works/pi-coding-agent"
  fi

  if command -v pi >/dev/null 2>&1; then
    pi install "npm:pi-subagents"
    pi install "npm:@juicesharp/rpiv-ask-user-question"
    pi install "npm:@getpipher/vision"
  fi

  configure_settings
}

jq_in_place() {
  local target_file="${1}"
  shift

  mkdir -p "$(dirname "${target_file}")"

  if [[ ! -f ${target_file} ]]; then
    printf '{}\n' >"${target_file}"
  fi

  local tmp_file
  tmp_file="$(mktemp)"

  jq "${@}" "${target_file}" >"${tmp_file}"
  mv "${tmp_file}" "${target_file}"
}

configure_settings() {
  if ! command -v jq >/dev/null 2>&1; then
    return
  fi

  # shellcheck disable=SC2016
  jq_in_place "${HOME}/.pi/agent/settings.json" --arg harness "${HOME}/.pi/agent/extensions/harness.ts" '
    .subagents = ((.subagents // {})
      | .defaultInheritGlobalContext = true
      | .defaultSubagentOnlyExtensions = (((.defaultSubagentOnlyExtensions // []) + [$harness]) | unique))
  '

  jq_in_place "${HOME}/.pi/agent/vision.json" '
    .provider = "anthropic"
    | .model = "claude-opus-5-6"
  '
}
