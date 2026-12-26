#!/usr/bin/env bash
# Download HomeBrew
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"

# Restore packages from Brewfile
brew bundle --file="$DOTFILES/os/mac/brewfile"

# Setting defaults for mac
bash "$DOTFILES/os/mac/setup.sh"

# export brew
brew bundle dump
