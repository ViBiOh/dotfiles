#!/usr/bin/env python3
import json
import os
import sys

from shell_tokens import is_operator, tokenize

ALWAYS_BLOCKED = {
    "bazel": "Bazel is forbidden, use the native build tooling instead",
    "bazelisk": "Bazel is forbidden, use the native build tooling instead",
    "brew": "Homebrew commands are blocked",
    "colima": "Mutable container runtime commands are blocked",
    "docker-compose": "Mutable docker-compose commands are blocked",
    "k9s": "Interactive Kubernetes commands are blocked",
    "kubectx": "Switching Kubernetes context is blocked",
    "kubens": "Switching Kubernetes namespace is blocked",
    "nerdctl": "Mutable container runtime commands are blocked",
    "pbcopy": "Clipboard access is reserved for the user, use a temp file",
    "pbpaste": "Clipboard access is reserved for the user, use a temp file",
    "podman": "Mutable container runtime commands are blocked",
    "security": "Keychain security commands are blocked",
    "terraform": "Terraform commands are blocked",
    "tfenv": "Terraform version manager commands are blocked",
    "wl-copy": "Clipboard access is reserved for the user, use a temp file",
    "wl-paste": "Clipboard access is reserved for the user, use a temp file",
    "xclip": "Clipboard access is reserved for the user, use a temp file",
    "xsel": "Clipboard access is reserved for the user, use a temp file",
}

DOCKER_GLOBAL_VALUE_FLAGS = {
    "-H",
    "--host",
    "-c",
    "--context",
    "--config",
    "-l",
    "--log-level",
    "--tlscacert",
    "--tlscert",
    "--tlskey",
}
DOCKER_MUTATING = {
    "build",
    "commit",
    "compose",
    "container",
    "cp",
    "create",
    "exec",
    "export",
    "image",
    "import",
    "kill",
    "load",
    "login",
    "network",
    "pause",
    "prune",
    "pull",
    "push",
    "restart",
    "rm",
    "rmi",
    "run",
    "save",
    "start",
    "stop",
    "system",
    "tag",
    "unpause",
    "update",
    "volume",
}

KUBECTL_GLOBAL_VALUE_FLAGS = {
    "-n",
    "--namespace",
    "--context",
    "--kubeconfig",
    "--cluster",
    "--user",
    "-s",
    "--server",
    "--as",
    "--as-group",
    "--as-uid",
    "--cache-dir",
    "--certificate-authority",
    "--client-certificate",
    "--client-key",
    "--password",
    "--profile",
    "--profile-output",
    "--request-timeout",
    "--tls-server-name",
    "--token",
    "--username",
    "-v",
    "--v",
    "--vmodule",
}
KUBECTL_MUTATING = {
    "annotate",
    "apply",
    "attach",
    "autoscale",
    "cordon",
    "cp",
    "create",
    "delete",
    "drain",
    "edit",
    "exec",
    "expose",
    "label",
    "patch",
    "port-forward",
    "replace",
    "rollout",
    "run",
    "scale",
    "set",
    "taint",
    "uncordon",
}
KUBECTL_CONFIG_READONLY = {
    "current-context",
    "get-clusters",
    "get-contexts",
    "get-users",
    "view",
}

HELM_GLOBAL_VALUE_FLAGS = {
    "-n",
    "--namespace",
    "--burst-limit",
    "--kube-apiserver",
    "--kube-as-group",
    "--kube-as-user",
    "--kube-ca-file",
    "--kube-context",
    "--kube-token",
    "--kubeconfig",
    "--qps",
    "--registry-config",
    "--repository-cache",
    "--repository-config",
}
HELM_MUTATING = {
    "create",
    "delete",
    "dependency",
    "install",
    "package",
    "plugin",
    "pull",
    "push",
    "registry",
    "repo",
    "rollback",
    "test",
    "uninstall",
    "upgrade",
}

NPM_GLOBAL_VALUE_FLAGS = {
    "-C",
    "--cache",
    "--prefix",
    "--registry",
    "--userconfig",
    "-w",
    "--workspace",
}

PIP_GLOBAL_VALUE_FLAGS = {
    "-C",
    "--cache-dir",
    "--cert",
    "--client-cert",
    "--proxy",
    "--python",
    "--retries",
    "--timeout",
}

UV_GLOBAL_VALUE_FLAGS = {
    "--cache-dir",
    "--config-file",
    "--directory",
    "-p",
    "--project",
    "--python",
}

WRAPPER_VALUE_FLAGS = {
    "env": {"-C", "--chdir", "-S", "--split-string", "-u", "--unset"},
    "nice": {"-n", "--adjustment"},
    "sudo": {"-C", "-D", "-R", "-T", "-U", "-g", "-h", "-p", "-r", "-t", "-u"},
    "timeout": {"-k", "--kill-after", "-s", "--signal"},
    "xargs": {
        "-E",
        "-I",
        "-L",
        "-P",
        "-R",
        "-S",
        "-a",
        "-d",
        "-e",
        "-i",
        "-l",
        "-n",
        "-s",
    },
}


def is_env_assignment(token):
    if "=" not in token:
        return False

    name, _, _ = token.partition("=")
    return (
        bool(name)
        and (name[0].isalpha() or name[0] == "_")
        and all(char.isalnum() or char == "_" for char in name)
    )


def split_commands(tokens):
    commands = []
    current = []

    for token in tokens:
        if is_operator(token):
            if current:
                commands.append(current)
                current = []
        else:
            current.append(token)

    if current:
        commands.append(current)

    return commands


