from __future__ import annotations

import copy
import datetime as dt
import os
import sys
import json
import threading
import time
import uuid
import math
import random
import copy
import inspect
import webbrowser
from functools import wraps
from pathlib import Path
from numbers import Real
import pandas as pd
from plotting import plot_df, plot_state_history

# from LogAnalyzer.LogAnalyzer.frontend.streamlit_app.api_client import get
import opcloud


ESSESNCES = ["physical", "informatical"]
AFFILIATIONS = ["systemic", "environmental"]


CORE_ATTRS = {
    "NAME": {"type": str, "card": "1", "semantics": "The name of the THING."},
    "ID": {"type": str, "card": "1", "default": lambda: str(uuid.uuid4()), "semantics": "The unique identifier of the THING."},
}


class THING:

    def __init__(self, **kwargs):
        if not hasattr(self, "REF_ATTRS"):
            self.REF_ATTRS = THING_ATTRS
        self.set(**kwargs)

    def set(self, **kwargs):

        for core_key in CORE_ATTRS:
            if not any(key.upper() == core_key for key in kwargs):
                if "default" in CORE_ATTRS[core_key]:
                    kwargs[core_key.lower()] = CORE_ATTRS[core_key]["default"]() if callable(CORE_ATTRS[core_key]["default"]) else CORE_ATTRS[core_key]["default"]

        for key, kdef in self.REF_ATTRS.items():
            if key.lower() not in kwargs and "default" in kdef:
                kwargs[key.lower()] = kdef["default"]() if callable(kdef["default"]) else kdef["default"]

        for key, value in kwargs.items():
            if key.upper() in self.REF_ATTRS:
                if value is not None:
                    if self.REF_ATTRS[key.upper()]["card"] == "*":
                        if not isinstance(value, list):
                            value = [value]
                        value = [v if isinstance(v, self.REF_ATTRS[key.upper()]["type"]) else self.REF_ATTRS[key.upper()]["type"](v) for v in value] if value else []
                    elif self.REF_ATTRS[key.upper()]["card"] == "1":
                        if isinstance(value, list):
                            if len(value) != 1:
                                raise ValueError(f"Expected a single value for key: {key}")
                            value = value[0]
                    setattr(self, key.upper(), value)
                
            else:
                if key.upper() in self.REF_ATTRS:
                    raise KeyError(f"Case mismatch for key: {key}")
                else:
                    raise KeyError(f"Unknown key: {key}")

    def append(self, **kwargs):
        for key, value in kwargs.items():
            if key.upper() in self.REF_ATTRS:
                if self.REF_ATTRS[key.upper()]["card"] != "*":
                    raise ValueError(f"Cannot append to non-list attribute: {key}")
                current_value = getattr(self, key.upper(), [])
                if not isinstance(current_value, list):
                    current_value = [current_value] if current_value is not None else []
                if not isinstance(value, list):
                    value = [value]
                setattr(self, key.upper(), current_value + value)
            else:
                raise KeyError(f"Unknown key: {key}")

    def get(self):
        
        d = {k: getattr(self, k) for k in self.REF_ATTRS if k in self.__dict__}
        for k,v in d.items():
            if isinstance(v, THING) and hasattr(v, "get"):
                d[k] = v.get()
            elif isinstance(v, list):
                d[k] = [item.get() if isinstance(item, THING) and hasattr(item, "get") else item for item in v]
            elif isinstance(v, dict):
                d[k] = {sub_k: sub_v.get() if isinstance(sub_v, THING) and hasattr(sub_v, "get") else sub_v for sub_k, sub_v in v.items()}
        return d

    def get_item(self, group, **kwargs):
        if group.upper() not in self.REF_ATTRS:
            raise KeyError(f"Unknown group: {group}")
        group_value = getattr(self, group.upper(), None)
        if group_value is None:
            return None
        for k,v in kwargs.items():
            if type(v) is not list:
                kwargs[k] = [v]
        if isinstance(group_value, list):
            match = [item for item in group_value if all(getattr(item, k.upper(), None) in v for k, v in kwargs.items())]
            if len(match) == 1:
                return match[0]            
            return match if match else None
        elif isinstance(group_value, THING):
            if all(getattr(group_value, k.upper(), None) in v for k, v in kwargs.items()):
                return group_value
            return None
        return None

import opcloud


class MODEL(THING):

    
    def __init__(self, **kwargs):
        self.REF_ATTRS = MODEL_ATTRS
        super().__init__(**kwargs)
        self.URL = opcloud.export_url(opcloud.construct_opcloud_url(self.ID))

    def load(self):        
        self.spec_info = opcloud.get_model_spec(self.URL)
        self.spec = opcloud.load_html_file(self.spec_info.get("destination"))

    def generate_pysys_code(self):
        """
        Generate PySYS code based on the loaded HTML specification.
        """
        if not hasattr(self, "spec"):
            raise ValueError("Specification not loaded. Call load() first.")

        
        # Implement the code generation logic here based on self.spec
        # This is a placeholder implementation
        return f"# PySYS code generated for model {self.ID}"

    

class STATE(THING):
    def __init__(self, **kwargs):
        """
        Represents a state that can optionally include a unit.
        Examples:  STATE(1500, "m"), STATE("apron")
        """
        self.REF_ATTRS = STATE_ATTRS
        super().__init__(**kwargs)


class OBJECT(THING):
    """
    Represents an object within the system.
    """
    def __init__(self, **kwargs):
        self.REF_ATTRS = OBJECT_ATTRS
        super().__init__(**kwargs)


