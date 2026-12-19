#!/usr/bin/env bash
set -euo pipefail

# Keep only portable preferences here. Raycast manages the rest of its state.
defaults write com.raycast.macos RaycastDictationUseSystemDefaultInput -bool true
defaults write com.raycast.macos raycast_NotesHideWhileScreenSharing -bool false
defaults write com.raycast.macos raycast_ShowWindowsImmediately -bool false
defaults write com.raycast.macos raycast_WindowCacheMode_v2 -string auto
