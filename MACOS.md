# macOS Chiaki-ng Visual Runner

This runner is **Mac only** and **Chiaki-ng only**. It has been tested only
against a PS5 streamed through Chiaki-ng at 1080p/60fps with FF7 Rebirth note
speed set to 3/5.

The upstream `main.py` uses `vgamepad`, which is not supported on macOS. This
runner uses Chiaki-ng keyboard mappings plus screen detection to play the piano
minigame from a macOS machine.

The approach is hybrid:

- the CSV locks the expected note order
- the Chiaki-ng video feed decides when the expected note is playable
- if a visual note is missed, the CSV timeline fires the expected note and
  advances so the run does not fall permanently out of sync

This was tuned against Chiaki-ng at 1080p/60fps with FF7 Rebirth note speed
set to 3/5.

The screen-watching approach was inspired by
[CoyoteWAN's FF7 Rebirth piano screenshot script](https://gist.github.com/CoyoteWAN/6b3f822a47f71cd97ca6f66f397e12c5).
This runner adapts that idea for macOS + Chiaki-ng and combines it with CSV note
order, CSV fallback timing, and direct Chiaki-ng keyboard events.

## Install

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements-macos.txt
```

macOS may ask for Accessibility and Screen Recording permissions for the
terminal app running Python.

Open:

```text
System Settings -> Privacy & Security -> Accessibility
System Settings -> Privacy & Security -> Screen Recording
```

Enable your terminal app, then restart that terminal.

## Chiaki-ng Keyboard Mappings

In Chiaki-ng, enable keyboard input under Settings -> Stream.

Use these keyboard mappings:

| Controller input | Key |
| --- | --- |
| Cross | Return |
| Left stick up | i |
| Left stick right | ] |
| Left stick down | Delete |
| Left stick left | [ |
| Right stick up | Page Up |
| Right stick right | = |
| Right stick down | Page Down |
| Right stick left | - |

The important non-default mapping is left stick up: change it from Insert to
`i`. On macOS, Chiaki-ng accepted `i` reliably for solo `L_N` notes while Insert
did not.

You can verify this before running a song:

```bash
python3 main_macos_visual.py --tap L_N --tap-repeats 5
python3 main_macos_visual.py --tap L_NE --tap-repeats 5
```

## Run

In FF7 Rebirth, highlight the song you want to play and set note speed to 3/5.
The script presses Cross/Return to start the highlighted song.

```bash
python3 main_macos_visual.py --song "Cinco de Chocobo"
python3 main_macos_visual.py --song "Barret's Theme"
python3 main_macos_visual.py --song "Two Legs? Nothin' To It"
python3 main_macos_visual.py --song "Aerith's Theme"
```

Keep Chiaki-ng visible at 1080p. The script finds the visible Chiaki-ng window,
captures the wheel region, and posts keyboard events directly to the Chiaki-ng
process.

## Supported CSVs

Song CSVs should use the same format as the upstream project:

```csv
hand,note,post_delay
S,145,18.55
R,NE,0.625
B,N-S,0.6576
```

`S` is the delay from pressing Cross to the first note. `B` combines left and
right stick directions as `left-right`.

The macOS loader also tolerates a UTF-8 BOM and an extra trailing/comment
column.

## Tuning

The current defaults are the values that produced A ranks in local testing:

| Setting | Default |
| --- | --- |
| Visual mode | hot-band only |
| Visual press delay | 0.03s |
| CSV fallback lead | 0.08s |
| Capture target | 1080p Chiaki-ng stream |
| Left wheel centre | x=360, y=508 |
| Right wheel centre | x=760, y=506 |

If visual presses are late:

```bash
python3 main_macos_visual.py --song "Cinco de Chocobo" --delay 0.00
FF7_EXPECTED_FALLBACK_LEAD=0.12 python3 main_macos_visual.py --song "Cinco de Chocobo"
```

If visual presses are early:

```bash
python3 main_macos_visual.py --song "Cinco de Chocobo" --delay 0.05
FF7_EXPECTED_FALLBACK_LEAD=0.04 python3 main_macos_visual.py --song "Cinco de Chocobo"
```

To start manually instead of having the script press Cross:

```bash
python3 main_macos_visual.py --song "Cinco de Chocobo" --no-auto-start
```

To save one debug screenshot with detected pixels marked:

```bash
python3 main_macos_visual.py --song "Cinco de Chocobo" --dump
```

## Environment Variables

| Variable | Purpose |
| --- | --- |
| `FF7_LEFT_UP_KEY` | Override the key used for left stick up. Default: `i` |
| `FF7_VISUAL_DELAY` | Default visual press delay. Default: `0.03` |
| `FF7_VISUAL_MODE` | `hot`, `cyan`, or `both`. Default: `hot` |
| `FF7_VISUAL_MIN_HOT` | Required hot-band samples. Default: `24` |
| `FF7_EXPECTED_FALLBACK` | Enable CSV fallback. Default: `1` |
| `FF7_EXPECTED_FALLBACK_LEAD` | How early fallback fires. Default: `0.08` |
| `FF7_START_WATCH_EARLY` | Start watching before first CSV note. Default: `1.0` |
| `FF7_EXPECTED_MULTI_MATCH` | `any` or `all` for both-stick visual matching. Default: `any` |

## Notes

This is still a visual automation script, so a different Chiaki-ng resolution,
window scaling, colour output, stream latency, or FF7 note speed may require
coordinate or timing changes.