def BEHAVIOR(behavior):
    """
    Decorator for user-defined behavior functions.
    Automatically provides:
    - caller locals as context
    - timing / duration measurement
    - optional logging
    """
    @wraps(behavior)
    def wrapper(model, *args, **kwargs):
        # ----------------------------
        # Retrieve caller locals
        # ----------------------------
        caller_locals = inspect.currentframe().f_back.f_locals
        process = caller_locals.get("self")  # PROCESS instance
        if process is None:
            raise ValueError("Cannot find calling PROCESS instance in caller frame")

        owner_obj = caller_locals.get("self_object", None) or (args[0] if args else None)
        context = caller_locals  # just return caller locals as context for now

        # Start timing
        start_time = dt.datetime.now()

        # Optional start logging
        if getattr(process, "verbose", True):
            print(f"[{start_time}] Starting process '{process.NAME}' (ID: {process.ID})")

        # Call user behavior
        kwargs = {**model, **context, **kwargs}
        result = behavior(*args, **kwargs)

        # End timing
        end_time = dt.datetime.now()
        duration = (end_time - start_time).total_seconds()

        # Optional end logging
        if getattr(process, "verbose", True):
            print(f"[{end_time}] Process '{process.NAME}' completed in {duration:.4f} seconds")

        return result

    return wrapper

class PROCESS(THING):
    """
    Represents a process within the system.
    """
    def __init__(self, **kwargs):
        self.REF_ATTRS = PROCESS_ATTRS
        super().__init__(**kwargs)
    
    def run(self, *args, **kwargs):        
        return self.BEHAVIOR(*args, **kwargs)
        
    def activate(self, *args, **kwargs):
        """Start or restart the process."""
        self.is_running = True
        # Reset results if needed
        self.results = None
        # Start thread if not alive
        if not self.thread or not self.thread.is_alive():
            self.thread = threading.Thread(target=self.run_cyclically,
                                            args=args, kwargs=kwargs, daemon=True)
            self.thread.start()
    
    def deactivate(self):
        """Stop the process loop without removing it from finished_procs."""
        self.is_running = False
        
    def run_cyclically(self, *args, **kwargs):
        while self.is_running:
            self.run(*args, **kwargs)
            time.sleep(getattr(self, "CYCLE", 1.0))  # default cycle 1 second
        


# defining a class SYSTEM that represents a system with a name and an ID. 
class SYSTEM(THING):
    
    # constructor method that initializes the SYSTEM object with a name and an ID. If no name is provided, it defaults to an empty string. 
    # If no ID is provided, it generates a unique ID using the uuid module.
    # the constructor's first parameter is always self, which refers to the instance of the class being created. 
    # This allows us to access and modify the instance's attributes and methods within the class.
    def __init__(self, **kwargs):
        self.REF_ATTRS = SYSTEM_ATTRS                
        super().__init__(**kwargs)
        # the constructor calls another method of the class which deactivates the system - we don't know how yet.
        # but this is a common pattern to separate concerns and behaviors - what vs how.
        self.deactivate()
                
    # a method that takes any number of keyword arguments and sets the corresponding attributes of the SYSTEM instance to the provided values.
    def set_inputs(self, **kwargs):
        for k,v in kwargs.items():
            self.INPUTS[k] = v

    def get_inputs(self, *keys):
        if keys:
            return {k: self.INPUTS.get(k) for k in keys if k in self.INPUTS}
        return {k: self.INPUTS.get(k) for k in self.INPUTS}
            
    # a method that returns a dictionary containing the attributes of the SYSTEM instance.
    # if the attributes parameter is provided, it filters the output to include only those attributes; otherwise, it returns all attributes.
    def provide_output(self, attributes=[]):
        return {k:v for k,v in self.__dict__.items() if k in attributes or attributes==[]}
    
    # a method that activates the system by setting its state to 'ON', starting a new thread to run the system's main loop, and setting the _running attribute to True.
    def activate(self, do=[{"func":print, "args":[], "kwargs":{}}], cycle=1.0, cycles=10):        
        self.set_inputs(state='ON', is_running=True, do=do, cycle=cycle, cycles=cycles)
        # a thread is created to run the system's main loop in the background.
        # a thread is a separate flow of execution that allows the program to perform multiple tasks concurrently. 
        # In this case, the thread will run the run() method of the SYSTEM class, which contains the main loop of the system.
        self.thread = threading.Thread(target=self.run, kwargs={"cycle": cycle, "cycles": cycles}, daemon=True)
        self.thread.start()       
        
    # a method that deactivates the system by setting its state to 'OFF' and setting the _running attribute to False, which will stop the main loop in the run() method.
    def deactivate(self):
        self.set_inputs(state='OFF', is_running=False)
        
    # a method that runs the main loop of the system. 
    # It takes a list of functions to execute (do) and a cycle time (cycle) as parameters. The loop continues to run as long as the _running attribute is True.
    def run(self, cycle=1.0, cycles=10):
        self.cycle = cycle
        cycle_count = 0
        while self.INPUTS.get('is_running', False) and (cycle_count < cycles):
            # runs the loop as long as the _running attribute is True. 
            # The getattr() function is used to safely access the _running attribute, providing a default value of False if it doesn't exist.
            self.pclock = time.time()
            print(f"{self.NAME} running cycle {cycle_count+1}/{cycles} at {self.pclock} milliseconds with cycle time {self.cycle} seconds.")
            # execute each function in the do list, passing each function its own arguments and keyword arguments. 
            for f in self.INPUTS.get('do', [{"func":print, "args":[], "kwargs":{}}]):
                r = f.get("func", print)(*f.get("args", []), **f.get("kwargs", {}))
                # if the return value of the function is a dictionary, it calls the get_input method to update the SYSTEM instance's attributes with the key-value pairs from the returned dictionary.
                if type(r) is dict:
                    self.set_inputs(**r)
                # the results of each step function are stored in the variable r, which can be used for further processing or analysis if needed.
            # the time.sleep() function is used to pause the execution of the loop for a duration calculated as the difference between the specified cycle time and the actual time taken for the current iteration of the loop.
            cycle_count+=1
            self.clock = time.time()
            elapsed = self.clock - self.pclock
            print(f"{elapsed=} idle={cycle - elapsed}")
            time.sleep(max(0, cycle - elapsed))


