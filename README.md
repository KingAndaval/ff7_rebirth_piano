# Final Fantasy VII Rebirth Piano Minigame Script for macOS + Chiaki-ng

Automate the Final Fantasy VII Rebirth piano minigame on macOS by combining
CSV song data with live screen watching from Chiaki-ng.

It is **Mac only**, **Chiaki-ng only**, and has been tested only with:

- macOS
- Chiaki-ng
- PS5 Remote Play
- 1080p stream resolution
- 60fps stream rate
- FF7 Rebirth piano note speed 3/5

The original upstream project used `vgamepad` to simulate a DS4 controller from
CSV timing data. `vgamepad` is not supported on macOS, so this fork uses
Chiaki-ng keyboard mappings plus visual screen detection.

## How It Works

The macOS runner is a hybrid of CSV timing and screen watching:

- CSV files lock the expected note order.
- The Chiaki-ng video feed decides when the expected note is playable.
- If a visual note is missed, the CSV timeline fires the expected note and
  advances so the run does not fall permanently out of sync.

The screen-watching idea was inspired by
[CoyoteWAN's FF7 Rebirth piano screenshot script](https://gist.github.com/CoyoteWAN/6b3f822a47f71cd97ca6f66f397e12c5),
which targets PC-style screenshot detection. This fork adapts that kind of
visual detection for macOS + Chiaki-ng and combines it with the original
CSV-driven song data.

## Targeting Overlay

The visual runner samples pixels around the piano wheel segments and looks for
the yellow/orange timing band near the edge of the expected wedge. In hybrid
mode the CSV tells the script which note should be next, and the screen watcher
decides when that note is ready to press.

![Targeting overlay showing left-wheel north pickup points](docs/images/targeting-overlay.png)

In the overlay:

- Red points are the normal hot-band pickup samples.
- Orange points are extra samples for left-wheel north.
- Blue points are cyan/background samples used by alternate detection modes.
- The green circle marks the configured wheel centre and radius.

## Quick Start

Install dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements-macos.txt
```

Configure Chiaki-ng keyboard input as described in [MACOS.md](MACOS.md). The
important non-default binding is:

```text
Left stick up -> i
```

Then highlight the song in FF7 Rebirth and run:

```bash
python3 main_macos_visual.py --song "Cinco de Chocobo"
python3 main_macos_visual.py --song "Barret's Theme"
python3 main_macos_visual.py --song "Two Legs? Nothin' To It"
python3 main_macos_visual.py --song "Aerith's Theme"
```

The script presses Cross/Return to start the highlighted song, waits for the
CSV start delay, watches the Chiaki-ng wheel UI, and sends keyboard events
directly to Chiaki-ng.

## Setup and Tuning

See [MACOS.md](MACOS.md) for:

- required macOS permissions
- Chiaki-ng keyboard mappings
- visual detector assumptions
- tuning environment variables
- single-direction tap testing

## Song CSV Format

Song CSVs follow the upstream format:

```csv
hand,note,post_delay
S,145,18.55
R,NE,0.625
B,N-S,0.6576
```

Valid `hand` values:

| Value | Meaning |
| --- | --- |
| `S` | Start delay row |
| `L` | Left stick |
| `R` | Right stick |
| `B` | Both sticks |

Valid `note` values:

| Value | Direction |
| --- | --- |
| `N` | North |
| `NE` | North-East |
| `E` | East |
| `SE` | South-East |
| `S` | South |
| `SW` | South-West |
| `W` | West |
| `NW` | North-West |

For both-stick rows, combine left and right directions with a dash. For example:

```csv
B,E-S,0.5
```

## Upstream

This fork preserves the original project history from
[mbw8421/ff7_rebirth_piano](https://github.com/mbw8421/ff7_rebirth_piano).
The original `main.py` remains in the repo as the upstream `vgamepad` approach,
but the supported path for this fork is `main_macos_visual.py`.

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE).

## Special Thanks

- [@mbw8421](https://github.com/mbw8421) for the original
  `ff7_rebirth_piano` script and CSV-driven approach.
- [@CoyoteWAN](https://gist.github.com/CoyoteWAN/6b3f822a47f71cd97ca6f66f397e12c5)
  for the screenshot/screen-watching script that inspired the visual detection
  approach in this fork.
- [@bad1dea](https://github.com/bad1dea) for providing most of the song CSVs in
  the upstream project.
