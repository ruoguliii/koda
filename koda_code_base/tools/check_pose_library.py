"""Run with python -B tools/check_pose_library.py. Uses only temporary libraries."""
import json
import unittest
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

if __package__:
    from .pose_library import (BUILTINS, EYES, INPUT, LIMITS, PoseLibrary,
                               DEFAULT_LOOP_COUNT, MAX_LOOP_COUNT, VERSION)
else:
    from pose_library import (BUILTINS, EYES, INPUT, LIMITS, PoseLibrary,
                              DEFAULT_LOOP_COUNT, MAX_LOOP_COUNT, VERSION)


class LibraryTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "user" / "poses.json"
        self.library = PoseLibrary(self.path)
        self.full = dict.fromkeys(INPUT, 0.0)
        self.full.update(BUILTINS["微笑"])
        self.full.update(A_Gaze_Yaw=11.7, B_Blink_Upper=9.5, neck_pitch=2.5, jaw=12.0)
        self.frame = {"name": "微笑", "duration": 0.7, "angles": self.full}

    def test_expression_edit_rename_delete_restore(self):
        lib = self.library
        self.assertFalse(self.path.parent.exists())
        self.assertEqual(len(lib.expressions), 7)
        self.assertTrue(all(len(v) == 24 for v in lib.expressions.values()))
        self.assertEqual(lib.save_expression("  眨眼  ", self.full), "眨眼")
        self.assertEqual(lib.expressions["眨眼"], {k: self.full[k] for k in EYES})
        self.assertEqual(len(lib.expressions["眨眼"]), 32)
        self.assertIn("眨眼", self.path.read_text(encoding="utf8"))
        self.full["A_Gaze_Yaw"] = -1.3
        self.assertEqual(lib.expressions["眨眼"]["A_Gaze_Yaw"], 11.7)
        lib.save_expression("新笑容", self.full, previous="微笑")
        lib.save_expression("俏皮", lib.expressions["眨眼"], previous="俏皮")
        lib.delete_expression("中位")
        lib = PoseLibrary(self.path)
        self.assertNotIn("中位", lib.expressions)
        self.assertNotIn("微笑", lib.expressions)
        self.assertEqual(list(lib.expressions)[-2:], ["新笑容", "眨眼"])
        self.assertEqual(len(lib.expressions["俏皮"]), 32)
        lib.restore_builtins()
        self.assertEqual(list(lib.expressions), [*BUILTINS, "新笑容", "眨眼"])
        self.assertEqual(lib.expressions["俏皮"], BUILTINS["俏皮"])
        for key in list(lib.expressions):
            lib.delete_expression(key)
        self.assertEqual(PoseLibrary(self.path).expressions, {})

    def test_unlinked_frames_are_snapshots(self):
        lib = self.library
        lib.save_frames([self.frame, dict(self.frame, duration=30.0), dict(self.frame, duration=0.1)])
        self.full["jaw"] = 5
        lib.delete_expression("微笑")
        self.assertEqual(lib.frames[0]["angles"]["jaw"], 12)
        self.assertEqual(len(lib.frames[0]["angles"]), 46)
        self.assertEqual([f["duration"] for f in lib.frames], [0.7, 30, 0.1])
        self.assertEqual(lib.duration_ms, 30_100)
        self.assertEqual(PoseLibrary(self.path).frames, lib.frames)
        lib.save_frames([])
        self.assertEqual(PoseLibrary(self.path).frames, [])

    def test_save_updates_every_link_across_restarts_and_renames(self):
        lib = self.library
        lib.save_expression("眨眼", self.full)
        late = dict(self.full, jaw=1, neck_pitch=-6, left_knee_pitch=9)
        lib.save_frames([
            dict(self.frame, name="眨眼", expression="眨眼"),
            dict(self.frame, name="生气", expression="生气", duration=.3),
            dict(self.frame, name="片尾", expression="眨眼", duration=1.1, angles=late),
            dict(self.frame, name="眨眼", duration=.45),  # Same caption, independent pose.
        ], 7_500)
        lib = PoseLibrary(self.path)
        before = deepcopy(lib.frames)
        changed = dict.fromkeys(EYES, 0.)
        changed.update(A_Gaze_Yaw=-8, B_Blink_Lower=6, A_U4=.25)
        lib.save_expression("眨眼", changed, previous="眨眼")
        for i in (0, 2):
            self.assertEqual(lib.frames[i]["angles"], {**before[i]["angles"], **changed})
        self.assertEqual(lib.frames[1::2], before[1::2])
        self.assertEqual([f["duration"] for f in lib.frames], [.7, .3, 1.1, .45])
        self.assertEqual(json.loads(self.path.read_bytes())["frames"], lib.frames)
        lib.save_expression("轻眨", changed, previous="眨眼")
        loaded = PoseLibrary(self.path)
        self.assertEqual(loaded.duration_ms, 7_500)
        self.assertEqual([f.get("expression") for f in loaded.frames], ["轻眨", "生气", "轻眨", None])
        self.assertEqual([f["name"] for f in loaded.frames], ["轻眨", "生气", "片尾", "眨眼"])
        self.assertEqual(loaded.expressions["轻眨"], changed)
        self.assertNotIn("眨眼", loaded.expressions)
        loaded.save_expression("轻眨", self.full, previous="轻眨")
        self.assertEqual(loaded.frames[2]["angles"], late)

    def test_restore_and_delete_keep_timing_and_do_not_relink(self):
        lib = self.library
        lib.save_expression("微笑", self.full, previous="微笑")
        lib.save_frames([dict(self.frame, expression="微笑", duration=t) for t in (.7, 1.2)], 4_000)
        lib.restore_builtins()
        expected = {**self.full, **{k: BUILTINS["微笑"].get(k, 0.) for k in EYES}}
        for frame in lib.frames:
            self.assertEqual(frame["angles"], expected)
        lib.delete_expression("微笑")
        detached = [dict(self.frame, angles=expected, duration=t) for t in (.7, 1.2)]
        loaded = PoseLibrary(self.path)
        self.assertNotIn("微笑", loaded.expressions)
        self.assertEqual(loaded.frames, detached)
        loaded.save_expression("微笑", self.full)
        self.assertEqual(PoseLibrary(self.path).frames, detached)
        self.assertEqual(loaded.duration_ms, 4_000)

    def test_legacy_link_inference_and_source_priority(self):
        self.path.parent.mkdir(parents=True)
        for version in (1, 2):
            legacy = {"version": version, "expressions": BUILTINS,
                      "frames": [self.frame, dict(self.frame, name="姿态 02")]}
            if version == 2:
                legacy["duration_ms"] = 3_500
            raw = json.dumps(legacy).encode()
            self.path.write_bytes(raw)
            lib = PoseLibrary(self.path)
            self.assertEqual(self.path.read_bytes(), raw)
            self.assertEqual(lib.frames[0]["expression"], "微笑")
            self.assertEqual(lib.frames[0]["angles"]["A_Gaze_Yaw"], 0.)
            self.assertEqual(lib.frames[1], legacy["frames"][1])
            lib.save_expression("微笑", self.full, previous="微笑")
            saved = json.loads(self.path.read_bytes())
            self.assertEqual(saved["version"], VERSION)
            self.assertEqual(saved["duration_ms"], legacy.get("duration_ms", 700))
            self.assertEqual(saved["frames"][0], dict(self.frame, expression="微笑"))
            # On read, the source expression wins over stale linked eye angles.
            saved["expressions"]["微笑"]["A_Gaze_Yaw"] = -4.
            self.path.write_text(json.dumps(saved), encoding="utf8")
            fresh = PoseLibrary(self.path)
            self.assertEqual(fresh.frames[0]["angles"], dict(self.full, A_Gaze_Yaw=-4.))
            self.assertEqual(fresh.frames[1], legacy["frames"][1])

    def test_invalid_or_failed_link_edits_are_atomic(self):
        lib = self.library
        lib.save_frames([dict(self.frame, expression="微笑")], 8_000)
        original = self.path.read_bytes()
        before = deepcopy((lib.expressions, lib.frames, lib.duration_ms))
        for ref in ("不存在", None, "", 7, []):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                lib.save_frames([dict(self.frame, expression=ref)])
        with patch("os.replace", side_effect=PermissionError("read only")):
            with self.assertRaises(PermissionError):
                lib.save_expression("新名字", self.full, previous="微笑")
            with self.assertRaises(PermissionError):
                lib.delete_expression("微笑")
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual((lib.expressions, lib.frames, lib.duration_ms), before)
        PoseLibrary(self.path).save_expression("另一窗口", self.full)
        latest = self.path.read_bytes()
        with self.assertRaises(ValueError):
            lib.save_expression("微笑", self.full, previous="微笑")
        self.assertEqual(self.path.read_bytes(), latest)
        self.assertEqual((lib.expressions, lib.frames, lib.duration_ms), before)

    def test_v1_derived_length_and_lazy_upgrade(self):
        self.path.parent.mkdir(parents=True)
        frames = [dict(self.frame, name="姿态", duration=t) for t in (.7, .1556, .2556)]
        for count, length in enumerate([5_000, 5_000, 156, 412]):
            legacy = {"version": 1, "expressions": BUILTINS, "frames": frames[:count]}
            original = json.dumps(legacy).encode("utf-8-sig")
            self.path.write_bytes(original)
            lib = PoseLibrary(self.path)
            self.assertEqual(lib.duration_ms, length)
            self.assertEqual(lib.frames, frames[:count])
            self.assertEqual(self.path.read_bytes(), original)
            lib.save_expression("新表情", self.full)
            stored = json.loads(self.path.read_bytes())
            self.assertEqual(stored["version"], VERSION)
            self.assertEqual(stored["duration_ms"], length)
            self.assertEqual(stored["frames"], frames[:count])
            self.assertEqual(PoseLibrary(self.path).duration_ms, length)

    def test_duration_with_empty_track_short_intervals_and_tail(self):
        lib = self.library
        self.assertEqual(lib.duration_ms, 5_000)
        lib.save_frames([], duration_ms=9_000)
        self.assertEqual(PoseLibrary(self.path).duration_ms, 9_000)
        lib.save_frames([self.frame], 10)
        self.assertEqual(PoseLibrary(self.path).duration_ms, 10)
        frames = [self.frame, dict(self.frame, duration=.01), dict(self.frame, duration=60.5)]
        lib.save_frames(frames, 73_060)
        lib.save_expression("定格", self.full)
        lib.delete_expression("微笑")
        lib.restore_builtins()
        saved = PoseLibrary(self.path)
        self.assertEqual(saved.frames, frames)
        self.assertEqual(saved.duration_ms, 73_060)
        lib.save_frames([self.frame, dict(self.frame, duration=3600)], 3_600_000)
        self.assertEqual(PoseLibrary(self.path).duration_ms, 3_600_000)

    def test_stale_duration_edit(self):
        lib = self.library
        lib.save_frames([self.frame], 8_000)
        other = PoseLibrary(self.path)
        lib.save_frames([self.frame], 3_000)
        with self.assertRaises(ValueError):
            other.save_frames([], 750)
        self.assertEqual(other.duration_ms, 8_000)
        self.assertEqual(other.frames, [self.frame])
        self.assertEqual(PoseLibrary(self.path).duration_ms, 3_000)

    def test_reject_invalid_preserving_disk_and_memory(self):
        lib = self.library
        lib.save_frames([self.frame])
        before = deepcopy((lib.expressions, lib.frames, lib.duration_ms))
        data = self.path.read_bytes()
        for name in ("", " ", "x" * 25, "名\n字", "生气"):
            with self.assertRaises(ValueError):
                lib.save_expression(name, self.full)
        with self.assertRaises(ValueError):
            lib.save_expression("生气", self.full, previous="中位")
        with self.assertRaises(ValueError):
            lib.save_expression("新表情", self.full, previous="没有")
        for n in (float("nan"), float("inf"), True, LIMITS["A_U1"][1] + .01, "0"):
            with self.assertRaises(ValueError):
                lib.save_expression("新表情", dict(self.full, A_U1=n))
        for malformed in [dict(self.frame, duration=t) for t in (0, 0.009, 3600.01, float("nan"))] + [
                {}, dict(self.frame, angles={}), dict(self.frame, angles=dict(self.full, jaw=16))]:
            with self.assertRaises(ValueError):
                lib.save_frames([self.frame, malformed])
        for length in (0, 9, 699, 3_600_001, 1000.0, True, "1000"):
            with self.assertRaises(ValueError):
                lib.save_frames([self.frame, self.frame], length)
        self.assertEqual(data, self.path.read_bytes())
        self.assertEqual(before, (lib.expressions, lib.frames, lib.duration_ms))

    def test_external_edits_and_invalid_files(self):
        lib = self.library
        lib.save_frames([self.frame])
        valid = json.loads(self.path.read_bytes())
        for bad in (b'\xff', b'{', b'{"version":1,"version":2}', b'[]',
                    json.dumps(dict(valid, version=VERSION + 1)).encode(),
                    json.dumps(dict(valid, start_ms=None)).encode(),
                    json.dumps({k: v for k, v in valid.items() if k != "start_ms"}).encode(),
                    json.dumps(dict(valid, frames=[dict(self.frame, expression="缺失")])).encode(),
                    json.dumps(dict(valid, duration_ms=None)).encode(),
                    json.dumps(dict(valid, duration_ms=12.0)).encode(),
                    json.dumps({k: v for k, v in valid.items() if k != "duration_ms"}).encode(),
                    json.dumps(dict(valid, frames=[None])).encode()):
            self.path.write_bytes(bad)
            with self.assertRaises(ValueError):
                PoseLibrary(self.path)
            with self.assertRaises(ValueError):
                lib.save_frames([])
            self.assertEqual(self.path.read_bytes(), bad)
            self.assertEqual(lib.frames, [self.frame])

    def test_playback_lazy_upgrade(self):
        self.path.parent.mkdir(parents=True)
        for version in (1, 2, 3, 4, 5, 6):
            with self.subTest(version=version):
                frame = dict(self.frame, name="姿态")
                legacy = dict(version=version, expressions=BUILTINS, frames=[frame])
                if version >= 2:
                    legacy["duration_ms"] = 12_000
                if version >= 4:
                    legacy.update(loop=True, blinks=[dict(start_ms=100, duration_ms=200)])
                if version >= 5:
                    legacy["start_ms"] = 1_000
                raw = json.dumps(legacy).encode("utf-8-sig")
                self.path.write_bytes(raw)
                lib = PoseLibrary(self.path)
                expected = (legacy.get("blinks", []), legacy.get("loop", False))
                self.assertEqual((lib.blinks, lib.loop), expected)
                self.assertEqual(lib.loop_count, DEFAULT_LOOP_COUNT)
                self.assertEqual(lib.start_ms, legacy.get("start_ms", 0))
                self.assertEqual(self.path.read_bytes(), raw)
                lib.save_frames(lib.frames, lib.duration_ms)
                saved = json.loads(self.path.read_bytes())
                self.assertEqual(saved["version"], VERSION)
                self.assertEqual(saved["loop_count"], DEFAULT_LOOP_COUNT)
                self.assertEqual(saved["start_ms"], legacy.get("start_ms", 0))
                self.assertEqual((saved["blinks"], saved["loop"]), expected)
                self.assertEqual(saved["frames"], [frame])
                self.assertEqual(saved["duration_ms"], legacy.get("duration_ms", 5_000))

    def test_loop_count_survives_edits_and_snapshot_restore(self):
        lib = self.library
        self.assertEqual(lib.loop_count, 2)
        lib.save_frames([self.frame], 1_000, loop=True, loop_count=MAX_LOOP_COUNT)
        self.assertEqual(PoseLibrary(self.path).loop_count, MAX_LOOP_COUNT)
        lib.save_frames(lib.frames, 2_000, loop=False)
        lib.save_expression("试验", self.full)
        lib.save_frames(lib.frames, 2_000, loop=True, loop_count=None)
        self.assertEqual(lib.loop_count, MAX_LOOP_COUNT)
        snapshot = lib.save_snapshot("循环")
        lib.save_frames([self.frame], 3_000, loop=False, loop_count=1)
        self.assertEqual(PoseLibrary(self.path).loop_count, 1)
        lib.load_snapshot(snapshot)
        saved = PoseLibrary(self.path)
        self.assertEqual((saved.duration_ms, saved.loop, saved.loop_count), (2_000, True, MAX_LOOP_COUNT))
        self.assertEqual(lib.loop_count, MAX_LOOP_COUNT)

    def test_invalid_loop_counts_and_failed_writes_are_atomic(self):
        lib = self.library
        lib.save_frames([self.frame], 1_000, loop=True, loop_count=4)
        raw = self.path.read_bytes()
        bad = self.path.parent / "invalid.json"
        for count in (True, False, 0, -1, MAX_LOOP_COUNT + 1, 2.0, "3", []):
            with self.subTest(count=count):
                with self.assertRaises(ValueError):
                    lib.save_frames([], loop=False, loop_count=count)
                bad.write_bytes(json.dumps(dict(json.loads(raw), loop_count=count)).encode())
                with self.assertRaises(ValueError):
                    lib.load_snapshot(bad)
        with patch("os.replace", side_effect=PermissionError("read only")):
            with self.assertRaises(PermissionError):
                lib.save_frames([], loop=False, loop_count=DEFAULT_LOOP_COUNT)
        self.assertEqual(self.path.read_bytes(), raw)
        self.assertEqual((lib.frames, lib.loop, lib.loop_count), ([self.frame], True, 4))

    def test_blinks_survive_expression_and_timeline_edits(self):
        lib = self.library
        self.assertEqual((lib.blinks, lib.loop), ([], False))
        lib.save_expression("眨眼", self.full)
        frame = dict(self.frame, name="眨眼", expression="眨眼")
        expected = [dict(start_ms=0, duration_ms=100), dict(start_ms=100, duration_ms=200),
                    dict(start_ms=900, duration_ms=500), dict(start_ms=2_000, duration_ms=2_000)]
        events = list(reversed(deepcopy(expected)))
        lib.save_frames([frame], 4_000, blinks=events, loop=True)
        self.assertEqual(events[0]["start_ms"], 2_000)
        events[0]["start_ms"] = 0
        self.assertEqual(lib.blinks, expected)
        self.assertEqual(lib.frames, [frame])
        lib = PoseLibrary(self.path)
        self.assertEqual((lib.blinks, lib.loop), (expected, True))
        lib.save_frames([frame, frame], 4_000)
        lib.save_expression("眨眼", dict(self.full, A_Gaze_Yaw=6), previous="眨眼")
        lib.save_expression("慢眨", self.full, previous="眨眼")
        lib.restore_builtins()
        lib.delete_expression("慢眨")
        lib = PoseLibrary(self.path)
        self.assertEqual((lib.blinks, lib.loop), (expected, True))
        self.assertEqual(len(lib.frames), 2)
        self.assertNotIn("expression", lib.frames[0])
        lib.save_frames(lib.frames, lib.duration_ms, loop=False)
        self.assertEqual((lib.blinks, lib.loop), (expected, False))
        lib.save_frames([], lib.duration_ms, blinks=[])
        saved = PoseLibrary(self.path)
        self.assertEqual((saved.blinks, saved.loop, saved.frames), ([], False, []))

    def test_invalid_blinks_and_loop_are_rejected(self):
        lib = self.library
        event = dict(start_ms=800, duration_ms=200)
        lib.save_frames([self.frame], 1_000, blinks=[event], loop=True)
        raw = self.path.read_bytes()
        for events in (False, {}, [None], [{}], [dict(event, name="眨眼")],
                       [event, event], [dict(event, start_ms=601), event],
                       *([dict(event, start_ms=s)] for s in (-1, True, 5.0, 801, "12")),
                       *([dict(event, duration_ms=d)] for d in (True, 100., 0, 99, 2001))):
            with self.subTest(events=events), self.assertRaises(ValueError):
                lib.save_frames(lib.frames, lib.duration_ms, blinks=events)
        for invalid in (0, 1, "true", []):
            with self.subTest(loop=invalid), self.assertRaises(ValueError):
                lib.save_frames(lib.frames, lib.duration_ms, loop=invalid)
        with self.assertRaises(ValueError):
            lib.save_frames([], lib.duration_ms, start_ms=1)
        with self.assertRaises(ValueError):
            lib.save_frames(lib.frames, 999)
        self.assertEqual(self.path.read_bytes(), raw)
        self.assertEqual((lib.blinks, lib.loop), ([event], True))
        valid = json.loads(raw)
        for key in ("blinks", "loop", "loop_count"):
            for invalid in (dict(valid, **{key: None}), {k: v for k, v in valid.items() if k != key}):
                bad = json.dumps(invalid).encode()
                self.path.write_bytes(bad)
                with self.assertRaises(ValueError):
                    PoseLibrary(self.path)
                self.assertEqual(self.path.read_bytes(), bad)

    def test_blink_stale_and_failed_writes_are_atomic(self):
        lib = self.library
        events = [dict(start_ms=450, duration_ms=500)]
        lib.save_frames([self.frame], 1_000, blinks=events, loop=True)
        raw = self.path.read_bytes()
        with patch("os.replace", side_effect=PermissionError("read only")):
            with self.assertRaises(PermissionError):
                lib.save_frames([self.frame], 2_000, blinks=[], loop=False)
        self.assertEqual(self.path.read_bytes(), raw)
        other = PoseLibrary(self.path)
        other.save_frames([self.frame], 1_000, blinks=[], loop=False)
        latest = self.path.read_bytes()
        with self.assertRaises(ValueError):
            lib.save_frames([self.frame], 2_000, blinks=[], loop=False)
        self.assertEqual(self.path.read_bytes(), latest)
        self.assertEqual((lib.blinks, lib.loop, lib.duration_ms), (events, True, 1_000))
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_snapshot_unique_names_and_no_autosave_upgrade(self):
        with self.assertRaises(ValueError):
            self.library.save_snapshot()
        self.path.parent.mkdir(parents=True)
        old = dict(version=3, expressions=BUILTINS, frames=[self.frame], duration_ms=12_000)
        raw = json.dumps(old).encode()
        self.path.write_bytes(raw)
        lib = PoseLibrary(self.path)
        with patch(PoseLibrary.__module__ + ".datetime") as clock:
            clock.now.return_value = datetime(2026, 1, 2, 3, 4, 5, 6)
            with patch("os.replace", side_effect=AssertionError("autosave rewritten")):
                first = lib.save_snapshot()
                second = lib.save_snapshot()
        self.assertEqual(first.parent, self.path.parent / "timelines")
        self.assertEqual(first.name, "Koda_20260102_030405_000006.json")
        self.assertEqual(second.name, "Koda_20260102_030405_000007.json")
        self.assertEqual(first.read_bytes(), second.read_bytes())
        self.assertEqual(json.loads(first.read_bytes()),
                         dict(old, version=VERSION, start_ms=0, blinks=[], loop=False,
                              loop_count=DEFAULT_LOOP_COUNT))
        self.assertEqual(self.path.read_bytes(), raw)
        lib.save_frames([], 1_000)
        self.assertEqual(PoseLibrary(second).frames, [self.frame])

    def test_load_snapshot_preserves_live_expressions_and_detaches_missing(self):
        lib = self.library
        lib.save_expression("眨眼", self.full)
        frames = [dict(self.frame, expression="微笑"),
                  dict(self.frame, name="片尾", expression="眨眼", duration=2.),
                  dict(self.frame, name="微笑", duration=1.)]
        blinks = [dict(start_ms=200, duration_ms=500)]
        lib.save_frames(frames, 12_000, blinks=blinks, loop=True, start_ms=1_200)
        path = lib.save_snapshot()
        frozen = path.read_bytes()
        lib.save_frames([], 5_000, blinks=[], loop=False)
        lib.save_expression("微笑", dict(self.full, A_Gaze_Yaw=-3), previous="微笑")
        lib.save_expression("新增", self.full)
        lib.delete_expression("眨眼")
        before = deepcopy(lib.expressions)
        lib.load_snapshot(str(path))
        self.assertEqual(lib.start_ms, 1_200)
        self.assertEqual(lib.expressions, before)
        self.assertEqual((lib.duration_ms, lib.blinks, lib.loop), (12_000, blinks, True))
        self.assertEqual(lib.frames[0], dict(frames[0], angles=dict(self.full, A_Gaze_Yaw=-3)))
        self.assertEqual(lib.frames[1], dict(self.frame, name="片尾", duration=2.))
        self.assertEqual(lib.frames[2], frames[2])
        loaded = PoseLibrary(self.path)
        self.assertEqual(loaded.start_ms, 1_200)
        self.assertEqual(loaded.expressions, before)
        self.assertEqual(loaded.frames, lib.frames)
        self.assertEqual((loaded.duration_ms, loaded.blinks, loaded.loop), (12_000, blinks, True))
        self.assertEqual(path.read_bytes(), frozen)

    def test_snapshot_named_unique_and_recoverable(self):
        lib = self.library
        lib.save_frames([self.frame], 5_000, start_ms=2_000)
        first = lib.save_snapshot(" 示范  ")
        self.assertEqual(first, self.path.parent / "timelines" / "示范.json")
        original = first.read_bytes()
        self.assertEqual(original, self.path.read_bytes())
        lib.save_frames([self.frame], 5_000, start_ms=2_500)
        second = lib.save_snapshot("示范.json")
        third = lib.save_snapshot("示范")
        self.assertEqual(second.name, "示范 (2).json")
        self.assertEqual(third.name, "示范 (3).json")
        self.assertEqual(first.read_bytes(), original)
        self.assertEqual(second.read_bytes(), third.read_bytes())
        lib.load_snapshot(first)
        self.assertEqual(lib.start_ms, 2_000)
        lib.load_snapshot(third)
        self.assertEqual(lib.start_ms, 2_500)

    def test_snapshot_unsafe_names(self):
        lib = self.library
        lib.save_frames([self.frame])
        original = self.path.read_bytes()
        for name in ("", " ", ".", "..", ".json", "a.", "a..json", "名\n字", "名\x00字",
                     "../demo", r"..\demo", r"S:\demo", "a:b", "?", "*", "<", ">", "|", '"',
                     "CoN", "con.json", "conout$.abc", "nul", "Prn ", "AUX .bar", "lpt3",
                     "COM¹.json", "COM9.cool", "试" * 81, 1, False):
            with self.subTest(name=name), self.assertRaises(ValueError):
                lib.save_snapshot(name)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertFalse((self.path.parent / "timelines").exists())

    def test_first_frame_offset_survives_library_edits_without_extra_poses(self):
        lib = self.library
        self.assertEqual(lib.start_ms, 0)
        frames = [dict(self.frame, expression="微笑", duration=20.), dict(self.frame, duration=.1556)]
        lib.save_frames(frames, start_ms=300)
        self.assertEqual((lib.start_ms, lib.duration_ms), (300, 456))
        lib.save_frames(lib.frames, 600, start_ms=444)
        lib.save_frames(lib.frames, 600, loop=True)
        lib.save_expression("微笑", self.full, previous="微笑")
        lib.restore_builtins()
        lib.save_expression("笑", self.full, previous="微笑")
        lib.delete_expression("笑")
        loaded = PoseLibrary(self.path)
        self.assertEqual((loaded.start_ms, loaded.duration_ms, loaded.loop), (444, 600, True))
        self.assertEqual([f["duration"] for f in loaded.frames], [20., .1556])
        loaded.save_frames([self.frame], 600, start_ms=600)
        self.assertEqual(PoseLibrary(self.path).start_ms, 600)
        loaded.save_frames([])
        self.assertEqual(PoseLibrary(self.path).start_ms, 0)

    def test_invalid_start_and_failed_moves_preserve_disk_and_memory(self):
        lib = self.library
        frames = [self.frame, self.frame]
        lib.save_frames(frames, 1_000, start_ms=300)
        original = self.path.read_bytes()
        for start in (-1, True, 300.0, "300", 301):
            with self.subTest(start=start), self.assertRaises(ValueError):
                lib.save_frames(frames, 1_000, start_ms=start)
        with self.assertRaises(ValueError):
            lib.save_frames([], 1_000, start_ms=1)
        with patch("os.replace", side_effect=PermissionError("read only")):
            with self.assertRaises(PermissionError):
                lib.save_frames(frames, 1_000, start_ms=0)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(lib.start_ms, 300)
        self.assertEqual(lib.frames, frames)

    def test_blink_only_track_survives_last_frame_deletion_and_snapshot(self):
        lib = self.library
        events = [dict(start_ms=100, duration_ms=200), dict(start_ms=800, duration_ms=200)]
        lib.save_frames([self.frame], 1_000, start_ms=600, blinks=events, loop=True)
        lib.save_frames([], 1_000)
        self.assertEqual((lib.frames, lib.start_ms, lib.blinks), ([], 0, events))
        lib.save_expression("笑容", self.full)
        snapshot = PoseLibrary(self.path).save_snapshot("仅眨眼")
        lib.save_frames([self.frame], 3_000, start_ms=500, blinks=[], loop=False)
        lib.load_snapshot(snapshot)
        saved = PoseLibrary(self.path)
        self.assertEqual((saved.frames, saved.start_ms, saved.blinks), ([], 0, events))
        self.assertEqual((saved.duration_ms, saved.loop), (1_000, True))
        with self.assertRaises(ValueError):
            lib.save_frames([], 999)
        legacy = self.path.parent / "v5.json"
        v5 = dict(json.loads(snapshot.read_bytes()), version=5)
        del v5["loop_count"]
        legacy.write_bytes(json.dumps(v5).encode())
        with self.assertRaises(ValueError):
            lib.load_snapshot(legacy)
        lib.save_frames([], 1_000, blinks=[])
        with self.assertRaises(ValueError):
            lib.save_snapshot("空时间轴")

    def test_holds_roundtrip_links_and_blinks(self):
        lib = self.library
        frames = [dict(self.frame, expression="微笑", hold_ms=156),
                  dict(self.frame, duration=.1556, hold_ms=0),
                  self.frame, dict(self.frame, duration=.25, hold_ms=1_200)]
        events = [dict(start_ms=500, duration_ms=200)]
        lib.save_frames(frames, start_ms=450, blinks=events)
        self.assertEqual(lib.duration_ms, 450 + 156 + 700 + 250 + 1_200)
        lib.save_expression("笑", self.full, previous="微笑")
        lib.restore_builtins()
        lib.delete_expression("笑")
        expected = [dict(self.frame, name="笑", hold_ms=156), *frames[1:]]
        self.assertEqual(PoseLibrary(self.path).frames, expected)
        snapshot = lib.save_snapshot("保持时间")
        lib.save_frames([], blinks=[])
        lib.load_snapshot(snapshot)
        saved = PoseLibrary(self.path)
        self.assertEqual(saved.frames, expected)
        self.assertEqual((saved.start_ms, saved.duration_ms, saved.blinks), (450, 2_756, events))

    def test_invalid_holds_preserve_disk_and_memory(self):
        lib = self.library
        frames = [dict(self.frame, hold_ms=700), dict(self.frame, hold_ms=200)]
        lib.save_frames(frames, 1_000, start_ms=100)
        raw = self.path.read_bytes()
        for hold in (None, False, 0., -1, 701, "0", []):
            with self.subTest(hold=hold), self.assertRaises(ValueError):
                lib.save_frames([dict(self.frame, hold_ms=hold), self.frame], 1_000)
        with self.assertRaises(ValueError):
            lib.save_frames(frames, 999)
        with self.assertRaises(ValueError):
            lib.save_frames(frames, 1_000, start_ms=101)
        self.assertEqual(lib.frames, frames)
        self.assertEqual(self.path.read_bytes(), raw)
        invalid = self.path.parent / "invalid.json"
        v5 = dict(json.loads(raw), version=5)
        del v5["loop_count"]
        for bad in (v5, dict(json.loads(raw), duration_ms=999)):
            invalid.write_bytes(json.dumps(bad).encode())
            with self.assertRaises(ValueError):
                lib.load_snapshot(invalid)
        self.assertEqual(self.path.read_bytes(), raw)

    def test_invalid_snapshots_stale_library_and_write_failures(self):
        lib = self.library
        lib.save_frames([self.frame], 8_000)
        snapshot = lib.save_snapshot()
        lib.save_frames([self.frame], 3_000, loop=True)
        current = self.path.read_bytes()
        bad = self.path.parent / "bad.json"
        empty = self.path.parent / "empty.json"
        bad.write_text("{", encoding="utf8")
        PoseLibrary(empty).save_frames([])
        for path in (None, "", self.path.parent / "missing.json", self.path.parent, bad, empty):
            with self.subTest(path=path), self.assertRaises(ValueError):
                lib.load_snapshot(path)
        with patch("os.fsync", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                lib.save_snapshot()
        with patch("os.replace", side_effect=PermissionError("read only")):
            with self.assertRaises(PermissionError):
                lib.load_snapshot(snapshot)
        self.assertEqual(self.path.read_bytes(), current)
        PoseLibrary(self.path).save_frames([self.frame], 10_000)
        latest = self.path.read_bytes()
        with self.assertRaises(ValueError):
            lib.save_snapshot()
        with self.assertRaises(ValueError):
            lib.load_snapshot(snapshot)
        self.assertEqual(self.path.read_bytes(), latest)
        self.assertEqual(list(snapshot.parent.iterdir()), [snapshot])
        self.assertEqual((lib.frames, lib.duration_ms, lib.loop), ([self.frame], 3_000, True))

    def test_failed_replace_keeps_original(self):
        lib = self.library
        lib.save_frames([self.frame])
        original = self.path.read_bytes()
        with patch("os.replace", side_effect=PermissionError("read only")):
            with self.assertRaises(PermissionError):
                lib.save_frames([], 2_000)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        self.assertEqual(original, self.path.read_bytes())
        self.assertEqual(lib.frames, [self.frame])
        self.assertEqual(lib.duration_ms, 5_000)


if __name__ == "__main__":
    unittest.main(verbosity=2)