THING_ATTRS = {
    **CORE_ATTRS,
    "ESSENCE": {"type": str, "card": "1", "default": ESSESNCES[0], "semantics": "The essence of the THING."},
    "AFFILIATION": {"type": str, "card": "1", "default": AFFILIATIONS[0], "semantics": "The affiliation of the THING."},
    "PARTS": {"type": OBJECT, "card": "*", "semantics": "A list of OBJECT items that the parent THING consists of if it is an object"},
    "ATTRIBUTES": {"type": OBJECT, "card": "*", "semantics": "A list of OBJECT items that the parent THING exhibits."},
    "SUBPROCESSES": {"type": PROCESS, "card": "*", "semantics": "A list of PROCESS items that the parent THING consists of if it is a process."},
    "METHODS": {"type": PROCESS, "card": "*", "semantics": "A list of PROCESS items that the parent THING exhibits."},
    "ORGANS": {"type": OBJECT, "card": "*", "semantics": "A list of OBJECT items that the parent THING zooms into."},
    "STEPS": {"type": PROCESS, "card": "*", "semantics": "A list of PROCESS items that the parent THING zooms into."}
}

MODEL_ATTRS = {
    **CORE_ATTRS,
    "URL": {"type": str, "card": "1", "default": lambda id: opcloud.export_url(opcloud.construct_opcloud_url(id)), "semantics": "The URL of the MODEL."},
    "THINGS": {"type": THING, "card": "*", "semantics": "A list of THING items contained in the MODEL."},
}

OBJECT_ATTRS = {
    **THING_ATTRS,
    "STATES": {"type": STATE, "card": "*", "semantics": "A list of STATE items that the OBJECT can have."},
    "STATE": {"type": STATE, "card": "1", "semantics": "The current STATE of the OBJECT."}
}

PROCESS_ATTRS = {
    **THING_ATTRS,
    "CYCLE": {"type": float, "card": "1", "default": 1.0, "semantics": "The cycle time in seconds for the PROCESS to run cyclically."},
    "BEHAVIOR": {"type": callable, "card": "1", "default": print, "semantics": "The behavior function of the PROCESS."}
}

STATE_ATTRS = {
    **CORE_ATTRS,
    "VALUE": {"type": object, "card": "1", "semantics": "The value of the STATE."},
    "UNIT": {"type": str, "card": "1", "semantics": "The unit of the STATE, if applicable."}
}

SYSTEM_ATTRS = {
    **THING_ATTRS,
    "INPUTS": {"type": dict, "card": "1", "default": dict, "semantics": "A mapping of inputs to the SYSTEM."},
    "OUTPUTS": {"type": dict, "card": "1", "default": dict, "semantics": "A mapping of outputs from the SYSTEM."}
}


# --------------------------
# Baseline Scenario
# --------------------------
def SCENARIO(   System, 
                Environment,
                name = "Baseline Scenario",
                steps = [],
                freq = 1.0):
    """
    Generic scenario:
    """
    
    print(name)

    def stepwrap(step, System, Environment):

        print(f"Step {i}:")

        System, Environment = step(System, Environment)

        time.sleep(freq)
        
        return System, Environment

    results = []

    for i, step in enumerate(steps, start=1):
        System, Environment = stepwrap(step, System, Environment)        

        result = {
            "Step": i,

            "SystemState": System.get_item("ATTRIBUTES", name=STATE_VAR).STATE,
            "EnvironmentState": Environment.get_item("ATTRIBUTES", name=STATE_VAR).STATE
        }

        pprint(result, sort_dicts=False)
        results.append(result)

    pprint(results, sort_dicts=False)

    return results


       

# --------------------------
# Example usage
# --------------------------
STATE_VAR = 'Number'
def build_state_var_states(state_var_min=0, state_var_int=1, state_var_max=10):
    if not all(isinstance(value, Real) and not isinstance(value, bool)
               for value in (state_var_min, state_var_int, state_var_max)):
        raise ValueError("StateVarMin, StateVarInt, and StateVarMax must be numeric.")
    if state_var_int < 0:
        raise ValueError("StateVarInt must be zero or positive.")
    if state_var_max < state_var_min:
        raise ValueError("StateVarMax must be greater than or equal to StateVarMin.")
    if state_var_int == 0:
        return [state_var_min, state_var_max]
    values = []
    value = state_var_min
    while value <= state_var_max:
        precision = (
            len(str(state_var_int).split(".")[1].rstrip("0"))
            if "." in str(state_var_int) else 0
        )
        values.append(round(value, precision) if precision else int(value))
        value += state_var_int
    if not values or values[-1] != state_var_max:
        values.append(state_var_max)
    return values


