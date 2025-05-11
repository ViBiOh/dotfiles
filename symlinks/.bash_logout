#!/usr/bin/env bash

# Comparison with 2 (instead of 1), because pgrep is run in a subshell, who runs bash
if [[ $(pgrep -a bash | wc -l) -eq 2 ]]; then
  if [[ $(type -t "ssh_agent_stop") == "function" ]]; then
    var_info "Stopping ssh-agent"
    ssh_agent_stop
  fi

  if [[ $(type -t "gpg_agent_stop") == "function" ]]; then
    var_info "Stopping gpg-agent"
    gpg_agent_stop
  fi

  if [[ $(type -t "op_broker_stop") == "function" ]]; then
    var_info "Stopping 1p broker"
    op_broker_stop
  fi

  if [[ $(type -t "workspaces_daemon_stop") == "function" ]]; then
    workspaces_daemon_stop
  fi

  if [[ $(type -t "kube_clean_contexts") == "function" ]]; then
    var_info "Cleaning kube contexts"
    kube_clean_contexts
  fi
fi

clear
