from __future__ import annotations

import sys
import math
import random
from pathlib import Path

PROJECT_DIRECTORY = Path(__file__).resolve().parent.parent
if str(PROJECT_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIRECTORY))

import pysys


DEMO_DEFAULTS = dict(pysys.DEMO_DEFAULTS)
DEMO_DEFAULTS["Demo"] = "Demos/demo.py"


TRACKER_MODES = ("direct", "invert")


def complement_state(value):
    low = pysys.STATE_VAR_STATES[0]
    high = pysys.STATE_VAR_STATES[-1]
    return low + high - value


class TRACKER(pysys.SYSTEM):
    def __init__(self, offset=0.0, mode="direct", noise_min=0.0,
                 noise_max=0.0, **kwargs):
        super().__init__(**kwargs)
        mode = str(mode).lower()
        if mode not in TRACKER_MODES:
            raise ValueError("mode must be 'direct' or 'invert'.")
        self.OFFSET = float(offset)
        self.MODE = mode
        self.NOISE_MIN = float(noise_min)
        self.NOISE_MAX = float(noise_max)


INVERTER = TRACKER
Invertor = INVERTER
Tracker = TRACKER


def random_tracker_offset(frequency=0.5, offset_min=0.0, offset_max=1.0):
    if not math.isfinite(frequency) or frequency <= 0:
        raise ValueError("frequency must be a positive finite number.")
    if not math.isfinite(offset_min) or not math.isfinite(offset_max):
        raise ValueError("offset bounds must be finite.")
    if offset_min < 0 or offset_max < offset_min:
        raise ValueError("offset bounds must satisfy 0 <= offset_min <= offset_max.")
    return random.uniform(offset_min * frequency, offset_max * frequency)


def tracker_sample(Environment, Tracker, EnvStateVar='EnvState',
                   TrackerStateVar='TrackerState'):
    env_state = Environment.get_inputs().get(EnvStateVar)
    if not isinstance(env_state, (int, float)) or not math.isfinite(float(env_state)):
        return {TrackerStateVar: None}
    tracker_value = complement_state(env_state) if Tracker.MODE == "invert" else env_state
    noise = (
        random.uniform(Tracker.NOISE_MIN, Tracker.NOISE_MAX)
        if Tracker.NOISE_MAX > Tracker.NOISE_MIN else Tracker.NOISE_MIN
    )
    return {TrackerStateVar: tracker_value + noise}


def tracker_error(Tracker, env_state, tracker_state):
    if (not isinstance(env_state, (int, float))
            or not isinstance(tracker_state, (int, float))
            or tracker_state is None):
        return None
    expected = complement_state(env_state) if Tracker.MODE == "invert" else env_state
    return tracker_state - expected


def random_trackers(count=2, frequency=0.5, offset_min=0.0, offset_max=1.0,
                    noise_min=0.0, noise_max=0.1, modes=None, **kwargs):
    if modes is None:
        modes = ["direct", "invert"]
    modes = list(modes)
    if len(modes) != count:
        raise ValueError("modes must contain one mode per tracker.")
    direct_index = 0
    invertor_index = 0
    trackers = []
    for mode in modes:
        if mode == "direct":
            direct_index += 1
            name = f"Tracker_{direct_index}"
        else:
            invertor_index += 1
            name = f"Invertor_{invertor_index}"
        tracker = TRACKER(
            name=name,
            id=name,
            offset=random_tracker_offset(frequency, offset_min, offset_max),
            mode=mode,
            noise_min=noise_min if mode == "direct" else 0.0,
            noise_max=noise_max if mode == "direct" else 0.0,
            **kwargs,
        )
        tracker.STATE_VAR = f"{name}_State"
        tracker.SAMPLE_INTERVAL = frequency
        tracker.SAMPLE_BEHAVIOR = tracker_sample
        trackers.append(tracker)
    return trackers


def parse_cli_args(argv=None, defaults=None):
    """Parse key=value CLI arguments using a demo default mapping."""
    defaults = dict(DEMO_DEFAULTS if defaults is None else defaults)
    argv = list(sys.argv[1:] if argv is None else argv)
    arg_dict = {}
    for item in argv:
        if "=" not in item:
            continue
        key, value = item.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key:
            continue
        if key == "Demo":
            continue
        if key in ("PlotFreq",) and value.lower() in ("none", ""):
            arg_dict[key] = None
        elif key in ("EnvStatePattern",) and value.lower() in ("none", ""):
            arg_dict[key] = None
        elif key in ("DirectTrackers", "InvertTrackers", "Interceptors"):
            arg_dict[key] = int(value)
        elif key in ("StateVarMin", "StateVarInt", "StateVarMax",
                     "NoiseMin", "NoiseMax", "OffsetMin", "OffsetMax",
                     "SysFreq", "EnvFreq", "Duration", "PlotFreq",
                     "Detect", "Speed", "SpeedMin", "SpeedMax", "SpeedDist",
                     "HitRadius", "parab_a", "parab_b", "parab_c"):
            arg_dict[key] = float(value)
        elif key in defaults:
            arg_dict[key] = type(defaults[key])(value)
        else:
            arg_dict[key] = value

    params = defaults.copy()
    params.update(arg_dict)
    tracker_keys = ("DirectTrackers", "InvertTrackers", "Interceptors")
    if any(key in arg_dict for key in tracker_keys):
        for key in tracker_keys:
            params.setdefault(key, 0)
            if key not in arg_dict:
                params[key] = 0
    return params


def demo(**kwargs):
    """Run the default environment/tracker demo."""
    params = parse_cli_args(defaults=DEMO_DEFAULTS, argv=[])
    params.update(kwargs)
    return pysys.demo(**params)


def main(**kwargs):
    """Main entry point for Demos/demo.py."""
    return demo(**kwargs)


if __name__ == "__main__":
    main(**parse_cli_args())