def split_subcommand(args, value_flags):
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "--":
            rest = args[index + 1 :]
            return (rest[0], rest[1:]) if rest else (None, [])

        if not arg.startswith("-") or arg == "-":
            return arg, args[index + 1 :]

        if "=" not in arg and arg in value_flags:
            index += 1

        index += 1

    return None, []


def unwrap_command(tokens):
    index = 0

    while index < len(tokens):
        token = tokens[index]

        if is_env_assignment(token):
            name, _, _ = token.partition("=")
            if name.startswith("BZL_"):
                return None, f"Bazel environment variable {name} is blocked"

            index += 1
            continue

        base = os.path.basename(token)

        if base == "command":
            index += 1
            while index < len(tokens) and tokens[index].startswith("-"):
                flag = tokens[index]
                index += 1
                if flag == "--":
                    break
                # `command -v` and `command -V` only query command availability without executing.
                if "v" in flag or "V" in flag:
                    return [], None

            continue

        if base in ("exec", "nohup", "time"):
            index += 1
            while index < len(tokens) and tokens[index].startswith("-"):
                flag = tokens[index]
                index += 1
                if flag == "--":
                    break

            continue

        if base in WRAPPER_VALUE_FLAGS:
            value_flags = WRAPPER_VALUE_FLAGS[base]
            index += 1
            while index < len(tokens):
                arg = tokens[index]
                if arg == "--":
                    index += 1
                    break

                if arg.startswith("-"):
                    index += 1
                    if "=" not in arg and arg in value_flags and index < len(tokens):
                        index += 1
                    continue

                if base == "env" and is_env_assignment(arg):
                    name, _, _ = arg.partition("=")
                    if name.startswith("BZL_"):
                        return None, f"Bazel environment variable {name} is blocked"
                    index += 1
                    continue

                if base == "timeout":
                    index += 1
                    break

                break

            continue

        return tokens[index:], None

    return [], None


def check_command(tokens):
    unwrapped, reason = unwrap_command(tokens)
    if reason:
        return reason

    if not unwrapped:
        return None

    name = os.path.basename(unwrapped[0])
    args = unwrapped[1:]

    if name.startswith("BZL_"):
        return f"Bazel command {name} is blocked"

    if name in ALWAYS_BLOCKED:
        return ALWAYS_BLOCKED[name]

    if name == "bzl":
        subcommand, _ = split_subcommand(args, set())
        if subcommand in ("build", "run", "test"):
            return f"bzl {subcommand} is blocked, use the native build tooling instead"

    if name == "docker":
        subcommand, _ = split_subcommand(args, DOCKER_GLOBAL_VALUE_FLAGS)
        if subcommand in DOCKER_MUTATING:
            return f"docker {subcommand} changes container or daemon state"

    if name == "kubectl":
        subcommand, rest = split_subcommand(args, KUBECTL_GLOBAL_VALUE_FLAGS)
        if subcommand in KUBECTL_MUTATING:
            return f"kubectl {subcommand} changes cluster state"

        if subcommand == "config":
            action, _ = split_subcommand(rest, set())
            if action and action not in KUBECTL_CONFIG_READONLY:
                return f"kubectl config {action} changes cluster configuration"

    if name == "kmux":
        subcommand, _ = split_subcommand(args, set())
        if subcommand in ("restart", "scale"):
            return f"kmux {subcommand} changes cluster state"

    if name == "helm":
        subcommand, _ = split_subcommand(args, HELM_GLOBAL_VALUE_FLAGS)
        if subcommand in HELM_MUTATING:
            return f"helm {subcommand} changes cluster or release state"

    if name == "kustomize":
        subcommand, _ = split_subcommand(args, set())
        if subcommand in ("cfg", "edit"):
            return f"kustomize {subcommand} is blocked"

    if name == "go":
        subcommand, _ = split_subcommand(args, set())
        if subcommand == "install":
            return "go install is blocked"

    if name == "npm":
        subcommand, _ = split_subcommand(args, NPM_GLOBAL_VALUE_FLAGS)
        if subcommand in ("add", "i", "install"):
            return f"npm {subcommand} is blocked"

    if name in ("pip", "pip3"):
        subcommand, _ = split_subcommand(args, PIP_GLOBAL_VALUE_FLAGS)
        if subcommand == "install":
            return f"{name} install is blocked"

    if name == "uv":
        subcommand, rest = split_subcommand(args, UV_GLOBAL_VALUE_FLAGS)
        if subcommand in ("pip", "tool"):
            action, _ = split_subcommand(rest, set())
            if action == "install":
                return f"uv {subcommand} install is blocked"

    if name in ("python", "python3"):
        for index, arg in enumerate(args):
            if arg == "-m" and index + 1 < len(args) and args[index + 1] == "pip":
                action, _ = split_subcommand(args[index + 2 :], PIP_GLOBAL_VALUE_FLAGS)
                if action == "install":
                    return f"{name} -m pip install is blocked"
                break

    return None


def violation(command):
    try:
        tokens = tokenize(command)
    except ValueError as error:
        return f"shell command cannot be parsed: {error}"

    for cmd_tokens in split_commands(tokens):
        reason = check_command(cmd_tokens)
        if reason:
            return reason

    return None


def main():
    payload = json.load(sys.stdin)
    command = payload.get("tool_input", {}).get("command", "")

    if not command:
        return

    reason = violation(command)
    if reason:
        print(f"Blocked: {reason}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
