<picture><source media="(prefers-color-scheme: dark)" srcset="data/readme/dotfiles-dark.svg"><img src="data/readme/dotfiles-light.svg" width="728" alt="Dotfiles"></picture>

One repository for my machines: macOS, Arch Linux with Hyprland, and a home server. It also holds
the rules and the tools of my coding agents. [Dotbot](https://github.com/anishathalye/dotbot) links every
file into place, so an edit here works at once.

[Install](#install) · [Change something](#change-something) · [CI](https://github.com/andres-ortizl/dotfiles/actions/workflows/tests.yml) · [MIT](LICENSE)

![Clean desktop on Hyprland](data/screenshots/desktop-clean.png)

## <picture><source media="(prefers-color-scheme: dark)" srcset="data/readme/mark-dark.svg"><img src="data/readme/mark-light.svg" width="22" alt=""></picture>What is where

| Folder | What it has |
|---|---|
| [`config/`](config/) | One folder per [application](#the-desktops) |
| [`config/agents/`](config/agents/) | Roles, skills and models of the [coding agents](#coding-agents) |
| [`shell/`](shell/) | Aliases, functions and environment variables of Zsh |
| [`apps/`](apps/) | My own programs: [`atelier`](apps/atelier) and [`soloist-tui`](apps/soloist-tui/README.md) |
| [`bin/`](bin/) | Scripts to maintain this repository |
| [`os/`](os/) | Packages and setup of each system, and the [home server](#home-server) |
| [`.mac-conf.yml`](.mac-conf.yml)<br>[`.arch-conf.yml`](.arch-conf.yml) | [Which file goes where](#install) on each system |

## <picture><source media="(prefers-color-scheme: dark)" srcset="data/readme/mark-dark.svg"><img src="data/readme/mark-light.svg" width="22" alt=""></picture>Coding agents

Claude Code, Pi and OpenCode share one set of rules, [`AGENTS.md`](AGENTS.md).

<a href="apps/atelier"><picture><source media="(prefers-color-scheme: dark)" srcset="data/readme/atelier-dark.svg"><img src="data/readme/atelier-light.svg" width="146" alt="atelier"></picture></a>

[`atelier`](apps/atelier) is the program that runs them:

| Part | What it does |
|---|---|
| Roles | It writes `explorer`, `coder`, `reviewer` and `designer` once for every harness, from `config/agents/roles/`. |
| Loops | A loop is a job with a plan that I approve, cut into slices. Each slice gets a coder and a reviewer, and every fact goes to one event log. |
| Pull requests | `atelier pr owner/repo#12` says what blocks a PR: CI, reviews and open threads. |
| Pages | `atelier render` draws a decision, a comparison, measures, states or a trend from plain data. |

Agents show their work with these components. An agent writes only the data, as events of
[AG-UI](https://docs.ag-ui.com/introduction), and atelier chooses the form. `atelier render --examples` prints data to copy.

<p>
<picture><source media="(prefers-color-scheme: dark)" srcset="data/readme/decision-dark.png"><img src="data/readme/decision-light.png" width="238" alt="A decision with two options and the recommended one marked"></picture>
<picture><source media="(prefers-color-scheme: dark)" srcset="data/readme/comparison-dark.png"><img src="data/readme/comparison-light.png" width="238" alt="Bars of three search times, before and after"></picture>
<picture><source media="(prefers-color-scheme: dark)" srcset="data/readme/trend-dark.png"><img src="data/readme/trend-light.png" width="238" alt="A line of the size of an index over five weeks"></picture>
<picture><source media="(prefers-color-scheme: dark)" srcset="data/readme/history-dark.png"><img src="data/readme/history-light.png" width="238" alt="Three moments of a job with the verdict of each review"></picture>
<picture><source media="(prefers-color-scheme: dark)" srcset="data/readme/closing-dark.png"><img src="data/readme/closing-light.png" width="238" alt="A closing note: changed, checked and not checked"></picture>
<picture><source media="(prefers-color-scheme: dark)" srcset="data/readme/plan-dark.png"><img src="data/readme/plan-light.png" width="238" alt="The tree of a plan with two slices"></picture>
</p>

`atelier --help` explains the order of the commands.

## <picture><source media="(prefers-color-scheme: dark)" srcset="data/readme/mark-dark.svg"><img src="data/readme/mark-light.svg" width="22" alt=""></picture>The desktops

| | macOS | Arch Linux |
|---|---|---|
| Windows | AeroSpace, with JankyBorders | Hyprland, configured in Lua |
| Bar and panels | - | Waybar and Quickshell |
| Launcher | Raycast | Vicinae |
| Terminal | Ghostty | Ghostty |
| Shell | Zsh with Zim, Starship and Atuin | the same |
| Editors | Zed, Micro and Neovim | the same |
| Keyboard | Karabiner-Elements | xkb |

| Part | On Arch Linux |
|---|---|
| Theme | Catppuccin Mocha. Matugen takes the accents from the wallpaper. |
| Night shift | Hyprsunset warms the screen from 19:00 to 06:00 and stops for fullscreen windows. |
| Music | `SUPER+M` opens Spotify in a scratchpad, themed with Spicetify. Waybar has the controls. |
| Sound | The volume module of Waybar opens a panel to change the output. |
| Pi Beacon | Waybar shows what the Pi agents are doing. |

[`soloist-tui`](apps/soloist-tui/README.md) is a terminal client for Spotify Soloist, written in Rust.

<details>
<summary>More screenshots</summary>

![Tiled windows on Hyprland](data/screenshots/workspace-tiled.png)
![System information in Ghostty](data/screenshots/terminal-neofetch.png)
![btop in Ghostty](data/screenshots/terminal-btop.png)

</details>

## <picture><source media="(prefers-color-scheme: dark)" srcset="data/readme/mark-dark.svg"><img src="data/readme/mark-light.svg" width="22" alt=""></picture>Install

You need `git` and `git-lfs`. Install [`uv`](https://docs.astral.sh/uv/) too if you want atelier; without it, the
installer skips atelier.

> [!WARNING]
> **The installer replaces existing files** at the paths in `.mac-conf.yml` or `.arch-conf.yml`, such as
> `~/.zshrc` and `~/.gitconfig`. Copy what you want to keep first.

```bash
git clone https://github.com/andres-ortizl/dotfiles.git ~/code/dotfiles
cd ~/code/dotfiles
./install
```

It finds the operating system, links the files, installs atelier and turns on the git hooks. Run it again after
you add a file or pull a change that adds one. `./install --apps` installs only the programs in `apps/`.

<details>
<summary>Packages are separate</summary>

```bash
# macOS
brew bundle --file=os/mac/brewfile

# Arch Linux; optional.list has the extras
paru -S --needed - < os/archlinux/packages/base.list
paru -S --needed - < os/archlinux/packages/hypr-desktop.list
```

</details>

## <picture><source media="(prefers-color-scheme: dark)" srcset="data/readme/mark-dark.svg"><img src="data/readme/mark-light.svg" width="22" alt=""></picture>Home server

`os/homeserver/` is a Docker Compose stack behind Traefik and Authelia, with services such as Immich, Home
Assistant, Pi-hole and Forgejo. `deploy.sh` deploys it, and `deploy.sh --check` only checks it. Secrets stay out
of the repository.

## <picture><source media="(prefers-color-scheme: dark)" srcset="data/readme/mark-dark.svg"><img src="data/readme/mark-light.svg" width="22" alt=""></picture>Change something

1. Put the file in `config/<app>/`.
2. Add its path to `.mac-conf.yml`, `.arch-conf.yml` or both.
3. Run `./install`.

`help` in the shell lists every alias and function. `bin/validate-configs` checks the syntax of the
configuration; the pre-commit hook runs it too.

[CI](https://github.com/andres-ortizl/dotfiles/actions/workflows/tests.yml) validates the configuration, runs `./install` on Ubuntu and macOS, and tests both apps. It deploys nothing.

Changes go straight to `master`, rebased onto `origin/master`.

## <picture><source media="(prefers-color-scheme: dark)" srcset="data/readme/mark-dark.svg"><img src="data/readme/mark-light.svg" width="22" alt=""></picture>License

[MIT](LICENSE)
