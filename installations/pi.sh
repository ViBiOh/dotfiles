#!/usr/bin/env bash

set -o nounset -o pipefail -o errexit

symlink() {
  symlink_home ".config/AGENTS.md" ".pi/agent/AGENTS.md"
  symlink_home ".config/skills" ".pi/agent/skills"
  symlink_home ".config/hooks" ".pi/agent/hooks"

  symlink_home ".pi/agent/agents/go-reviewer.md"
  symlink_home ".pi/agent/extensions/harness.ts"
}

clean() {
  SYMLINK_ONLY_CLEAN=true symlink
}

configure_settings() {
  if ! command -v jq >/dev/null 2>&1; then
    return
  fi

  local settings_file="${HOME}/.pi/agent/settings.json"
  local harness_path="${HOME}/.pi/agent/extensions/harness.ts"

  mkdir -p "$(dirname "${settings_file}")"

  if [[ ! -f ${settings_file} ]]; then
    printf '{}\n' >"${settings_file}"
  fi

  local tmp_file
  tmp_file="$(mktemp)"

  jq --arg harness "${harness_path}" '
    .subagents = ((.subagents // {})
      | .defaultInheritGlobalContext = true
      | .defaultSubagentOnlyExtensions = (((.defaultSubagentOnlyExtensions // []) + [$harness]) | unique))
  ' "${settings_file}" >"${tmp_file}"

  mv "${tmp_file}" "${settings_file}"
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
