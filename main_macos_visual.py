import argparse
import csv
import heapq
import math
import os
import re
import subprocess
import sys
from pathlib import Path
from time import perf_counter
from time import sleep

from mss import MSS
from mss.tools import to_png
from Quartz import CGEventCreateKeyboardEvent
from Quartz import CGEventPost
from Quartz import CGEventPostToPid
from Quartz import CGWindowListCopyWindowInfo
from Quartz import kCGHIDEventTap
from Quartz import kCGNullWindowID
from Quartz import kCGWindowListOptionOnScreenOnly

PRESS_HOLD = 0.05
INSERT_PRESS_HOLD = float(os.environ.get("FF7_INSERT_PRESS_HOLD", "0.075"))
INSERT_SECOND_PULSE_DELAY = float(os.environ.get("FF7_INSERT_SECOND_PULSE_DELAY", "0.018"))
INSERT_SECOND_PULSE = os.environ.get("FF7_INSERT_SECOND_PULSE", "1") == "1"
DETECTION_COOLDOWN = float(os.environ.get("FF7_VISUAL_COOLDOWN", "0.08"))
DEFAULT_PRESS_DELAY = float(os.environ.get("FF7_VISUAL_DELAY", "0.03"))
EXPECTED_GATE_RATIO = float(os.environ.get("FF7_EXPECTED_GATE_RATIO", "0.55"))
EXPECTED_MIN_GATE = float(os.environ.get("FF7_EXPECTED_MIN_GATE", "0.08"))
START_WATCH_EARLY = float(os.environ.get("FF7_START_WATCH_EARLY", "1.0"))
EXPECTED_FALLBACK = os.environ.get("FF7_EXPECTED_FALLBACK", "1") == "1"
EXPECTED_FALLBACK_LEAD = float(os.environ.get("FF7_EXPECTED_FALLBACK_LEAD", "0.08"))
EXPECTED_MULTI_MATCH = os.environ.get("FF7_EXPECTED_MULTI_MATCH", "any").lower()
LEFT_UP_KEY = os.environ.get("FF7_LEFT_UP_KEY", "i")
EXPECTED_WIDTH = 1920
EXPECTED_HEIGHT = 1080
LEFT_CENTER = (360, 508)
RIGHT_CENTER = (760, 506)
WHEEL_RADIUS = 145
SEGMENT_SCAN_RADIUS = 45
HOT_BAND_RADIUS_RANGE = (132, 164)
HOT_BAND_ANGLE_RANGE = 13
HOT_BAND_RADIUS_STEP = 5
HOT_BAND_ANGLE_STEP = 2
LEFT_N_EXTRA_ANGLE_RANGE = 18
LEFT_N_EXTRA_Y_OFFSET = 4
MIN_HOT_SAMPLES = int(os.environ.get("FF7_VISUAL_MIN_HOT", "24"))
RESET_HOT_SAMPLES = int(os.environ.get("FF7_VISUAL_RESET_HOT", "0"))
VISUAL_MODE = os.environ.get("FF7_VISUAL_MODE", "hot").lower()
RETRIGGER_ACTIVE = os.environ.get("FF7_VISUAL_RETRIGGER_ACTIVE", "0") == "1"
MIN_CYAN_SAMPLES = int(os.environ.get("FF7_VISUAL_MIN_CYAN", "12"))
TARGET_PID = None
ROI_MARGIN = 80
SONGS_DIR = Path("songs")

MAC_KEY_CODES = {
    "-": 27,
    "=": 24,
    "[": 33,
    "]": 30,
    "delete": 117,
    "insert": 114,
    "home": 115,
    "i": 34,
    "page_down": 121,
    "page_up": 116,
    "return": 36,
    "up": 126,
}

