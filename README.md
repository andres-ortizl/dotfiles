# Dotfiles

![CI](https://github.com/andres-ortizl/dotfiles/actions/workflows/tests.yml/badge.svg)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

One repository for my machines: **macOS**, **Arch Linux** with Hyprland, and a home server. It also holds
the rules and the tools of my coding agents. [Dotbot](https://github.com/anishathalye/dotbot) links every
file into place, so an edit here works at once.

![Tiled windows on Hyprland](data/screenshots/workspace-tiled.png)

## Install

You need `git` and `git-lfs`. Install [`uv`](https://docs.astral.sh/uv/) too if you want atelier; without it, the
installer skips atelier.

> **The installer replaces existing files** at the paths in `.mac-conf.yml` or `.arch-conf.yml`, such as
> `~/.zshrc` and `~/.gitconfig`. Copy what you want to keep first.

```bash
git clone https://github.com/andres-ortizl/dotfiles.git ~/code/dotfiles
cd ~/code/dotfiles
./install
```

It finds the operating system, links the files, installs atelier and turns on the git hooks. Run it again after
you add a file or pull a change that adds one. `./install --apps` installs only the programs in `apps/`.

Packages are separate:

```bash
# macOS
brew bundle --file=os/mac/brewfile

# Arch Linux; optional.list has the extras
paru -S --needed - < os/archlinux/packages/base.list
paru -S --needed - < os/archlinux/packages/hypr-desktop.list
```

## What is where

| Folder | What it has |
|---|---|
| `config/` | One folder per application |
| `config/agents/` | Roles, skills and models of the coding agents |
| `shell/` | Aliases, functions and environment variables of Zsh |
| `apps/` | My own programs: `atelier` and `soloist-tui` |
| `bin/` | Scripts to maintain this repository |
| `os/` | Packages and setup of each system, and the home server |
| `.mac-conf.yml`, `.arch-conf.yml` | Which file goes where on each system |

## Coding agents

```
╭────────
│ ╭──────  atelier
│ │ ╭────
│ │ │ ┌──
```

Claude Code, Pi and OpenCode share one set of rules, [`AGENTS.md`](AGENTS.md).

[`atelier`](apps/atelier) is the program that runs them:

- **Roles.** It writes `explorer`, `coder` and `reviewer` once for every harness, from `config/agents/roles/`.
- **Loops.** A loop is a job with a plan that I approve, cut into slices. Each slice gets a coder and a reviewer,
  and every fact goes to one event log.
- **Pull requests.** `atelier pr owner/repo#12` says what blocks a PR: CI, reviews and open threads.
- **Pages.** `atelier render` draws a decision, a comparison or a trend from plain data.

`atelier --help` explains the order of the commands.

## The desktops

| | macOS | Arch Linux |
|---|---|---|
| Windows | AeroSpace, with JankyBorders | Hyprland, configured in Lua |
| Bar and panels | - | Waybar and Quickshell |
| Launcher | Raycast | Vicinae |
| Terminal | Ghostty | Ghostty |
| Shell | Zsh with Zim, Starship and Atuin | the same |
| Editors | Zed, Micro and Neovim | the same |
| Keyboard | Karabiner-Elements | xkb |

On Arch Linux:

- **Theme.** Catppuccin Mocha. Matugen takes the accents from the wallpaper.
- **Night shift.** Hyprsunset warms the screen from 19:00 to 06:00 and stops for fullscreen windows.
- **Music.** `SUPER+M` opens Spotify in a scratchpad, themed with Spicetify. Waybar has the controls.
- **Sound.** The volume module of Waybar opens a panel to change the output.
- **Pi Beacon.** Waybar shows what the Pi agents are doing.

[`soloist-tui`](apps/soloist-tui/README.md) is a terminal client for Spotify Soloist, written in Rust.

<details>
<summary>More screenshots</summary>

![Clean desktop](data/screenshots/desktop-clean.png)
![System information in Ghostty](data/screenshots/terminal-neofetch.png)
![btop in Ghostty](data/screenshots/terminal-btop.png)

</details>

## Home server

`os/homeserver/` is a Docker Compose stack behind Traefik and Authelia, with services such as Immich, Home
Assistant, Pi-hole and Forgejo. `deploy.sh` deploys it, and `deploy.sh --check` only checks it. Secrets stay out
of the repository.

## Change something

1. Put the file in `config/<app>/`.
2. Add its path to `.mac-conf.yml`, `.arch-conf.yml` or both.
3. Run `./install`.

`help` in the shell lists every alias and function. `bin/validate-configs` checks the syntax of the
configuration; the pre-commit hook runs it too.

CI validates the configuration, runs `./install` on Ubuntu and macOS, and tests both apps. It deploys nothing.

Changes go straight to `master`, rebased onto `origin/master`.

## License

[MIT](LICENSE)