STATE_VAR_STATES = build_state_var_states()
STATE_VAR_INT = 1


def rand_state(EnvStateVar='EnvState'):

    if STATE_VAR_INT == 0:
        new_env_state = random.uniform(
            STATE_VAR_STATES[0],
            STATE_VAR_STATES[-1],
        )
    else:
        new_env_state_idx = random.randint(0,len(STATE_VAR_STATES)-1)
        new_env_state = STATE_VAR_STATES[new_env_state_idx]

    return {EnvStateVar: new_env_state}


def complement_state(value):
    """Mirror a state across the configured state range."""
    if value is None or pd.isna(value):
        return None
    if not STATE_VAR_STATES:
        return value
    low = STATE_VAR_STATES[0]
    high = STATE_VAR_STATES[-1]
    return low + high - value




ENV_STATE_PATTERNS = (
    "none", "random", "ascend", "descend", "sin", "cos",
    "triangle", "rtriangle", "bell", "parabola", "wparabola",
)


def pattern_state(pattern="random", step=0, duration=10.0, env_freq=1.0,
                  parab_a=1.0, parab_b=0.0, parab_c=0.0,
                  EnvStateVar='EnvState'):
    """Generate an environment state for a named pattern at the current step."""
    if pattern is None:
        pattern = "random"
    pattern = str(pattern).lower()
    if pattern in ("none", "random"):
        return rand_state(EnvStateVar)
    if pattern not in ENV_STATE_PATTERNS:
        raise ValueError(
            f"EnvStatePattern must be one of: {', '.join(ENV_STATE_PATTERNS)}"
        )

    cycle_count = max(1, math.ceil(duration / env_freq))
    progress = min(step / max(cycle_count - 1, 1), 1.0)
    low = STATE_VAR_STATES[0]
    high = STATE_VAR_STATES[-1]
    middle = cycle_count // 2
    step_index = min(max(step, 0), max(cycle_count - 1, 0))

    if pattern == "ascend":
        value = low + progress * (high - low)
    elif pattern == "descend":
        value = high - progress * (high - low)
    elif pattern == "sin":
        value = (high + low) / 2 + (high - low) / 2 * math.sin(progress * 2 * math.pi)
    elif pattern == "cos":
        value = (high + low) / 2 + (high - low) / 2 * math.cos(progress * 2 * math.pi)
    elif pattern == "triangle":
        if step_index <= middle:
            value = low + step_index / max(middle, 1) * (high - low)
        else:
            value = high - (
                (step_index - middle) / max(cycle_count - 1 - middle, 1) * (high - low)
            )
    elif pattern == "rtriangle":
        if step_index <= middle:
            value = high - step_index / max(middle, 1) * (high - low)
        else:
            value = low + (
                (step_index - middle) / max(cycle_count - 1 - middle, 1) * (high - low)
            )
    elif pattern == "bell":
        distance = abs(step_index - middle) / max(middle, 1)
        value = low + (high - low) * math.exp(-(distance / 0.22) ** 2)
    elif pattern == "parabola":
        value = parab_a * progress * progress + parab_b * progress + parab_c
    elif pattern == "wparabola":
        value = parab_a * progress * progress + parab_b * progress + parab_c
    else:
        value = low
    value = min(high, max(low, value))
    if STATE_VAR_INT == 0:
        return {EnvStateVar: value}
    nearest = min(STATE_VAR_STATES, key=lambda state: abs(state - value))
    if "." in str(STATE_VAR_INT):
        precision = len(str(STATE_VAR_INT).split(".")[1].rstrip("0"))
        nearest = round(nearest, precision)
    return {EnvStateVar: nearest}


def get_states(Environment, Systems, EnvStateVar='EnvState', SysStateVar='SysState', print_result=False):

    if isinstance(Systems, (list, tuple)):
        result = {EnvStateVar: Environment.get_inputs().get(EnvStateVar)}
        for tracker in Systems:
            tracker_state_var = getattr(tracker, "STATE_VAR", SysStateVar)
            tracker_value = tracker.get_inputs().get(tracker_state_var)
            result[tracker_state_var] = tracker_value
    else:
        result = {
            EnvStateVar: Environment.get_inputs().get(EnvStateVar),
            SysStateVar: Systems.get_inputs().get(SysStateVar),
        }
    if print_result:
        pprint(result, sort_dicts=False)
    return result

def mirror_env_state(Environment, EnvStateVar='EnvState', SysStateVar='SysState'):

    r = {SysStateVar: -1}
    env_state = Environment.get_inputs().get(EnvStateVar)
    if env_state in STATE_VAR_STATES:
        new_sys_state = complement_state(env_state)
        r[SysStateVar] = new_sys_state

    return r




class DATAANALYZER(SYSTEM):
    """Separate SYSTEM thread that periodically rebuilds analysis output."""

    def __init__(self, analyze=None, frequency=1.0, duration=None, **kwargs):
        super().__init__(**kwargs)
        self.ANALYZE = analyze
        self.FREQUENCY = float(frequency) if frequency is not None else 0.0
        self.DURATION = duration

    def activate(self, *args, **kwargs):
        if self.ANALYZE is None:
            raise ValueError("DATAANALYZER requires an analyze callback.")
        if self.FREQUENCY <= 0:
            self.deactivate()
            return
        super().activate(
            do=[{"func": self.ANALYZE, "args": [], "kwargs": {}}],
            cycle=self.FREQUENCY,
            cycles=math.ceil(self.DURATION / self.FREQUENCY) if self.DURATION is not None else 10,
        )


