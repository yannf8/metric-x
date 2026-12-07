# metric-x

**A cool terminal application to leave running in the background.** That's the
whole point of it. It's a fake mission-control dashboard — radar sweeping,
graphs climbing, logs scrolling, world map pinging, uptime bars ticking over —
and none of it means anything. Put it on the second monitor, leave it in a
spare tmux pane, and let it look busy.

Every launch picks a random preset, builds a random panel layout, and animates
entirely fictional telemetry until you quit. Pure Python 3 standard library —
no dependencies, no network, no data collection, nothing real.

![metric-x running](docs/hero.gif)

```sh
metric-x
```

## More presets

<img src="docs/shot-sentinel.png" alt="sentinel preset" width="100%">

<img src="docs/shot-quant.png" alt="quant preset" width="100%">

<img src="docs/shot-abyss.png" alt="abyss preset" width="100%">

<img src="docs/shot-longwave.png" alt="longwave preset" width="100%">

## Install

Runs on Linux, macOS and Windows. Needs Python 3.8+ and a terminal with
truecolor and a font that carries box drawing, block elements and braille
(most modern ones do). Nothing else.

### Linux and macOS

```sh
git clone https://github.com/yannf8/metric-x.git
cd metric-x
ln -s "$PWD/metric_x.py" ~/.local/bin/metric-x    # or anywhere on your PATH
metric-x
```

Or just run `./metric-x` from the clone. The real script is `metric_x.py`
(underscore, because Python has to import it); `metric-x` is a symlink to it.

Or install it as a command with [pipx](https://pipx.pypa.io), from the clone:
`pipx install .`

On macOS, use a terminal with truecolor: iTerm2, Ghostty, kitty, WezTerm,
Alacritty, or Terminal.app from macOS 26 on (older Terminal.app has 256 colors
only, and the dashboard comes out in the wrong colors). Menlo and SF Mono have
no braille, but macOS borrows those glyphs from another font on its own.

### Nix

```sh
nix run github:yannf8/metric-x                 # try it
nix profile install github:yannf8/metric-x     # keep it
```

In a flake, add `github:yannf8/metric-x` as an input and use
`metric-x.packages.${system}.default`, or `metric-x.overlays.default` to get
`pkgs.metric-x`.

### Windows

Windows 10 or 11, in [Windows Terminal](https://aka.ms/terminal) (the default
terminal on Windows 11). In PowerShell:

```powershell
git clone https://github.com/yannf8/metric-x.git
cd metric-x
py metric_x.py          # run it from the clone
pipx install .          # or install a metric-x command
metric-x
```

What's different on Windows:

- The `metric-x` file in the clone is a symlink, which Git for Windows checks
  out as a small text file. Run `py metric_x.py`, or install with pipx (or
  `py -m pip install .`), which makes a real `metric-x.exe`.
- The old console window (conhost, what `cmd.exe` opens on Windows 10) shows
  the colors, but its fonts have no braille, so the line charts, scatter plots
  and network links come out as boxes. Windows Terminal doesn't have that
  problem. Windows before 10 can't show the colors at all; metric-x says so
  and exits.
- Windows has no resize signal, so metric-x checks the window size every frame
  instead. Resizing still rebuilds the layout.
- In WSL it's plain Linux: use the Linux steps.

## Usage

```sh
metric-x                      # random preset, random seed
metric-x --theme quant        # force a preset
metric-x --seed 41337         # reproduce an exact run
metric-x --theme abyss --seed 41337
metric-x --list               # list presets
metric-x --fps 30             # smoother (default 18)
metric-x --panels 6           # force the panel count
metric-x --frames 90          # render 90 frames, print the last, exit (debug)
```

On exit it prints the replay command for the run you just watched.

### Keys

| key | action |
|-----|--------|
| `q` / `Esc` | quit |
| `r` | reshuffle — new seed, new preset, new layout |
| `t` | next preset |
| `l` | new layout, same preset |
| `p` / space | pause |
| `+` / `-` | faster / slower |

It's resize-aware: change the window and the layout rebuilds around it.

## Presets

Each preset is its own fiction — palette, metric vocabulary, service names, log
grammar, ticker copy:

| id | name |
|----|------|
| `orbital` | ORBITAL COMMAND — ground segment, telemetry & tracking |
| `quant` | PARALLAX CAPITAL — execution desk, low latency |
| `sentinel` | SENTINEL GRID — threat operations center |
| `foundry` | NEURAL FOUNDRY — training cluster, run supervisor |
| `freight` | MERIDIAN LOGISTICS — global fleet control |
| `reactor` | HELIOS CONTAINMENT — reactor hall, plant supervision |
| `abyss` | ABYSSAL SURVEY — deep submergence, sonar & sampling |
| `longwave` | LONGWAVE STATION — signals collection, analysis floor |

## Panels

18 widget types get dealt into the layout, weighted by how well each fits the
slot it landed in:

sweeping radar with tracked contacts · multi-series braille line charts ·
filled area charts · spectrum analyzer with peak hold · horizontal bar
distributions · world map with expanding location pings · scrolling event log
with typewriter reveal · service-health uptime bars · heatmap grid · subsystem
meters · big-digit KPI · data table with sparklines · network topology with
traveling packets · cluster scatter · oscilloscope waveform · job-queue
progress bars · KPI tiles with mini charts · ring gauges.

Plus a header (mission clock, seed, preset) and a scrolling ticker footer.

## Files

| file | what |
|------|------|
| `metric_x.py` | CLI, layout splitter, header/footer, frame loop, terminal setup per OS |
| `mx_core.py` | truecolor framebuffer + diff renderer, braille canvas, signal generators |
| `mx_widgets.py` | all 18 panel types |
| `mx_themes.py` | the 8 presets, world landmask, city pin table |
| `pyproject.toml` | lets pip / pipx install a `metric-x` command |
| `flake.nix`, `package.nix` | the Nix package (`nix run github:yannf8/metric-x`) |
| `tests/` | standard-library tests: `python3 -m unittest discover -s tests -v` |
| `tools/shot.py` | renders frames to PNG / animated GIF (needs Pillow and the Adwaita Mono font, or `--font-file`) — only used for these screenshots |

The tests render every preset, check that a seed replays exactly, and drive
the real frame loop in a pseudo-terminal (draw, resize, quit) on Linux and
macOS. GitHub Actions runs them on Linux, macOS and Windows.

### How it works

- Layouts come from a recursive random split, so panels always tile the screen
  exactly; a panel is only offered widgets whose minimum size fits it.
- Metrics are bounded mean-reverting random walks with a slow sinusoidal drift
  and the occasional spike, so they wander like real telemetry instead of
  jittering like noise.
- Line charts, scatter plots and network links draw into a braille canvas —
  2×4 sub-cell resolution per character.
- Frames are diffed against the previous one, so only changed runs get written
  (~7 KB/frame at 140×42 instead of ~35 KB) — comfortable over SSH.
- Everything is seeded from one integer: same seed + same preset + same terminal
  size = the same dashboard, down to the log lines.

## Adding a preset

Append a `Theme(...)` to `THEMES` in `mx_themes.py`. Copy an existing block —
the fields are `palette` (accent/accent2/series/heat colors), `metrics`
(name, lo, hi, unit), `meters`, `services`, `nodes`, `symbols`, `table`,
`log_sources`, `logs` (severity 0/1/2 + template), and `ticker`. Log and ticker
templates expand `{id}`, `{ip}`, `{n}`, `{ms}`, `{price}`, `{deg}`, `{loc}`,
`{sym}`, `{node}`, `{hex}`, `{mod}`.

## License

MIT