DIRECTION_KEYS = {
    "L_N": [LEFT_UP_KEY],
    "L_NE": [LEFT_UP_KEY, "]"],
    "L_E": ["]"],
    "L_SE": ["delete", "]"],
    "L_S": ["delete"],
    "L_SW": ["delete", "["],
    "L_W": ["["],
    "L_NW": [LEFT_UP_KEY, "["],
    "R_N": ["page_up"],
    "R_NE": ["page_up", "="],
    "R_E": ["="],
    "R_SE": ["page_down", "="],
    "R_S": ["page_down"],
    "R_SW": ["page_down", "-"],
    "R_W": ["-"],
    "R_NW": ["page_up", "-"],
}


def tap_key_code(key_code, is_down):
    event = CGEventCreateKeyboardEvent(None, key_code, is_down)
    if TARGET_PID:
        CGEventPostToPid(TARGET_PID, event)
    else:
        CGEventPost(kCGHIDEventTap, event)


def press_key_names(key_names):
    key_codes = [MAC_KEY_CODES[key] for key in key_names]
    has_left_up = LEFT_UP_KEY in key_names
    for key_code in key_codes:
        tap_key_code(key_code, True)
    sleep(INSERT_PRESS_HOLD if has_left_up else PRESS_HOLD)
    for key_code in reversed(key_codes):
        tap_key_code(key_code, False)
    if INSERT_SECOND_PULSE and has_left_up:
        sleep(INSERT_SECOND_PULSE_DELAY)
        tap_key_code(MAC_KEY_CODES[LEFT_UP_KEY], True)
        sleep(INSERT_PRESS_HOLD)
        tap_key_code(MAC_KEY_CODES[LEFT_UP_KEY], False)


