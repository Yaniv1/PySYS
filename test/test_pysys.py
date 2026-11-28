import unittest
import threading
import tempfile
import os
import xml.etree.ElementTree as ET
from unittest.mock import patch
from pathlib import Path

import pandas as pd
import plotting
import pysys


class AttributeMetadataTests(unittest.TestCase):
    def test_metadata_contains_class_objects(self):
        self.assertIs(pysys.MODEL_ATTRS["THINGS"]["type"], pysys.THING)
        for key in ("PARTS", "ATTRIBUTES", "ORGANS"):
            with self.subTest(key=key):
                self.assertIs(pysys.THING_ATTRS[key]["type"], pysys.OBJECT)
                self.assertIs(pysys.OBJECT_ATTRS[key]["type"], pysys.OBJECT)
                self.assertIs(pysys.PROCESS_ATTRS[key]["type"], pysys.OBJECT)
        for key in ("SUBPROCESSES", "METHODS", "STEPS"):
            with self.subTest(key=key):
                self.assertIs(pysys.THING_ATTRS[key]["type"], pysys.PROCESS)
                self.assertIs(pysys.OBJECT_ATTRS[key]["type"], pysys.PROCESS)
                self.assertIs(pysys.PROCESS_ATTRS[key]["type"], pysys.PROCESS)
        for key in ("STATE", "STATES"):
            self.assertIs(pysys.OBJECT_ATTRS[key]["type"], pysys.STATE)

    def test_subclasses_use_their_own_metadata(self):
        state = pysys.STATE(NAME="ready", VALUE=1)
        process = pysys.PROCESS(NAME="run", CYCLE=2.0)
        obj = pysys.OBJECT(NAME="item", STATES=[state], METHODS=[process])
        model = pysys.MODEL(NAME="model", ID="example", THINGS=[obj])
        system = pysys.SYSTEM(NAME="system")

        self.assertIs(state.REF_ATTRS, pysys.STATE_ATTRS)
        self.assertIs(process.REF_ATTRS, pysys.PROCESS_ATTRS)
        self.assertIs(obj.REF_ATTRS, pysys.OBJECT_ATTRS)
        self.assertIs(model.REF_ATTRS, pysys.MODEL_ATTRS)
        self.assertIs(system.REF_ATTRS, pysys.SYSTEM_ATTRS)
        self.assertIs(obj.STATES[0], state)
        self.assertIs(obj.METHODS[0], process)
        self.assertIs(model.THINGS[0], obj)
        self.assertEqual(model.URL, "https://opcloud.systems/load/example?export-html=true")

    def test_thing_uses_thing_metadata(self):
        part = pysys.OBJECT(NAME="part")
        thing = pysys.THING(NAME="parent", PARTS=[part])
        self.assertIs(thing.REF_ATTRS, pysys.THING_ATTRS)
        self.assertIs(thing.PARTS[0], part)


