#!/usr/bin/env bash

set -o nounset -o pipefail

CMD="${CRUSH_TOOL_INPUT_COMMAND:-}"

# Strip leading whitespace (spaces, tabs, newlines) then collapse internal runs
# of spaces and tabs to a single space. This prevents spacing tricks such as a
# leading space or a tab between a command and its subcommand from bypassing the
# pattern matching below.
NORMALIZED="${CMD#"${CMD%%[![:space:]]*}"}"
NORMALIZED="$(printf -- '%s' "${NORMALIZED}" | tr -s ' \t' ' ')"

DENY_PATTERNS=(
  # Brew
  '^brew'

  # Bazel
  '^bzl (build|run|test)'
  '^BZL_'

  # Git mutations
  '^git (add|am|apply|branch|checkout|cherry-pick|clone|commit|config|filter-branch|gc|init|merge|mv|prune|pull|push|rebase|remote|reset|restore|revert|rm|stash|submodule|switch|tag|update-ref|worktree)'

  # Docker mutations (and the compatible CLIs / VM manager)
  '^docker (build|commit|compose|container|cp|create|exec|export|image|import|kill|load|login|network|pause|pull|push|restart|rm|rmi|run|save|start|stop|system|tag|unpause|update|volume)'
  '^(docker-compose|podman|nerdctl|colima)'

  # Package installs
  '^(go install|npm install|pip install|uv pip install|uv tool install)'

  # Kubernetes mutations
  '^kmux (restart|scale)'
  '^kubectl (annotate|apply|attach|autoscale|cordon|cp|create|delete|drain|edit|exec|expose|label|patch|replace|rollout|run|scale|set|taint|uncordon)'

  # macOS keychain CLI, it can print stored secrets in plain text
  '(^|[;|&(`]) ?((command|env|exec|sudo|xargs) )?(/usr/bin/)?security( |$)'

  # Terraform (running or installing it)
  '^terraform'
  '^tfenv'
)

for pattern in "${DENY_PATTERNS[@]}"; do
  if [[ ${NORMALIZED} =~ ${pattern} ]]; then
    printf -- "Blocked: %s\n" "${CMD}" >&2
    exit 2
  fi
done

# GitHub CLI, only read only subcommands. `gh api` sends a GET unless a method,
# a field or an input body is given, and graphql can carry mutations.
GH_READ_ONLY='^gh (api|issue (list|status|view)|label list|pr (checks|diff|list|status|view)|release (list|view)|repo view|run (list|view|watch)|search|workflow (list|view))( |$)'
GH_API_WRITE='^gh api (graphql|.* (-X|--method|-f|-F|--field|--raw-field|--input))'

if [[ ${NORMALIZED} =~ ^gh( |$) ]]; then
  if [[ ! ${NORMALIZED} =~ ${GH_READ_ONLY} || ${NORMALIZED} =~ ${GH_API_WRITE} ]]; then
    printf -- "Blocked: %s\n" "${CMD}" >&2
    exit 2
  fi
fi

# Dotenv files (.env, .env.local, ...), wherever they appear in the command.
# .env.example holds no secrets, so its mentions are stripped before matching.
DOTENV_BEFORE='(^|[ /=:"'\''])'
DOTENV_AFTER='($|[ /;|&<>)"'\''])'
DOTENV_EXAMPLE="${DOTENV_BEFORE}\.env\.example${DOTENV_AFTER}"
DOTENV="${DOTENV_BEFORE}\.env(\.[A-Za-z0-9_.-]+)?${DOTENV_AFTER}"

# Repeated because adjacent mentions share a separator, which a single global
# substitution consumes once.
WITHOUT_EXAMPLE="${NORMALIZED}"
while [[ ${WITHOUT_EXAMPLE} =~ ${DOTENV_EXAMPLE} ]]; do
  WITHOUT_EXAMPLE="$(printf -- '%s' "${WITHOUT_EXAMPLE}" | sed -E "s#${DOTENV_EXAMPLE}#\1\2#g")"
done

if [[ ${WITHOUT_EXAMPLE} =~ ${DOTENV} ]]; then
  printf -- "Blocked: %s\n" "${CMD}" >&2
  exit 2
fi

# Only a single, simple command may be auto-approved. Anything that could chain
# or smuggle a second command (operators, command substitution, redirection,
# newlines) is not eligible for auto-approval and falls through to Crush's normal
# permission prompt, so a command like `cat x && rm -rf ~` cannot ride in on the
# allow list.
case ${NORMALIZED} in
*[\;\|\&\`\<\>\(\)]* | *'$('* | *'${'* | *$'\n'*)
  exit 0
  ;;
esac

ALLOW_PATTERNS=(
  '^cargo test'
  '^cat'
  '^cd'
  '^find'
  "${GH_READ_ONLY}"
  '^git diff'
  '^go (build|doc|generate|test|vet)'
  '^gofumpt'
  '^golangci-lint'
  '^grep'
  '^head'
  '^ls'
  '^mockgen'
  '^npm (run test|test)'
  '^prettier'
  '^pytest'
  '^tee'
  '^wc'
  '^xargs grep'
)

for pattern in "${ALLOW_PATTERNS[@]}"; do
  if [[ ${NORMALIZED} =~ ${pattern} ]]; then
    printf -- '{"decision":"allow"}\n'
    exit 0
  fi
done