def archive_attr(Obj, attr, attr_archive):
    inputs = Obj.get_inputs(attr, attr_archive)
    if attr not in inputs:
        return {}
    history = inputs.get(attr_archive, [])
    if not isinstance(history, list):
        raise TypeError(f"{attr_archive} must be a list.")
    entry = {attr: copy.deepcopy(inputs[attr]), "timestamp": time.time()}
    return {attr_archive: [*history, entry]}


def sampling_offsets(duration, interval):
    """Return sampling times including both zero and the duration endpoint."""
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Duration must be a positive finite number.")
    if not math.isfinite(interval) or interval <= 0:
        raise ValueError("Sampling interval must be a positive finite number.")
    return [i * interval for i in range(math.ceil(duration / interval))
            if i * interval < duration] + [duration]


def append_history_delta(history_df, ModelManager, Trackers, start_index=0,
                         EnvStateVar='EnvState', sys_freq=0.5, env_freq=1.0):
    """Append only newly archived environment and tracker rows."""
    try:
        from Demos import demo as demo_module
    except ImportError:
        demo_module = None
    manager_inputs = ModelManager.get_inputs()
    env_history = copy.deepcopy(manager_inputs.get(f"{EnvStateVar}_history", []))
    new_env_history = env_history[start_index:]
    if not new_env_history:
        return history_df, len(env_history)

    first_timestamp = env_history[0].get("timestamp") if env_history else None
    resolution = len(str(sys_freq).split(".")[-1].lstrip("0"))
    resolution = max(resolution, len(str(env_freq).split(".")[-1].lstrip("0")))
    rows = []
    for offset, env_entry in enumerate(new_env_history, start=start_index):
        row = {
            "timestamp": copy.deepcopy(env_entry.get("timestamp")),
        }
        timestamp = env_entry.get("timestamp")
        if isinstance(timestamp, Real) and isinstance(first_timestamp, Real):
            row["ts"] = round(timestamp - first_timestamp, resolution)
        else:
            row["ts"] = round(offset * env_freq, resolution)
        row[EnvStateVar] = copy.deepcopy(env_entry.get(EnvStateVar))
        hit_inputs = manager_inputs
        row["Hit"] = bool(hit_inputs.get("Hit", False))
        row["HitValue"] = copy.deepcopy(hit_inputs.get("HitValue", 0))

        normalized_tracker_states = []
        for tracker in Trackers:
            tracker_history = copy.deepcopy(
                manager_inputs.get(f"{tracker.STATE_VAR}_history", [])
            )
            tracker_entry = tracker_history[offset] if offset < len(tracker_history) else None
            tracker_state = (
                tracker_entry.get(tracker.STATE_VAR)
                if tracker_entry is not None else None
            )
            row[tracker.STATE_VAR] = copy.deepcopy(tracker_state)
            error_behavior = getattr(
                tracker,
                "ERROR_BEHAVIOR",
                getattr(demo_module, "tracker_error", None),
            )
            if error_behavior is None:
                error_behavior = lambda tracker, env_state, tracker_state: (
                    tracker_state - env_state
                    if isinstance(tracker_state, Real) and isinstance(env_state, Real)
                    else None
                )
            tracker_error_value = error_behavior(tracker, row[EnvStateVar], tracker_state)
            row[f"{tracker.NAME}_Error"] = tracker_error_value
            if isinstance(tracker_state, Real) and math.isfinite(tracker_state):
                if tracker.MODE == "direct":
                    normalized_tracker_states.append(
                        complement_state(tracker_state)
                    )
                else:
                    normalized_tracker_states.append(tracker_state)
        if normalized_tracker_states:
            aligned_mean = sum(normalized_tracker_states) / len(normalized_tracker_states)
            env_state = row[EnvStateVar]
            if isinstance(env_state, Real) and math.isfinite(env_state):
                row["StateMean"] = (aligned_mean + env_state) / 2
        rows.append(row)

    delta_df = pd.DataFrame(rows)
    combined_df = (
        pd.concat([history_df, delta_df], ignore_index=True)
        if not history_df.empty else delta_df
    )
    left_columns = [name for name in ("timestamp", "ts") if name in combined_df]
    combined_df = combined_df[
        left_columns + [name for name in combined_df.columns if name not in left_columns]
    ]
    return combined_df, len(env_history)


