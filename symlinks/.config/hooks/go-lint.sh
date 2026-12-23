#!/usr/bin/env bash

set -o nounset -o pipefail

SCRIPT_DIR="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
readonly CONFIG="${SCRIPT_DIR}/../skills/go-review/golangci.yml"

# Only the edits since the last user prompt, so a finished Go task is not linted again on every later turn.
readonly EDITED_GO_FILES='
  ((map(.type == "user" and ((.message.content | type) == "string" or any(.message.content[]?; .type == "text"))) | rindex(true)) // 0) as $start
  | .[$start:][]
  | (.message.content? // [])
  | if type == "array" then .[] else empty end
  | select(.type == "tool_use" and (.name == "Edit" or .name == "Write"))
  | (.input.file_path // "")
  | select(endswith(".go"))
'

is_lintable() {
  local file="${1}"

  if [[ ${file} != *.go ]]; then
    return 1
  fi

  if [[ ! -f ${file} ]]; then
    return 1
  fi

  if grep --quiet --max-count=1 '^// Code generated .* DO NOT EDIT\.$' "${file}"; then
    return 1
  fi

  return 0
}

# Prints the findings and returns 1, or prints why the linter could not run and returns 2.
lint_dir() {
  local dir="${1}"

  local args=(run --config "${CONFIG}" --show-stats=false --allow-parallel-runners --timeout=150s --path-mode=abs --output.json.path=stdout)

  local base
  if base="$(git -C "${dir}" rev-parse --abbrev-ref origin/HEAD 2>/dev/null)"; then
    args+=("--new-from-merge-base=${base}")
  fi

  local output
  output="$(cd "${dir}" && golangci-lint "${args[@]}" . 2>&1)"
  local status="${?}"

  # The JSON report is printed on a single line, log lines start with level=.
  local report
  report="$(printf '%s\n' "${output}" | grep '^{' | tail -n 1)"

  local reason
  reason="$(printf '%s\n' "${output}" | grep --max-count=1 'level=error')"

  local compile_error
  compile_error="$(printf '%s' "${report}" | jq --raw-output 'first(.Issues[]? | select(.FromLinter == "typecheck") | .Text) // empty' 2>/dev/null)"

  if [[ -n ${compile_error} ]]; then
    printf '%s does not compile (%s)' "${dir}" "${compile_error}"
    return 2
  fi

  if [[ ${status} -eq 0 ]]; then
    return 0
  fi

  local findings
  findings="$(printf '%s' "${report}" | jq --raw-output '.Issues[]? | "\(.Pos.Filename):\(.Pos.Line):\(.Pos.Column): \(.Text) (\(.FromLinter))"' 2>/dev/null)"

  if [[ ${status} -eq 1 ]] && [[ -n ${findings} ]]; then
    printf '%s' "${findings}"
    return 1
  fi

  printf '%s could not be linted, exit code %s (%s)' "${dir}" "${status}" "${reason:-no error message}"
  return 2
}

post_tool_use() {
  local input="${1}"

  local file
  file="$(jq --raw-output '.tool_input.file_path // empty' <<<"${input}")"

  if ! is_lintable "${file}"; then
    return 0
  fi

  local findings
  findings="$(lint_dir "$(dirname "${file}")")"

  # Compile errors are expected between two edits, the stop hook reports the ones that remain.
  if [[ ${?} -ne 1 ]]; then
    return 0
  fi

  printf 'golangci-lint with the go-review config found issues, fix every one of them:\n%s\n' "${findings}" >&2
  return 2
}

stop() {
  local input="${1}"

  # A second stop in a row means the problems could not be fixed, let the report explain them instead of looping.
  if [[ $(jq --raw-output '.stop_hook_active // false' <<<"${input}") == "true" ]]; then
    return 0
  fi

  local files=""

  if jq --exit-status 'has("edited_files")' <<<"${input}" >/dev/null 2>&1; then
    files="$(jq --raw-output '.edited_files[]? // empty' <<<"${input}")"
  else
    # A subagent's edits are only in its own transcript.
    local transcript
    transcript="$(jq --raw-output '.agent_transcript_path // .transcript_path // empty' <<<"${input}")"

    if [[ -z ${transcript} ]] || [[ ! -r ${transcript} ]]; then
      return 0
    fi

    files="$(jq --slurp --raw-output "${EDITED_GO_FILES}" "${transcript}" 2>/dev/null)"
  fi

  if [[ -z ${files} ]]; then
    return 0
  fi

  local dirs=()
  local file

  while IFS= read -r file; do
    if is_lintable "${file}"; then
      dirs+=("$(dirname "${file}")")
    fi
  done <<<"${files}"

  if [[ ${#dirs[@]} -eq 0 ]]; then
    return 0
  fi

  local problems=""
  local dir
  local output

  while IFS= read -r dir; do
    if ! output="$(lint_dir "${dir}")"; then
      problems+="${output}"$'\n'
    fi
  done < <(printf '%s\n' "${dirs[@]}" | sort --unique)

  if [[ -n ${problems} ]]; then
    jq --null-input --arg reason "golangci-lint with the go-review config did not pass. Fix every finding before finishing. For a package that cannot be linted, fix it or state in the final report that the linter was ignored for it:"$'\n'"${problems}" \
      '{decision: "block", reason: $reason}'
  fi

  return 0
}

main() {
  local input
  input="$(cat)"

  case "$(jq --raw-output '.hook_event_name // empty' <<<"${input}")" in
    PostToolUse)
      post_tool_use "${input}"
      ;;
    Stop | SubagentStop)
      stop "${input}"
      ;;
  esac
}

main