def focus_chiaki():
    subprocess.run(
        ["osascript", "-e", 'tell application "chiaki-ng" to activate'],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def find_chiaki_content_region():
    windows = CGWindowListCopyWindowInfo(kCGWindowListOptionOnScreenOnly, kCGNullWindowID)
    candidates = []
    for window in windows:
        owner = window.get("kCGWindowOwnerName", "")
        if "chiaki" not in owner.lower():
            continue
        bounds = window.get("kCGWindowBounds", {})
        width = int(bounds.get("Width", 0))
        height = int(bounds.get("Height", 0))
        if width <= 0 or height <= 0:
            continue
        pid = int(window.get("kCGWindowOwnerPID", 0))
        candidates.append((width * height, bounds, pid))

    if not candidates:
        raise RuntimeError("Could not find a visible Chiaki-ng window.")

    _, bounds, pid = max(candidates)
    global TARGET_PID
    TARGET_PID = pid
    left = int(bounds["X"])
    top = int(bounds["Y"])
    width = int(bounds["Width"])
    height = int(bounds["Height"])

    # The app window includes the macOS title bar. For a 1080p stream, the
    # content area is usually exactly the bottom 1080 pixels of the window.
    if height > EXPECTED_HEIGHT:
        top += height - EXPECTED_HEIGHT
        height = EXPECTED_HEIGHT

    return {"left": left, "top": top, "width": width, "height": height}


def song_name_candidates(song_name):
    name = song_name.strip().replace("’", "'").lower()
    compact = re.sub(r"\s+", "_", name)
    yield compact.replace("'", ".").replace("?", "").replace("!", "")
    yield re.sub(r"[^a-z0-9]+", "_", name).strip("_")
    yield compact


def resolve_song_path(song_name):
    candidates = []
    for stem in song_name_candidates(song_name):
        path = SONGS_DIR / f"{stem}.csv"
        candidates.append(str(path))
        if path.exists():
            return path

    available = ", ".join(sorted(path.stem for path in SONGS_DIR.glob("*.csv")))
    raise FileNotFoundError(
        f"Could not find CSV for {song_name!r}. Tried: {', '.join(candidates)}. "
        f"Available songs: {available}"
    )


def load_song_plan(song_name):
    path = resolve_song_path(song_name)
    start_delay = 0
    event_offset = 0
    events = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for i, line in enumerate(csv.reader(f)):
            if i == 0:
                continue
            if len(line) < 3:
                continue
            line = [value.strip() for value in line[:3]]
            hand, note, post_delay = line
            if hand == "S":
                start_delay = float(post_delay)
                continue
            if hand == "L":
                targets = [f"L_{note}"]
            elif hand == "R":
                targets = [f"R_{note}"]
            elif hand == "B":
                left, right = note.split("-")
                targets = [f"L_{left}", f"R_{right}"]
            else:
                continue
            keys = []
            for target in targets:
                keys.extend(DIRECTION_KEYS[target])
            events.append(
                {
                    "targets": targets,
                    "keys": list(dict.fromkeys(keys)),
                    "post_delay": float(post_delay),
                    "offset": event_offset,
                }
            )
            event_offset += float(post_delay)
    print(f"Loaded {len(events)} expected visual events from {path}")
    return {"path": path, "start_delay": start_delay, "events": events}


def load_expected_events(song_name):
    return load_song_plan(song_name)["events"]


def auto_start_song(start_delay):
    print("Pressing Cross/Return to start the highlighted song.")
    press_key_names(["return"])
    wait_time = max(0, start_delay - START_WATCH_EARLY)
    if wait_time:
        print(
            f"Waiting {wait_time:.2f}s from CSV start delay "
            f"({start_delay:.2f}s, watching {START_WATCH_EARLY:.2f}s early)."
        )
        sleep(wait_time)


def tap_target(target_name, repeats=1):
    target_name = target_name.strip().upper()
    if target_name not in DIRECTION_KEYS:
        valid = ", ".join(sorted(DIRECTION_KEYS))
        raise ValueError(f"Unknown tap target {target_name!r}. Valid targets: {valid}")
    keys = DIRECTION_KEYS[target_name]
    for index in range(repeats):
        print(f"tap {index + 1}/{repeats}: {target_name} -> {keys}")
        press_key_names(keys)
        sleep(0.25)


class Checker:
    def __init__(self, press_delay, dump=False, expected_events=None, expected_start_offset=None):
        self.press_delay = press_delay
        self.dump = dump
        self.saved_debug = False
        self.targets = self.build_targets()
        self.targets_by_name = {target[0]: target for target in self.targets}
        self.pending_presses = []
        self.expected_events = expected_events
        self.expected_start_offset = expected_start_offset
        self.expected_start_time = None
        self.expected_index = 0
        self.next_expected_time = 0

    @staticmethod
    def build_targets():
        directions = [
            ("N", 0),
            ("NE", 45),
            ("E", 90),
            ("SE", 135),
            ("S", 180),
            ("SW", 225),
            ("W", 270),
            ("NW", 315),
        ]
        targets = []
        for hand, center in (("L", LEFT_CENTER), ("R", RIGHT_CENTER)):
            cx, cy = center
            for direction, angle_degrees in directions:
                cyan_points = []
                hot_points = []
                for angle_offset in range(-16, 17, 4):
                    angle = math.radians(angle_degrees + angle_offset)
                    for radius in range(70, 131, 8):
                        x = round(cx + math.sin(angle) * radius)
                        y = round(cy - math.cos(angle) * radius)
                        cyan_points.append((x, y))
                for angle_offset in range(-HOT_BAND_ANGLE_RANGE, HOT_BAND_ANGLE_RANGE + 1, HOT_BAND_ANGLE_STEP):
                    angle = math.radians(angle_degrees + angle_offset)
                    for radius in range(HOT_BAND_RADIUS_RANGE[0], HOT_BAND_RADIUS_RANGE[1] + 1, HOT_BAND_RADIUS_STEP):
                        x = round(cx + math.sin(angle) * radius)
                        y = round(cy - math.cos(angle) * radius)
                        hot_points.append((x, y))
                if hand == "L" and direction == "N":
                    for angle_offset in range(-LEFT_N_EXTRA_ANGLE_RANGE, LEFT_N_EXTRA_ANGLE_RANGE + 1, HOT_BAND_ANGLE_STEP):
                        angle = math.radians(angle_degrees + angle_offset)
                        for radius in range(HOT_BAND_RADIUS_RANGE[0] - 6, HOT_BAND_RADIUS_RANGE[1] + 8, HOT_BAND_RADIUS_STEP):
                            x = round(cx + math.sin(angle) * radius)
                            y = round(cy - math.cos(angle) * radius) + LEFT_N_EXTRA_Y_OFFSET
                            hot_points.append((x, y))
                targets.append([f"{hand}_{direction}", cyan_points, hot_points, 0, False])
        return targets

    def scale_targets(self, width, height, roi_left=0, roi_top=0):
        x_scale = width / EXPECTED_WIDTH
        y_scale = height / EXPECTED_HEIGHT
        for target in self.targets:
            target[1] = [(round(x * x_scale) - roi_left, round(y * y_scale) - roi_top) for x, y in target[1]]
            target[2] = [(round(x * x_scale) - roi_left, round(y * y_scale) - roi_top) for x, y in target[2]]

    def is_cyan_pixel(self, x, y):
        index = (y * self.width + x) * 4
        b = self.bgra[index]
        g = self.bgra[index + 1]
        r = self.bgra[index + 2]

        if self.dump and self.is_cyan_rgb(r, g, b):
            self.shot.raw[index] = 0
            self.shot.raw[index + 1] = 255
            self.shot.raw[index + 2] = 255

        return self.is_cyan_rgb(r, g, b)

    def is_hot_pixel(self, x, y):
        index = (y * self.width + x) * 4
        b = self.bgra[index]
        g = self.bgra[index + 1]
        r = self.bgra[index + 2]

        if self.dump and self.is_hot_rgb(r, g, b):
            self.shot.raw[index] = 255
            self.shot.raw[index + 1] = 255
            self.shot.raw[index + 2] = 0

        return self.is_hot_rgb(r, g, b)

    @staticmethod
    def is_hot_rgb(r, g, b):
        return r >= 205 and 95 <= g <= 230 and b <= 95 and (r - b) >= 130 and (g - b) >= 45

    @staticmethod
    def is_cyan_rgb(r, g, b):
        return b >= 165 and g >= 170 and r <= 190 and (b - r) >= 35 and (g - r) >= 20

    def check_target(self, target):
        name, cyan_points, hot_points, timestamp, active = target
        if self.cur_time - timestamp < DETECTION_COOLDOWN:
            return None

        cyan_matches = 0
        for x, y in cyan_points:
            if 0 <= x < self.width and 0 <= y < self.height and self.is_cyan_pixel(x, y):
                cyan_matches += 1

        hot_matches = 0
        for x, y in hot_points:
            if 0 <= x < self.width and 0 <= y < self.height and self.is_hot_pixel(x, y):
                hot_matches += 1

        if VISUAL_MODE == "cyan":
            triggered = cyan_matches >= MIN_CYAN_SAMPLES
            cleared = cyan_matches <= 0
        elif VISUAL_MODE == "both":
            triggered = cyan_matches >= MIN_CYAN_SAMPLES and hot_matches >= MIN_HOT_SAMPLES
            cleared = hot_matches <= RESET_HOT_SAMPLES
        else:
            triggered = hot_matches >= MIN_HOT_SAMPLES
            cleared = hot_matches <= RESET_HOT_SAMPLES

        if active and cleared:
            target[4] = False
            return None

        if not active and triggered:
            target[3] = self.cur_time
            target[4] = True
            return name
        if active and triggered and RETRIGGER_ACTIVE:
            target[3] = self.cur_time
            return name
        return None

    def queue_press(self, keys, delay=None):
        if delay is None:
            delay = self.press_delay
        press_time = self.cur_time + delay
        heapq.heappush(self.pending_presses, (press_time, keys))
        print(f"press in {delay:.3f}s: {keys}")

    def flush_due_presses(self):
        while self.pending_presses and self.pending_presses[0][0] <= self.cur_time:
            _, keys = heapq.heappop(self.pending_presses)
            press_key_names(keys)

    def check_expected_event(self):
        if not self.expected_events or self.expected_index >= len(self.expected_events):
            return []
        if self.cur_time < self.next_expected_time:
            return []

        event = self.expected_events[self.expected_index]
        ready_targets = []
        for target_name in event["targets"]:
            target = self.targets_by_name[target_name]
            _, cyan_points, hot_points, _, _ = target
            cyan_matches = 0
            for x, y in cyan_points:
                if 0 <= x < self.width and 0 <= y < self.height and self.is_cyan_pixel(x, y):
                    cyan_matches += 1
            hot_matches = 0
            for x, y in hot_points:
                if 0 <= x < self.width and 0 <= y < self.height and self.is_hot_pixel(x, y):
                    hot_matches += 1

            if VISUAL_MODE == "cyan":
                target_ready = cyan_matches >= MIN_CYAN_SAMPLES
            elif VISUAL_MODE == "both":
                target_ready = cyan_matches >= MIN_CYAN_SAMPLES and hot_matches >= MIN_HOT_SAMPLES
            else:
                target_ready = hot_matches >= MIN_HOT_SAMPLES

            ready_targets.append(target_ready)

        if len(ready_targets) == 1:
            visual_ready = ready_targets[0]
        elif EXPECTED_MULTI_MATCH == "all":
            visual_ready = all(ready_targets)
        else:
            visual_ready = any(ready_targets)

        if visual_ready:
            self.expected_index += 1
            self.next_expected_time = self.cur_time + max(EXPECTED_MIN_GATE, event["post_delay"] * EXPECTED_GATE_RATIO)
            print(
                f"expected {self.expected_index}/{len(self.expected_events)} "
                f"{'+'.join(event['targets'])} visual"
            )
            return event["keys"], self.press_delay

        if self.expected_start_time is not None and EXPECTED_FALLBACK:
            due_time = self.expected_start_time + event["offset"] - EXPECTED_FALLBACK_LEAD
            if self.cur_time >= due_time:
                self.expected_index += 1
                self.next_expected_time = self.cur_time + max(EXPECTED_MIN_GATE, event["post_delay"] * EXPECTED_GATE_RATIO)
                print(
                    f"expected {self.expected_index}/{len(self.expected_events)} "
                    f"{'+'.join(event['targets'])} fallback"
                )
                return event["keys"], 0

        return []

    def run(self, region):
        roi_left = max(0, min(LEFT_CENTER[0], RIGHT_CENTER[0]) - WHEEL_RADIUS - SEGMENT_SCAN_RADIUS - ROI_MARGIN)
        roi_top = max(0, min(LEFT_CENTER[1], RIGHT_CENTER[1]) - WHEEL_RADIUS - SEGMENT_SCAN_RADIUS - ROI_MARGIN)
        roi_right = min(EXPECTED_WIDTH, max(LEFT_CENTER[0], RIGHT_CENTER[0]) + WHEEL_RADIUS + SEGMENT_SCAN_RADIUS + ROI_MARGIN)
        roi_bottom = min(EXPECTED_HEIGHT, max(LEFT_CENTER[1], RIGHT_CENTER[1]) + WHEEL_RADIUS + SEGMENT_SCAN_RADIUS + ROI_MARGIN)
        capture_region = {
            "left": region["left"] + roi_left,
            "top": region["top"] + roi_top,
            "width": roi_right - roi_left,
            "height": roi_bottom - roi_top,
        }

        with MSS() as sct:
            self.scale_targets(region["width"], region["height"], roi_left, roi_top)
            previous_time = perf_counter()
            frame_count = 0
            fps_time = perf_counter()
            print(f"Watching Chiaki-ng region: {region}")
            print(f"Capturing wheel ROI: {capture_region}")
            print(
                f"Visual settings: delay={self.press_delay:.3f}s "
                f"cooldown={DETECTION_COOLDOWN:.3f}s min_hot={MIN_HOT_SAMPLES} "
                f"min_cyan={MIN_CYAN_SAMPLES} "
                f"reset_hot={RESET_HOT_SAMPLES} mode={VISUAL_MODE} "
                f"retrigger_active={RETRIGGER_ACTIVE} target_pid={TARGET_PID} "
                f"expected_gate_ratio={EXPECTED_GATE_RATIO:.2f} "
                f"expected_min_gate={EXPECTED_MIN_GATE:.3f}s "
                f"expected_multi_match={EXPECTED_MULTI_MATCH} "
                f"expected_fallback_lead={EXPECTED_FALLBACK_LEAD:.3f}s "
                f"left_up_key={LEFT_UP_KEY} "
                f"insert_hold={INSERT_PRESS_HOLD:.3f}s "
                f"insert_second_pulse={INSERT_SECOND_PULSE}"
            )
            if self.expected_events:
                print("Hybrid mode: CSV controls note order; screen timing controls when each expected note fires.")
                if self.expected_start_offset is not None:
                    self.expected_start_time = perf_counter() + self.expected_start_offset
                    print(
                        f"CSV fallback timeline enabled: first note due in "
                        f"{self.expected_start_offset:.2f}s"
                    )
            print("Press Ctrl-C to stop.")
            while True:
                self.shot = sct.grab(capture_region)
                self.bgra = self.shot.bgra
                self.width = self.shot.size.width
                self.height = self.shot.size.height
                self.cur_time = perf_counter()
                self.flush_due_presses()
                frame_count += 1
                if self.cur_time - fps_time >= 2:
                    fps = frame_count / (self.cur_time - fps_time)
                    print(f"capture fps: {fps:.1f}")
                    frame_count = 0
                    fps_time = self.cur_time

                detected = []
                detected_delay = self.press_delay
                if self.expected_events:
                    result = self.check_expected_event()
                    if result:
                        detected, detected_delay = result
                else:
                    for target in self.targets:
                        name = self.check_target(target)
                        if name:
                            detected.extend(DIRECTION_KEYS[name])

                if detected:
                    unique_keys = list(dict.fromkeys(detected))
                    self.queue_press(unique_keys, detected_delay)
                    elapsed_ms = int((self.cur_time - previous_time) * 1000)
                    previous_time = self.cur_time
                    print(f"{elapsed_ms} ms: {unique_keys}")
                    if self.dump and not self.saved_debug:
                        self.saved_debug = True
                        to_png(
                            self.shot.rgb,
                            self.shot.size,
                            level=sct.compression_level,
                            output="visual_debug.png",
                        )


def main():
    parser = argparse.ArgumentParser(description="Visual FF7 Rebirth piano autoplayer for Chiaki-ng on macOS.")
    parser.add_argument("--delay", type=float, default=DEFAULT_PRESS_DELAY, help="Seconds between visual detection and key press.")
    parser.add_argument("--dump", action="store_true", help="Save visual_debug.png with scanned pixels marked.")
    parser.add_argument("--song", help="Use CSV note order to accept only the next expected note.")
    parser.add_argument("--no-auto-start", action="store_true", help="Do not press Cross/Return before watching.")
    parser.add_argument("--tap", help="Tap one target such as L_N, L_NE, R_S, then exit.")
    parser.add_argument("--tap-repeats", type=int, default=1, help="Number of times to send --tap target.")
    args = parser.parse_args()

    try:
        region = find_chiaki_content_region()
        focus_chiaki()
        sleep(0.2)
        if args.tap:
            tap_target(args.tap, args.tap_repeats)
            return
        song_plan = load_song_plan(args.song) if args.song else None
        expected_events = song_plan["events"] if song_plan else None
        expected_start_offset = None
        if song_plan and not args.no_auto_start:
            auto_start_song(song_plan["start_delay"])
            expected_start_offset = min(START_WATCH_EARLY, song_plan["start_delay"])
        Checker(
            press_delay=args.delay,
            dump=args.dump,
            expected_events=expected_events,
            expected_start_offset=expected_start_offset,
        ).run(region)
    except KeyboardInterrupt:
        print("Stopped.")
        sys.exit(0)


if __name__ == "__main__":
    main()