def build_history_frame(ModelManager, Trackers, EnvStateVar='EnvState', SysStateVar='SysState',
                        sys_freq=0.5, env_freq=1.0):
    """Build the current result dataframe from archived manager samples."""
    from Demos import demo as demo_module
    manager_inputs = ModelManager.get_inputs()
    env_history = copy.deepcopy(manager_inputs.get(f"{EnvStateVar}_history", []))
    history_df = pd.DataFrame(env_history)
    if not history_df.empty:
        history_df["Hit"] = bool(manager_inputs.get("Hit", False))
        history_df["HitValue"] = copy.deepcopy(manager_inputs.get("HitValue", 0))

    tracker_columns = []
    error_columns = []
    for tracker in Trackers:
        tracker_column = tracker.STATE_VAR
        tracker_history = copy.deepcopy(
            manager_inputs.get(f"{tracker_column}_history", [])
        )
        tracker_df = pd.DataFrame(tracker_history)
        if tracker_column not in tracker_df:
            continue
        history_df = history_df.join(tracker_df[[tracker_column]], how="left")
        tracker_columns.append(tracker_column)
        error_column = f"{tracker.NAME}_Error"
        error_behavior = getattr(
            tracker,
            "ERROR_BEHAVIOR",
            getattr(demo_module, "tracker_error", None),
        )
        if error_behavior is None:
            error_behavior = lambda tracker, env_state, tracker_state: (
                tracker_state - env_state
                if isinstance(tracker_state, Real) and isinstance(env_state, Real)
                else None
            )
        history_df[error_column] = [
            error_behavior(tracker, env_state, tracker_state)
            for env_state, tracker_state in zip(
                history_df[EnvStateVar], history_df[tracker_column]
            )
        ]
        error_columns.append(error_column)

    normalized_tracker_values = []
    for tracker in Trackers:
        if tracker.STATE_VAR not in history_df:
            continue
        if tracker.MODE == "direct":
            normalized = history_df[tracker.STATE_VAR].map(
                lambda value: complement_state(value)
                if isinstance(value, Real) and math.isfinite(value)
                else None
            )
        else:
            normalized = history_df[tracker.STATE_VAR]
        normalized_tracker_values.append(normalized)
    if normalized_tracker_values:
        normalized_frame = pd.concat(normalized_tracker_values, axis=1)
        aligned_mean = normalized_frame.apply(
            lambda row: row.dropna().mean() if row.dropna().size else None,
            axis=1,
        )
        history_df['StateMean'] = (
            aligned_mean + history_df[EnvStateVar]
        ).where(aligned_mean.notna(), None) / 2

    timestamp_columns = [f"timestamp_{EnvStateVar}", "timestamp"]
    existing_timestamp_columns = [
        column for column in timestamp_columns if column in history_df
    ]
    if existing_timestamp_columns:
        history_df['ts'] = history_df[existing_timestamp_columns].mean(axis=1)
        history_df['ts'] = history_df['ts'] - history_df['ts'].min()
        resolution = len(str(sys_freq).split(".")[-1].lstrip("0"))
        resolution = max(
            resolution,
            len(str(env_freq).split(".")[-1].lstrip("0")),
        )
        history_df['ts'] = history_df['ts'].apply(
            lambda value: round(value, resolution)
        )
    elif not history_df.empty:
        resolution = len(str(sys_freq).split(".")[-1].lstrip("0"))
        resolution = max(
            resolution,
            len(str(env_freq).split(".")[-1].lstrip("0")),
        )
        history_df['ts'] = [
            round(index * env_freq, resolution)
            for index in range(len(history_df))
        ]
    left_columns = [name for name in ("timestamp", "ts") if name in history_df]
    history_df = history_df[
        left_columns + [name for name in history_df.columns if name not in left_columns]
    ]
    return history_df, tracker_columns, error_columns


from pprint import pprint