class ArchiveTests(unittest.TestCase):
    def test_sampling_schedule_includes_duration_endpoint(self):
        self.assertEqual(pysys.sampling_offsets(10, 1), list(range(11)))
        self.assertEqual(pysys.sampling_offsets(2.5, 1), [0, 1, 2, 2.5])
        self.assertEqual(pysys.sampling_offsets(0.5, 1), [0, 0.5])
        for duration, interval in ((0, 1), (10, 0), (float("inf"), 1)):
            with self.subTest(duration=duration, interval=interval), self.assertRaises(ValueError):
                pysys.sampling_offsets(duration, interval)

    def test_demo_records_endpoint_with_nondivisible_interval(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "history.csv"
            with patch("builtins.input", side_effect=["0.1", "0.1", "0.25"]), \
                 patch.object(pysys, "plot_state_history", wraps=plotting.plot_state_history) as plot, \
                 patch.object(plotting.webbrowser, "open", return_value=True) as browser, \
                 patch.object(pysys.random, "randint", return_value=4):
                pysys.demo(output_dir=directory)
            csv_files = list(Path(directory).glob("**/*.csv"))
            self.assertEqual(len(csv_files), 1)
            frame = pd.read_csv(csv_files[0])
            self.assertEqual(len(frame), 4)
            self.assertLess(frame["ts"].iloc[-1], 0.4)
            self.assertGreaterEqual(frame["ts"].iloc[-1], 0.23)
            self.assertEqual(len(plot.call_args.args[0]), len(frame))
            self.assertEqual(plot.call_args.kwargs["output_dir"], Path(directory).resolve())
            files = list(Path(directory).glob("*.svg"))
            self.assertEqual(len(files), 1)
            ET.parse(files[0])
            browser.assert_called_once_with(files[0].resolve().as_uri())

    def test_archives_previous_inputs_across_cycles(self):
        manager = pysys.SYSTEM(name="manager")
        self.assertEqual(pysys.archive_attr(manager, "EnvState", "EnvState_history"), {})
        with patch.object(pysys.time, "time", side_effect=[100.0, 101.0]):
            for value in (8, 4):
                manager.set_inputs(EnvState=value)
                manager.set_inputs(**pysys.archive_attr(manager, "EnvState", "EnvState_history"))
        self.assertEqual(manager.get_inputs()["EnvState_history"], [
            {"EnvState": 8, "timestamp": 100.0},
            {"EnvState": 4, "timestamp": 101.0},
        ])

    def test_explicit_none_is_archived(self):
        manager = pysys.SYSTEM(name="manager")
        manager.set_inputs(SysState=None)
        with patch.object(pysys.time, "time", return_value=123.0):
            history = pysys.archive_attr(manager, "SysState", "SysState_history")
        self.assertEqual(history, {"SysState_history": [{"SysState": None, "timestamp": 123.0}]})

    def test_archived_mutable_values_are_snapshots(self):
        manager = pysys.SYSTEM(name="manager")
        value = {"items": [1]}
        manager.set_inputs(EnvState=value)
        history = pysys.archive_attr(manager, "EnvState", "EnvState_history")
        value["items"].append(2)
        self.assertEqual(history["EnvState_history"][0]["EnvState"], {"items": [1]})

    def test_non_list_history_is_rejected(self):
        manager = pysys.SYSTEM(name="manager")
        manager.set_inputs(EnvState=1, EnvState_history="invalid")
        with self.assertRaisesRegex(TypeError, "EnvState_history must be a list"):
            pysys.archive_attr(manager, "EnvState", "EnvState_history")

    def test_manager_archives_previous_sample_each_cycle(self):
        manager = pysys.SYSTEM(name="manager")
        samples = iter(({"EnvState": 8, "SysState": 1}, {"EnvState": 4, "SysState": 5},
                        {"EnvState": 3, "SysState": 6}))
        manager.activate(
            do=[
                {"func": pysys.archive_attr, "args": [manager, "EnvState", "EnvState_history"]},
                {"func": pysys.archive_attr, "args": [manager, "SysState", "SysState_history"]},
                {"func": lambda: next(samples)},
            ],
            cycle=0,
            cycles=3,
        )
        manager.thread.join(timeout=3)
        self.assertFalse(manager.thread.is_alive())
        inputs = manager.get_inputs()
        self.assertEqual([x["EnvState"] for x in inputs["EnvState_history"]], [8, 4])
        self.assertEqual([x["SysState"] for x in inputs["SysState_history"]], [1, 5])
        self.assertEqual((inputs["EnvState"], inputs["SysState"]), (3, 6))

    def test_final_archive_includes_tenth_sample(self):
        manager = pysys.SYSTEM(name="manager")
        samples = iter({"EnvState": i, "SysState": 9 - i} for i in range(10))
        manager.activate(
            do=[
                {"func": pysys.archive_attr, "args": [manager, "EnvState", "EnvState_history"]},
                {"func": pysys.archive_attr, "args": [manager, "SysState", "SysState_history"]},
                {"func": lambda: next(samples)},
            ],
            cycle=0,
            cycles=10,
        )
        manager.thread.join(timeout=3)
        self.assertFalse(manager.thread.is_alive())
        for name in ("EnvState", "SysState"):
            manager.set_inputs(**pysys.archive_attr(manager, name, f"{name}_history"))
        inputs = manager.get_inputs()
        self.assertEqual([entry["EnvState"] for entry in inputs["EnvState_history"]], list(range(10)))
        self.assertEqual([entry["SysState"] for entry in inputs["SysState_history"]], list(reversed(range(10))))
 

class TrackerTests(unittest.TestCase):
    def test_fractional_parabola_moves_instead_of_clamping(self):
        pysys.STATE_VAR_STATES = pysys.build_state_var_states(0, 0.1, 10)
        pysys.STATE_VAR_INT = 0.1
        values = [
            pysys.pattern_state(
                "parabola",
                step=i,
                duration=20.0,
                env_freq=0.5,
                parab_a=-1,
                parab_b=0,
                parab_c=10,
            )["EnvState"]
            for i in range(0, 41, 10)
        ]
        self.assertEqual(values, [10.0, 9.9, 9.7, 9.4, 9.0])
        pysys.STATE_VAR_STATES = pysys.build_state_var_states()
        pysys.STATE_VAR_INT = 1

    def test_canonical_parabola_coefficients(self):
        start = pysys.pattern_state(
            "parabola", step=0, duration=10.0, env_freq=1.0,
            parab_a=1.0, parab_b=-2.0, parab_c=1.0,
        )
        middle = pysys.pattern_state(
            "parabola", step=5, duration=10.0, env_freq=1.0,
            parab_a=1.0, parab_b=-2.0, parab_c=1.0,
        )
        end = pysys.pattern_state(
            "parabola", step=10, duration=10.0, env_freq=1.0,
            parab_a=1.0, parab_b=-2.0, parab_c=1.0,
        )
        self.assertEqual(start["EnvState"], 1)
        self.assertEqual(middle["EnvState"], 0)
        self.assertEqual(end["EnvState"], 0)

    def test_parabola_environment_pattern(self):
        start = pysys.pattern_state("parabola", step=0, duration=10.0, env_freq=1.0)
        middle = pysys.pattern_state("parabola", step=5, duration=10.0, env_freq=1.0)
        end = pysys.pattern_state("parabola", step=10, duration=10.0, env_freq=1.0)
        self.assertEqual(start["EnvState"], 0)
        self.assertEqual(middle["EnvState"], 0)
        self.assertEqual(end["EnvState"], 1)

    def test_whole_parabola_environment_pattern(self):
        start = pysys.pattern_state("wparabola", step=0, duration=10.0, env_freq=1.0)
        middle = pysys.pattern_state("wparabola", step=5, duration=10.0, env_freq=1.0)
        end = pysys.pattern_state("wparabola", step=10, duration=10.0, env_freq=1.0)
        self.assertEqual(start["EnvState"], 0)
        self.assertEqual(middle["EnvState"], 0)
        self.assertEqual(end["EnvState"], 1)

    def test_zero_state_interval_returns_accurate_float_values(self):
        pysys.STATE_VAR_STATES = pysys.build_state_var_states(0, 0, 10)
        pysys.STATE_VAR_INT = 0
        state = pysys.pattern_state("sin", step=1, duration=10.0, env_freq=1.0)
        self.assertIsInstance(state["EnvState"], float)
        pysys.STATE_VAR_STATES = pysys.build_state_var_states()
        pysys.STATE_VAR_INT = 1

    def test_custom_state_var_range(self):
        self.assertEqual(
            pysys.build_state_var_states(0, 2, 10),
            [0, 2, 4, 6, 8, 10],
        )
        self.assertEqual(pysys.build_state_var_states(), list(range(11)))

    def test_state_mean_is_mean_of_tracker_errors(self):
        direct = pysys.TRACKER(mode="direct")
        direct.NAME = "Tracker_1"
        direct.STATE_VAR = "Tracker_1_State"
        invertor = pysys.TRACKER(mode="invert")
        invertor.NAME = "Invertor_1"
        invertor.STATE_VAR = "Invertor_1_State"
        manager = pysys.SYSTEM(name="manager")
        manager.set_inputs(
            EnvState_history=[{"EnvState": 5, "timestamp": 100.0}],
            Tracker_1_State_history=[{"Tracker_1_State": 6, "timestamp": 100.0}],
            Invertor_1_State_history=[{"Invertor_1_State": 4, "timestamp": 100.0}],
        )
        frame, _, _ = pysys.build_history_frame(
            manager, [direct, invertor], EnvStateVar="EnvState", env_freq=1.0, sys_freq=0.5,
        )
        self.assertEqual(frame["Tracker_1_Error"].tolist(), [1.0])
        self.assertEqual(frame["Invertor_1_Error"].tolist(), [-1])
        self.assertEqual(frame["StateMean"].tolist(), [4.5])

    def test_append_history_delta_preserves_and_appends_rows(self):
        manager = pysys.SYSTEM(name="manager")
        manager.set_inputs(EnvState_history=[
            {"EnvState": 4, "timestamp": 100.0},
        ])
        frame = pd.DataFrame()
        frame, consumed = pysys.append_history_delta(
            frame, manager, [], 0, "EnvState", 0.5, 1.0,
        )
        self.assertEqual(consumed, 1)
        self.assertEqual(frame["EnvState"].tolist(), [4])

        manager.set_inputs(EnvState_history=[
            {"EnvState": 4, "timestamp": 100.0},
            {"EnvState": 6, "timestamp": 101.0},
        ])
        frame, consumed = pysys.append_history_delta(
            frame, manager, [], consumed, "EnvState", 0.5, 1.0,
        )
        self.assertEqual(consumed, 2)
        self.assertEqual(frame["EnvState"].tolist(), [4, 6])

    def test_history_frame_uses_generic_timestamp_column(self):
        manager = pysys.SYSTEM(name="manager")
        manager.set_inputs(EnvState_history=[
            {"EnvState": 4, "timestamp": 100.0},
            {"EnvState": 6, "timestamp": 100.1},
            {"EnvState": 8, "timestamp": 100.2},
        ])
        frame, _, _ = pysys.build_history_frame(
            manager, [], EnvStateVar="EnvState", env_freq=1.0, sys_freq=0.5,
        )
        self.assertEqual(frame["ts"].tolist(), [0.0, 0.1, 0.2])

    def test_history_frame_always_adds_ts(self):
        manager = pysys.SYSTEM(name="manager")
        manager.set_inputs(EnvState_history=[
            {"EnvState": 4},
            {"EnvState": 6},
        ])
        frame, tracker_columns, error_columns = pysys.build_history_frame(
            manager, [], EnvStateVar="EnvState", env_freq=1.0, sys_freq=0.5,
        )
        self.assertIn("ts", frame.columns)
        self.assertEqual(frame["ts"].tolist(), [0.0, 1.0])
        self.assertEqual(tracker_columns, [])
        self.assertEqual(error_columns, [])

    def test_environment_patterns_endpoints_and_peaks(self):
        cases = (
            ("ascend", 0, 0),
            ("ascend", 10, 10),
            ("descend", 0, 10),
            ("descend", 10, 0),
            ("triangle", 5, 10),
            ("triangle", 10, 0),
            ("rtriangle", 0, 10),
            ("rtriangle", 5, 0),
            ("rtriangle", 9, 10),
            ("bell", 5, 10),
        )
        for pattern, step, expected in cases:
            with self.subTest(pattern=pattern, step=step):
                state = pysys.pattern_state(
                    pattern, step=step, duration=10.0, env_freq=1.0
                )
                self.assertEqual(state["EnvState"], expected)

    def test_random_environment_pattern_remains_supported(self):
        with patch.object(pysys.random, "randint", return_value=3):
            state = pysys.pattern_state("random", step=0)
        self.assertEqual(state, {"EnvState": 3})
        with patch.object(pysys.random, "randint", return_value=7):
            state = pysys.pattern_state(None, step=0)
        self.assertEqual(state, {"EnvState": 7})

    def test_sin_and_cos_environment_patterns_vary_in_state_range(self):
        sin_values = [
            pysys.pattern_state("sin", step=i, duration=10.0, env_freq=1.0)["EnvState"]
            for i in range(11)
        ]
        cos_values = [
            pysys.pattern_state("cos", step=i, duration=10.0, env_freq=1.0)["EnvState"]
            for i in range(11)
        ]
        self.assertGreater(max(sin_values), min(sin_values))
        self.assertGreater(max(cos_values), min(cos_values))
        self.assertLessEqual(max(sin_values), 10)
        self.assertGreaterEqual(min(sin_values), 0)

    def test_tracker_sampling_offset_is_bounded_by_frequency(self):
        with patch.object(pysys.random, "uniform", return_value=0.25) as uniform:
            offset = pysys.random_tracker_offset(0.5, 0.2, 0.8)
        self.assertEqual(offset, 0.25)
        uniform.assert_called_once_with(0.1, 0.4)

    def test_direct_tracker_uses_environment_plus_random_noise(self):
        environment = pysys.SYSTEM(name="Environment")
        environment.set_inputs(EnvState=4)
        tracker = pysys.TRACKER(mode="direct", noise_min=0.02, noise_max=0.1)
        tracker.STATE_VAR = "TrackerState"
        with patch.object(pysys.random, "uniform", return_value=0.075) as uniform:
            sample = pysys.tracker_sample(environment, tracker)
        self.assertEqual(sample, {"TrackerState": 4.075})
        uniform.assert_called_once_with(0.02, 0.1)

    def test_invert_tracker_complements_environment_without_noise(self):
        environment = pysys.SYSTEM(name="Environment")
        environment.set_inputs(EnvState=4)
        tracker = pysys.TRACKER(mode="invert", noise_max=0)
        tracker.STATE_VAR = "TrackerState"
        self.assertEqual(pysys.tracker_sample(environment, tracker),
                         {"TrackerState": 6})

    def test_direct_tracker_noise_may_be_negative(self):
        environment = pysys.SYSTEM(name="Environment")
        environment.set_inputs(EnvState=4)
        tracker = pysys.TRACKER(mode="direct", noise_min=-0.1, noise_max=-0.02)
        tracker.STATE_VAR = "TrackerState"
        with patch.object(pysys.random, "uniform", return_value=-0.075):
            sample = pysys.tracker_sample(environment, tracker)
        self.assertEqual(sample, {"TrackerState": 3.925})

    def test_invertor_error_is_relative_to_complement(self):
        tracker = pysys.TRACKER(mode="invert")
        self.assertAlmostEqual(pysys.tracker_error(tracker, env_state=4, tracker_state=6.2), 0.2)

    def test_direct_tracker_error_is_relative_to_environment(self):
        tracker = pysys.TRACKER(mode="direct")
        self.assertAlmostEqual(pysys.tracker_error(tracker, env_state=4, tracker_state=4.1), 0.1)

    def test_random_trackers_preserves_separate_modes(self):
        trackers = pysys.random_trackers(
            3, frequency=0.5, noise_max=0.1,
            modes=["direct", "invert", "direct"],
        )
        self.assertEqual([tracker.MODE for tracker in trackers],
                         ["direct", "invert", "direct"])
        self.assertEqual([tracker.NAME for tracker in trackers],
                         ["Tracker_1", "Invertor_1", "Tracker_2"])
        self.assertEqual([tracker.NOISE_MAX for tracker in trackers],
                         [0.1, 0.0, 0.1])
        self.assertTrue(all(0 <= tracker.OFFSET <= 0.5 for tracker in trackers))


class StateHistoryPlotTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        previous_cwd = os.getcwd()
        os.chdir(temp.name)
        self.addCleanup(os.chdir, previous_cwd)

    def test_svg_uses_responsive_root_size(self):
        with patch.object(plotting.webbrowser, "open", return_value=True):
            path = plotting.plot_state_history([0, 1], {"state": [1, 2]})
        root = ET.parse(path).getroot()
        self.assertEqual(root.attrib["width"], "100%")
        self.assertEqual(root.attrib["height"], "100%")

    def test_plot_filename_uses_timestamp_suffix(self):
        with patch.object(plotting.webbrowser, "open", return_value=True):
            path = plotting.plot_state_history(
                [0, 1], {"state": [1, 2]},
                output_dir="results", plot_name="plot",
            )
        stem = path.stem
        self.assertRegex(stem, r"^plot_\d{8}T\d{12}(?:_\d+)?$")

    def test_fixed_plot_name_overwrites_same_file(self):
        with patch.object(plotting.webbrowser, "open", return_value=True) as browser:
            first = plotting.plot_state_history(
                [0, 1], {"state": [1, 2]},
                output_dir="results", plot_name="run_plot", fixed_name=True,
            )
            second = plotting.plot_state_history(
                [0, 2], {"state": [2, 3]},
                output_dir="results", plot_name="run_plot", fixed_name=True,
                open_browser=False,
            )
        self.assertEqual(first, second)
        browser.assert_called_once()

    def test_fixed_x_max_preserves_full_duration_scale(self):
        with patch.object(plotting.webbrowser, "open", return_value=True):
            path = plotting.plot_state_history(
                [0, 2], {"state": [1, 2]},
                x_max=10.0,
                output_dir="results", plot_name="full_scale",
            )
        root = ET.parse(path).getroot()
        ns = "{http://www.w3.org/2000/svg}"
        labels = [node.text for node in root.iter(ns + "text")]
        self.assertIn("10", labels)

    def test_state_history_tick_count_is_bounded_for_dense_samples(self):
        timestamps = [index * 0.1 for index in range(101)]
        with patch.object(plotting.webbrowser, "open", return_value=True):
            path = plotting.plot_state_history(
                timestamps,
                {"state": [index for index in range(101)]},
            )
        root = ET.parse(path).getroot()
        ns = "{http://www.w3.org/2000/svg}"
        ticks = [node.text for node in root.iter(ns + "text")
                 if node.text in {str(timestamp) for timestamp in timestamps}]
        self.assertLessEqual(len(ticks), 11)

    def test_fixed_y_ticks_are_used(self):
        with patch.object(plotting.webbrowser, "open", return_value=True):
            path = plotting.plot_state_history(
                [0, 1], {"state": [4, 6]}, y_ticks=list(range(11)),
            )
        root = ET.parse(path).getroot()
        ns = "{http://www.w3.org/2000/svg}"
        labels = [node.text for node in root.iter(ns + "text")]
        for tick in range(11):
            self.assertIn(str(tick), labels)

    def test_fixed_y_ticks_ignore_error_value_range(self):
        with patch.object(plotting.webbrowser, "open", return_value=True):
            path = plotting.plot_state_history(
                [0, 1], {"error": [-2.25, 3.5]}, y_ticks=list(range(11)),
            )
        root = ET.parse(path).getroot()
        ns = "{http://www.w3.org/2000/svg}"
        labels = [node.text for node in root.iter(ns + "text")]
        for tick in range(-3, 11):
            if tick == -3 or tick == -2 or tick == -1:
                self.assertNotIn(str(tick), labels)
            else:
                self.assertIn(str(tick), labels)

    def test_series_points_include_hover_value_tooltips(self):
        with patch.object(plotting.webbrowser, "open", return_value=True):
            path = plotting.plot_state_history(
                [0, 1], {"temperature": [4.25, 6.5]},
            )
        root = ET.parse(path).getroot()
        ns = "{http://www.w3.org/2000/svg}"
        tooltips = [node.text for node in root.iter(ns + "title")]
        self.assertIn("temperature at 0: 4.25", tooltips)
        self.assertIn("temperature at 1: 6.5", tooltips)

    def test_tracker_state_and_error_use_matching_hues(self):
        with patch.object(plotting.webbrowser, "open", return_value=True):
            path = plotting.plot_state_history(
                [0, 1],
                {"Tracker_1_State": [4, 5], "Tracker_1_Error": [-0.1, 0.2]},
            )
        root = ET.parse(path).getroot()
        ns = "{http://www.w3.org/2000/svg}"
        lines = [
            node.attrib["stroke"]
            for node in root.iter(ns + "path")
            if node.attrib.get("fill") == "none" and node.attrib.get("stroke", "").startswith("#")
        ]
        self.assertGreaterEqual(len(set(lines)), 2)

    def test_legend_is_vertical_in_left_tenth(self):
        with patch.object(plotting.webbrowser, "open", return_value=True):
            path = plotting.plot_state_history(
                [0, 1],
                {"A": [1, 2], "B": [2, 1], "C": [3, 2]},
            )
        root = ET.parse(path).getroot()
        ns = "{http://www.w3.org/2000/svg}"
        legend_text = [node for node in root.iter(ns + "text")
                       if node.text in {"A", "B", "C"}]
        positions = [float(node.attrib["x"]) for node in legend_text]
        y_positions = [float(node.attrib["y"]) for node in legend_text]
        self.assertTrue(all(x < 100 for x in positions))
        self.assertTrue(y_positions[0] < y_positions[1] < y_positions[2])

    def test_plot_output_directories_and_unique_files(self):
        frame = pd.DataFrame({"time": [0, 1], "value": [1, 2]})
        with patch.object(plotting.webbrowser, "open", return_value=True):
            first = plotting.plot_state_history([0, 1], {"state": [1, 2]})
            second = plotting.plot_state_history([0, 1], {"state": [1, 2]})
            custom = plotting.plot_df(frame, "time", ["value"], output_dir=Path("custom") / "nested")
        self.assertEqual(first.parent, (Path.cwd() / "results").resolve())
        self.assertNotEqual(first, second)
        self.assertTrue(first.is_file() and second.is_file())
        self.assertEqual(custom.parent, (Path.cwd() / "custom" / "nested").resolve())
        self.assertTrue(custom.is_file())

    def test_unusable_output_directory_raises(self):
        path = Path("not-a-directory")
        path.write_text("existing", encoding="utf-8")
        with self.assertRaises(OSError):
            plotting.plot_state_history([0], {"state": [1]}, output_dir=path)

    def test_plots_both_histories_on_shared_elapsed_time_axis(self):
        with patch.object(plotting.webbrowser, "open", return_value=True) as open_browser:
            path = pysys.plot_state_history([100.0, 101.0, 102.0, 103.0], {
                "EnvState": [None, 8, None, 4], "SysState": [None, None, 1, None]})
        open_browser.assert_called_once_with(path.as_uri())
        root = ET.parse(path).getroot()
        ns = {"svg": "http://www.w3.org/2000/svg"}
        paths = root.findall(".//svg:path", ns)
        lines = {item.attrib["stroke"]: item.attrib["d"] for item in paths
                 if item.attrib.get("stroke") in ("#1565c0", "#c62828")
                 and item.attrib.get("fill") == "none"}
        self.assertEqual(lines["#1565c0"], "M 306.67 80.00 M 740.00 285.71")
        self.assertEqual(lines["#c62828"], "M 523.33 440.00")
        texts = [node.text for node in root.findall(".//svg:text", ns)]
        self.assertIn("EnvState", texts)
        self.assertIn("SysState", texts)
        self.assertIn("Timestamp (seconds)", texts)

    def test_state_history_ticks_match_actual_irregular_timestamps(self):
        ts = [1000.125, 1001.25, 1004.5]
        with patch.object(plotting.webbrowser, "open", return_value=True):
            path = pysys.plot_state_history(ts, {"State": [1, 2, 3]})
        root = ET.parse(path).getroot()
        ns = "{http://www.w3.org/2000/svg}"
        texts = {node.text: float(node.attrib["x"]) for node in root.iter(ns + "text")
                 if node.text in {str(t) for t in ts}}
        circles = list(root.iter(ns + "circle"))
        self.assertEqual(set(texts), {str(t) for t in ts})
        for timestamp, circle in zip(ts, circles):
            self.assertAlmostEqual(texts[str(timestamp)], float(circle.attrib["cx"]), places=2)
        self.assertLess(float(circles[1].attrib["cx"]) - float(circles[0].attrib["cx"]),
                        float(circles[2].attrib["cx"]) - float(circles[1].attrib["cx"]))

    def test_state_history_single_timestamp_does_not_invent_ticks(self):
        with patch.object(plotting.webbrowser, "open", return_value=True):
            path = pysys.plot_state_history([100.5], {"State": [1]})
        root = ET.parse(path).getroot()
        texts = [node.text for node in root.iter("{http://www.w3.org/2000/svg}text")]
        self.assertEqual(texts.count("100.5"), 1)

    def test_plot_df_multiple_series_and_missing_values(self):
        df = pd.DataFrame({"time": [10, 12, 15], "A": [1, None, 3],
                           "B": [3, 2, 1], "C": [2, 3, 4]})
        with patch.object(plotting.webbrowser, "open", return_value=True) as browser:
            path = pysys.plot_df(df, "time", ["A", "B", "C"])
        browser.assert_called_once_with(path.as_uri())
        root = ET.parse(path).getroot()
        ns = "{http://www.w3.org/2000/svg}"
        texts = [node.text for node in root.iter(ns + "text")]
        self.assertTrue({"time", "A", "B", "C", "10", "15"}.issubset(texts))
        lines = {node.attrib["stroke"]: node.attrib["d"] for node in root.iter(ns + "path")
                 if node.attrib.get("stroke") in ("#1565c0", "#c62828", "#2e7d32")
                 and node.attrib.get("fill") == "none"}
        self.assertEqual(lines["#1565c0"].count("M "), 2)
        self.assertEqual(lines["#c62828"].count("L "), 2)
        self.assertEqual(len(lines), 3)

    def test_plot_df_datetime_axis_and_single_point(self):
        df = pd.DataFrame({"when": pd.to_datetime(["2025-01-01T00:00:00Z"]),
                           "temperature": [42]})
        with patch.object(plotting.webbrowser, "open", return_value=True):
            path = pysys.plot_df(df, "when", ["temperature"])
        root = ET.parse(path).getroot()
        texts = [node.text for node in root.iter("{http://www.w3.org/2000/svg}text")]
        self.assertIn("when (seconds since 2025-01-01T00:00:00+00:00)", texts)

    def test_plot_df_invalid_inputs(self):
        df = pd.DataFrame({"x": [1, 2], "y": [2, 3]})
        with self.assertRaises(KeyError):
            pysys.plot_df(df, "x", ["missing"])
        with self.assertRaises(ValueError):
            pysys.plot_df(df, "x", [])
        with self.assertRaises(ValueError):
            pysys.plot_df(df.iloc[:0], "x", ["y"])
        with self.assertRaises(ValueError):
            pysys.plot_df(pd.DataFrame({"x": [None], "y": [1]}), "x", ["y"])
        with self.assertRaises(ValueError):
            pysys.plot_df(pd.DataFrame({"x": [1], "y": ["bad"]}), "x", ["y"])

    def test_empty_histories_report_error(self):
        with self.assertRaisesRegex(ValueError, "No state history"):
            pysys.plot_state_history([], {})

    def test_one_history_and_custom_name(self):
        with patch.object(plotting.webbrowser, "open", return_value=True):
            path = pysys.plot_state_history([7], {"temp<&": [42]})
        root = ET.parse(path).getroot()
        texts = [node.text for node in root.iter("{http://www.w3.org/2000/svg}text")]
        self.assertIn("temp<&", texts)

    def test_missing_values_break_step_line(self):
        with patch.object(plotting.webbrowser, "open", return_value=True):
            path = pysys.plot_state_history([1, 2, 3], {"EnvState": [1, None, 2]})
        root = ET.parse(path).getroot()
        paths = root.findall(".//{http://www.w3.org/2000/svg}path")
        line = next(p for p in paths if p.attrib.get("stroke") == "#1565c0"
                    and p.attrib.get("fill") == "none")
        self.assertEqual(line.attrib["d"].count("M "), 2)
        self.assertNotIn(" H ", line.attrib["d"])

    def test_invalid_values_and_timestamps_are_rejected(self):
        for ts, history in (([1], [float("inf")]), ([2, 1], [1, 2]), ([1, 2], [1])):
            with self.subTest(ts=ts, history=history), self.assertRaises(ValueError):
                pysys.plot_state_history(ts, {"EnvState": history})

    def test_browser_failure_reports_saved_path(self):
        with patch.object(plotting.webbrowser, "open", return_value=False):
            with self.assertRaisesRegex(RuntimeError, r"Could not open.*\.svg"):
                pysys.plot_state_history([1], {"EnvState": [1]})

    def test_state_mean_has_a_path_and_full_series(self):
        frame = pd.DataFrame({"ts": [100.0, 101.0, 102.0],
                              "EnvState": [2, 4, 6], "SysState": [7, 5, 3]})
        frame["StateMean"] = frame[["EnvState", "SysState"]].mean(axis=1)
        with patch.object(plotting.webbrowser, "open", return_value=True):
            path = pysys.plot_state_history(frame["ts"].tolist(), {
                name: frame[name].tolist() for name in ("EnvState", "SysState", "StateMean")
            })
        root = ET.parse(path).getroot()
        ns = "{http://www.w3.org/2000/svg}"
        self.assertIn("StateMean", [node.text for node in root.iter(ns + "text")])
        mean = next(node for node in root.iter(ns + "path")
                    if node.attrib.get("stroke") == "#2e7d32"
                    and node.attrib.get("fill") == "none")
        self.assertEqual(mean.attrib["d"].count("H "), 2)


class DemoModuleTests(unittest.TestCase):
    def test_demo_cli_parser_numeric_params(self):
        from Demos import demo
        params = demo.parse_cli_args([
            "Duration=20",
            "EnvFreq=0.5",
            "DirectTrackers=1",
            "Interceptors=1",
            "SpeedMin=0.5",
            "SpeedMax=1.5",
            "SpeedDist=2",
        ])
        self.assertEqual(params["Duration"], 20.0)
        self.assertEqual(params["EnvFreq"], 0.5)
        self.assertEqual(params["DirectTrackers"], 1)
        self.assertEqual(params["Interceptors"], 1)
        self.assertEqual(params["SpeedMin"], 0.5)
        self.assertEqual(params["SpeedMax"], 1.5)
        self.assertEqual(params["SpeedDist"], 2.0)

    def test_demo_cli_parser_omitted_tracker_counts(self):
        from Demos import demo
        params = demo.parse_cli_args(["DirectTrackers=1", "Interceptors=1"])
        self.assertEqual(params["DirectTrackers"], 1)
        self.assertEqual(params["InvertTrackers"], 0)
        self.assertEqual(params["Interceptors"], 1)

    def test_private_interception_defaults(self):
        from Demos.Private import interception
        self.assertEqual(interception.DEMO_DEFAULTS["Interceptors"], 1)
        self.assertEqual(interception.DEMO_DEFAULTS["DirectTrackers"], 1)


class SystemInputTests(unittest.TestCase):
    def test_initialization_and_independent_mappings(self):
        state_variable = pysys.OBJECT(name="Number")
        first = pysys.SYSTEM(name="Environment", id="Env", attributes=[state_variable])
        second = pysys.SYSTEM(name="Other")

        self.assertEqual(first.ID, "Env")
        self.assertEqual(first.get_inputs(), {"state": "OFF", "is_running": False})
        self.assertEqual(first.OUTPUTS, {})
        self.assertEqual(first.ATTRIBUTES, [state_variable])
        first.set_inputs(temperature=20)
        first.OUTPUTS["result"] = 1
        self.assertNotIn("temperature", second.INPUTS)
        self.assertEqual(second.OUTPUTS, {})

    def test_supplied_mappings_are_preserved_and_copied(self):
        inputs = {"temperature": 20}
        outputs = {"result": 1}
        system = pysys.SYSTEM(name="System", inputs=inputs, outputs=outputs)
        self.assertEqual(system.get_inputs("temperature"), {"temperature": 20})
        self.assertEqual(system.OUTPUTS, outputs)
        self.assertIsNot(system.INPUTS, inputs)
        self.assertIsNot(system.OUTPUTS, outputs)
        self.assertNotIn("state", inputs)

    def test_non_mapping_inputs_are_rejected(self):
        with self.assertRaisesRegex(TypeError, "INPUTS must be a dictionary"):
            pysys.SYSTEM(name="System", inputs=[1, 2])

    def test_activation_executes_actions_and_stores_results(self):
        system = pysys.SYSTEM(name="System")
        called = threading.Event()

        def action():
            called.set()
            return {"result": 42}

        system.activate(do=[{"func": action}], cycle=0, cycles=1)
        system.thread.join(timeout=3)
        self.assertFalse(system.thread.is_alive())
        self.assertTrue(called.is_set())
        self.assertEqual(system.get_inputs("state", "result"), {"state": "ON", "result": 42})
        system.deactivate()
        self.assertEqual(system.get_inputs("state", "is_running"), {"state": "OFF", "is_running": False})


if __name__ == "__main__":
    unittest.main()
