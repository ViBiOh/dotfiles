#!/usr/bin/env bash

if ! [[ ${OSTYPE} =~ ^darwin ]]; then
  return
fi

fix_spotlight() {
  sudo mdutil -a -d -i off
  sudo mdutil -X "/"
  sudo mdutil -X "/System/Volumes/Data"
}

fix_profile() {
  rm -rf "${HOME}/.profile" "${HOME}/.zprofile" "${HOME}/.zshrc"
}

macos_shortcuts_export() {
  defaults export com.apple.symbolichotkeys - >"${DOTFILES_SOURCES_DIR}/../tools/macos/symbolichotkeys.plist"
}

macos_start() {
  fix_spotlight
  fix_profile

  if [[ ${DOTFILES_DNS:-} == "true" ]]; then
    dns_set "127.0.0.1" "::1"
  fi

  defaults write NSGlobalDomain com.apple.swipescrolldirection -bool false
  defaults write NSGlobalDomain com.apple.mouse.scaling -int 2
}