def demo(**kwargs):
    global STATE_VAR_STATES, STATE_VAR_INT
    from Demos import demo as demo_module
    extra_trackers = kwargs.pop("ExtraTrackers", [])
    extra_direct_trackers = kwargs.pop("ExtraDirectTrackers", [])

    print(f"""
    This is a demo of the PYSYS scenario simulation.
    It demonstrates how the system and environment states evolve through a series of {len(STATE_VAR_STATES)} simulation steps.
    On each step:
        1. The environment state is randomly selected from the available states.
        2. Each tracker samples at a random offset, then follows directly or inverts.
    Note:
        - Tracker sampling offsets are random from zero to the system frequency.
        - Direct trackers add random noise up to NoiseMax; invert trackers can also set noise to zero.
        - The trackers and the environment run on individual concurrent threads.
    """)

    inputs = {}
    for k,v in DEMO_DEFAULTS.items():
        if k in kwargs:
            if k == "PlotFreq" and kwargs[k] is None:
                inputs[k] = None
            elif k == "PlotFreq" and str(kwargs[k]).lower() in ("none", ""):
                inputs[k] = None
            else:
                inputs[k] = type(v)(kwargs[k]) if not isinstance(kwargs[k], type(v)) else kwargs[k]
        elif kwargs.get("auto", "True") == "True":
            inputs[k] = v
        else:
            inputs[k] = type(DEMO_DEFAULTS[k])(input(f"Enter {k}, default={v}: ").strip() or v)

    for name in ("EnvFreq", "SysFreq"):
        if not math.isfinite(inputs[name]) or inputs[name] <= 0:
            raise ValueError(f"{name} must be a positive finite cycle interval.")
    if any(not isinstance(inputs[name], int) or isinstance(inputs[name], bool) or inputs[name] < 0
           for name in ("DirectTrackers", "InvertTrackers")):
        raise ValueError("DirectTrackers and InvertTrackers must be non-negative integers.")
    if (inputs["DirectTrackers"] + inputs["InvertTrackers"]
            + len(extra_trackers) + len(extra_direct_trackers) < 1):
        raise ValueError("At least one tracker is required.")
    if (not math.isfinite(inputs["OffsetMin"]) or not math.isfinite(inputs["OffsetMax"])
            or inputs["OffsetMin"] < 0 or inputs["OffsetMax"] < inputs["OffsetMin"]):
        raise ValueError("Offset bounds must satisfy 0 <= OffsetMin <= OffsetMax.")
    if (not math.isfinite(inputs["NoiseMin"]) or not math.isfinite(inputs["NoiseMax"])
            or inputs["NoiseMax"] < inputs["NoiseMin"]):
        raise ValueError("Noise bounds must satisfy NoiseMin <= NoiseMax.")
    STATE_VAR_STATES = build_state_var_states(
        inputs["StateVarMin"],
        inputs["StateVarInt"],
        inputs["StateVarMax"],
    )
    STATE_VAR_INT = inputs["StateVarInt"]
    pattern = "random" if inputs["EnvStatePattern"] is None else str(inputs["EnvStatePattern"]).lower()
    if pattern not in ENV_STATE_PATTERNS:
        raise ValueError(
            f"EnvStatePattern must be one of: {', '.join(ENV_STATE_PATTERNS)}"
        )
    plot_freq = inputs["PlotFreq"]
    if plot_freq is not None:
        if not math.isfinite(plot_freq) or plot_freq < 0:
            raise ValueError("PlotFreq must be None, zero, or a positive finite number.")
    for name in ("parab_a", "parab_b", "parab_c"):
        if not math.isfinite(inputs[name]):
            raise ValueError(f"{name} must be finite.")
    sample_interval = min(inputs["EnvFreq"], inputs["SysFreq"])
    sample_times = sampling_offsets(inputs["Duration"], sample_interval)
    
    StateVar1 = OBJECT(name=STATE_VAR, states=[STATE(name=f"St_{s}", id=str(uuid.uuid4())[:6], value=s) for s in STATE_VAR_STATES])
    Environment = SYSTEM(name='Environment', id='Env', affiliation=AFFILIATIONS[1], attributes=[StateVar1])
    TrackerCount = inputs["DirectTrackers"] + inputs["InvertTrackers"]
    TrackerModes = (["direct"] * inputs["DirectTrackers"] +
                    ["invert"] * inputs["InvertTrackers"])
    Trackers = demo_module.random_trackers(
        TrackerCount,
        affiliation=AFFILIATIONS[0],
        frequency=inputs["SysFreq"],
        offset_min=inputs["OffsetMin"],
        offset_max=inputs["OffsetMax"],
        noise_min=inputs["NoiseMin"],
        noise_max=inputs["NoiseMax"],
        modes=TrackerModes,
    )
    if extra_direct_trackers:
        Trackers.extend(extra_direct_trackers)
    if extra_trackers:
        Trackers.extend(extra_trackers)

    ModelManager = SYSTEM(name='ModelManager', id='MM', affiliation=AFFILIATIONS[1], attributes=[])
    ModelManager.set_inputs(Hit=False, HitValue=0)
    Environment.MODEL_MANAGER = ModelManager

    pprint(Environment.get(), sort_dicts=False)
    for tracker in Trackers:
        if not getattr(tracker, "STATE_VAR", None):
            tracker.STATE_VAR = f"{tracker.NAME}_State"
        tracker.set_inputs(**{tracker.STATE_VAR: None})
        pprint(tracker.get(), sort_dicts=False)

    for tracker in Trackers:
        tracker.deactivate()
    Environment.deactivate()

    # Activate the environment to randomly update its state and print it
    EnvStateVar = 'EnvState'
    SysStateVar = 'SysState'

    environment_step = {"value": 0}

    def pattern_environment_state():
        hit_inputs = ModelManager.get_inputs("Hit")
        if hit_inputs.get("Hit", False):
            return {EnvStateVar: 0}
        result = pattern_state(
            pattern=pattern,
            step=environment_step["value"],
            duration=inputs["Duration"],
            env_freq=inputs["EnvFreq"],
            parab_a=inputs["parab_a"],
            parab_b=inputs["parab_b"],
            parab_c=inputs["parab_c"],
            EnvStateVar=EnvStateVar,
        )
        environment_step["value"] += 1
        return result

    Environment.activate(do=[{"func": pattern_environment_state, "args":[], "kwargs":{}}],
                             cycle=inputs["EnvFreq"], 
                             cycles=math.ceil(inputs["Duration"]/inputs["EnvFreq"]))

    # Activate every tracker to mirror the environment state at its own offset.
    for tracker in Trackers:
        tracker.activate(
            do=[{"func": time.sleep, "args":[tracker.OFFSET], "kwargs":{}},
                {"func": getattr(tracker, "SAMPLE_BEHAVIOR", demo_module.tracker_sample),
                 "args":[Environment, tracker, EnvStateVar, tracker.STATE_VAR],
                 "kwargs":{}}],
            cycle=inputs["SysFreq"],
            cycles=math.ceil(inputs["Duration"]/inputs["SysFreq"]))

    sample_offsets = iter(sample_times)
    sample_start = None

    def wait_for_sample():
        nonlocal sample_start
        if sample_start is None:
            sample_start = time.monotonic() + sample_interval * 0.2
        deadline = sample_start + next(sample_offsets)
        time.sleep(max(0, deadline - time.monotonic()))

    # Sample on the manager's schedule without synchronizing the other threads.
    manager_actions = [
        {"func": wait_for_sample, "args": [], "kwargs": {}},
        {"func": get_states, "args": [Environment, Trackers, EnvStateVar, SysStateVar, True], "kwargs": {}},
        {"func": archive_attr, "args": [ModelManager, EnvStateVar, f"{EnvStateVar}_history"], "kwargs":{}},
    ]
    for tracker in Trackers:
        tracker_column = tracker.STATE_VAR
        manager_actions.append(
            {"func": archive_attr,
             "args": [ModelManager, tracker_column, f"{tracker_column}_history"],
             "kwargs":{}}
        )

    ModelManager.activate(do=manager_actions,
                          cycle=0,
                          cycles=len(sample_times))

    output_dir = Path(inputs["output_dir"]).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    run_timestamp = dt.datetime.now().strftime("%Y%m%dT%H%M%S")
    run_plot_name = f"{inputs['plot_name']}_{run_timestamp}"
    run_directory = output_dir / run_plot_name
    run_directory.mkdir(parents=True, exist_ok=True)
    run_csv_path = run_directory / f"{run_plot_name}.csv"
    y_ticks = STATE_VAR_STATES
    delta_state = {
        "history_df": pd.DataFrame(),
        "start_index": 0,
    }

    def update_analysis():
        history_df, consumed = append_history_delta(
            delta_state["history_df"],
            ModelManager,
            Trackers,
            delta_state["start_index"],
            EnvStateVar,
            inputs["SysFreq"], inputs["EnvFreq"],
        )
        delta_state["history_df"] = history_df
        delta_state["start_index"] = consumed
        if history_df.empty:
            return
        tracker_columns = [tracker.STATE_VAR for tracker in Trackers]
        error_columns = [f"{tracker.NAME}_Error" for tracker in Trackers]
        history_df.to_csv(run_csv_path, index=False)
        plot_series = {
            f"{EnvStateVar} ({pattern})": history_df[EnvStateVar].tolist(),
        }
        if 'StateMean' in history_df:
            plot_series['StateMean'] = history_df['StateMean'].tolist()
        plot_series.update({
            tracker_column: history_df[tracker_column].tolist()
            for tracker_column in tracker_columns
            if tracker_column in history_df
        })
        plot_series.update({
            error_column: history_df[error_column].tolist()
            for error_column in error_columns
            if error_column in history_df
        })
        hit_values = [
            value if hit else None
            for hit, value in zip(
                history_df["Hit"].tolist() if "Hit" in history_df else [False] * len(history_df),
                history_df["HitValue"].tolist() if "HitValue" in history_df else [0] * len(history_df),
            )
        ]
        plot_series["HitValue"] = hit_values
        plot_state_history(
            history_df["ts"].tolist(), plot_series,
            y_ticks=y_ticks,
            x_max=inputs["Duration"],
            output_dir=output_dir,
            plot_name=run_plot_name,
            fixed_name=True,
            open_browser=True,
        )

    DataAnalyzer = DATAANALYZER(
        name='DataAnalyzer',
        id='DataAnalyzer',
        analyze=update_analysis,
        frequency=0.0 if plot_freq in (None, 0) else plot_freq,
        duration=inputs["Duration"],
        affiliation=AFFILIATIONS[1],
    )
    if plot_freq not in (None, 0):
        DataAnalyzer.activate()

    ModelManager.thread.join()
    if getattr(DataAnalyzer, "thread", None):
        DataAnalyzer.deactivate()
        DataAnalyzer.thread.join(timeout=3)
    for tracker in Trackers:
        tracker.deactivate()
    Environment.deactivate()
    ModelManager.deactivate()
    update_analysis()
    if run_csv_path.is_file():
        webbrowser.open(run_csv_path.resolve().as_uri())
    final_history, _, _ = build_history_frame(
        ModelManager, Trackers, EnvStateVar, SysStateVar,
        inputs["SysFreq"], inputs["EnvFreq"],
    )
    pprint(final_history, sort_dicts=False)
    

DEMO_DEFAULTS = {"SysFreq": 0.5, "EnvFreq": 1.0, "Duration": 10.0,
                 "DirectTrackers": 1, "InvertTrackers": 1,
                 "OffsetMin": 0.0, "OffsetMax": 1.0,
                 "NoiseMin": 0.0, "NoiseMax": 0.1,
                 "PlotFreq": 0.0,
                 "EnvStatePattern": "random",
                 "StateVarMin": 0, "StateVarInt": 1, "StateVarMax": 10,
                 "parab_a": 1.0, "parab_b": 0.0, "parab_c": 0.0,
                 "auto": "True", "output_dir": "Results", "plot_name": "TrackerResults_"}

if __name__ == "__main__":
    from Demos import demo as demo_module

    raw_args = sys.argv[1:]
    selector = None
    for item in raw_args:
        if item.startswith("Demo="):
            selector = item.split("=", 1)[1].strip().replace("\\", "/")
            break

    if not selector or selector.lower() in ("demo", "demo.py", "demos/demo.py"):
        demo_module.main(**demo_module.parse_cli_args(raw_args))
    else:
        import importlib
        module_path = selector
        while module_path.startswith("./") or module_path.startswith("Demos/"):
            module_path = module_path[2:] if module_path.startswith("./") else module_path[len("Demos/"):]
        module_name = ".".join(
            module_path.replace("/", ".").removesuffix(".py").split(".")
        )
        if not module_name.startswith("Demos."):
            module_name = f"Demos.{module_name}"
        try:
            selected_module = importlib.import_module(module_name)
        except (ImportError, ModuleNotFoundError) as exc:
            raise ValueError(f"Unknown Demo module: {selector}") from exc
        selected_module.main(
            **selected_module.parse_cli_args(
                raw_args,
                defaults=selected_module.DEMO_DEFAULTS,
            )
        )
