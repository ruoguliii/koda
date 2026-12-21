"""Persistent eye expressions and full inspection poses. Angles are in degrees."""
from __future__ import annotations

import csv
import json
import math
import os
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile

if __package__:
    from .koda_i18n import display_name, t
    from .slider_kin import INPUT, LIMITS
else:
    from koda_i18n import display_name, t
    from slider_kin import INPUT, LIMITS


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PATH = ROOT / "user" / "poses.json"
VERSION = 7
DEFAULT_LOOP_COUNT = 2
MAX_LOOP_COUNT = 999
DEFAULT_DURATION_MS = 5_000
MIN_DURATION_MS = 10
MAX_DURATION_MS = 3_600_000
DEFAULT_BLINK_MS = 200
MIN_BLINK_MS = 100
MAX_BLINK_MS = 2_000
EYES = tuple(n for n in INPUT if n.startswith(("A_", "B_")))
RACKS = tuple(n for n in EYES if n[2] in "UD" and n[3:].isdigit())
TAGS = {"中位": "Neutral", "生气": "Angry", "俏皮": "Flirty", "好奇": "Curious",
        "恳求": "Pleading", "弯月": "Crescent", "微笑": "Smiling"}


def _name(name):
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 24:
        raise ValueError(t("请输入 1 到 24 个字符的名称。", "Enter a name with 1 to 24 characters."))
    name = name.strip()
    if not name.isprintable():
        raise ValueError(t("名称中不能包含换行或控制字符。",
                           "Names cannot contain line breaks or control characters."))
    return name


def _number(value, lo, hi, label):
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not lo <= value <= hi or not math.isfinite(value)):
        raise ValueError(t(f"{label} 必须在 {lo:g} 到 {hi:g} 之间。",
                           f"{label} must be between {lo:g} and {hi:g}."))
    return float(value)


def _angles(values, keys):
    if not isinstance(values, dict) or values.keys() != set(keys):
        raise ValueError(t(f"姿态须包含指定的 {len(keys)} 个关节角度。",
                           f"The pose must include all {len(keys)} required joint angles."))
    return {k: _number(values[k], *LIMITS[k], k + t(" 角度", " angle")) for k in keys}


def _presets():
    with (ROOT / "cad/R5/QA/eye/rack_poses.tsv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    return {name: _angles({r["joint"]: float(r[tag]) for r in rows}, RACKS)
            for name, tag in TAGS.items()}


BUILTINS = _presets()


def _unique_dict(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(t(f"重复字段或名称「{key}」。", f"Duplicate field or name “{display_name(key)}”."))
        result[key] = value
    return result


def eye_pose(values):
    """A CAD expression without gaze and blink values recalls those eight axes at zero."""
    return {key: values.get(key, 0.) for key in EYES}


def _validate(expressions, frames, *, version=VERSION):
    if not isinstance(expressions, dict) or not isinstance(frames, list):
        raise ValueError(t("表情库或关键帧列表格式不正确。", "Invalid expression library or keyframe list."))
    poses = {}
    for name, values in expressions.items():
        if _name(name) != name:
            raise ValueError(t("名称首尾不能有空格。", "Names cannot start or end with spaces."))
        # Only untouched CAD presets have partial scope. Saved expressions
        # capture gaze, blink and racks together, never neck, jaw or legs.
        keys = RACKS if name in BUILTINS and values == BUILTINS[name] else EYES
        poses[name] = _angles(values, keys)
    sequence = []
    required = {"name", "angles", "duration"}
    allowed = required.copy()
    if version >= 3:
        allowed.add("expression")
    if version >= 6:
        allowed.add("hold_ms")
    for frame in frames:
        if not isinstance(frame, dict) or not required <= frame.keys() <= allowed:
            raise ValueError(t("关键帧字段不正确，请检查名称、姿态、时间间隔、保持时长和表情引用。",
                               "Invalid keyframe. Check the name, pose, timing, hold duration and expression link."))
        item = {"name": _name(frame["name"]),
                "angles": _angles(frame["angles"], INPUT),
                "duration": _number(frame["duration"], MIN_DURATION_MS / 1000,
                                    MAX_DURATION_MS / 1000, t("过渡时长（秒）", "Transition duration (s)"))}
        if "hold_ms" in frame:
            hold = frame["hold_ms"]
            if type(hold) is not int or hold < 0:
                raise ValueError(t("表情保持时长须为非负整数毫秒。",
                                   "Enter a hold duration of zero or more whole milliseconds."))
            item["hold_ms"] = hold
        # v1/v2 drag-and-drop stored only the name. Never infer references again
        # after migration: a deleted expression or a manual pose can share a caption.
        if "expression" in frame or (version < 3 and item["name"] in poses):
            source = frame.get("expression", item["name"])
            if not isinstance(source, str) or source not in poses:
                raise ValueError(t(f'关键帧「{item["name"]}」引用的表情不存在。',
                                   f'Keyframe “{display_name(item["name"])}” refers to a missing expression.'))
            item["expression"] = source
            # The library owns the eyes. Each placement owns the other 14 axes.
            # Keep full resolved poses for interpolation and independent fallback.
            item["angles"].update(eye_pose(poses[source]))
        sequence.append(item)
    return poses, sequence


def _duration(frames, duration_ms, start_ms):
    if type(start_ms) is not int or start_ms < 0:
        raise ValueError(t("首帧时间须为非负整数毫秒。",
                           "Enter a first keyframe time of zero or more whole milliseconds."))
    if not frames and start_ms:
        raise ValueError(t("空时间轴的首帧时间须为 0。", "An empty timeline must start at zero."))
    # Match the editor's integer timeline: round each interval independently.
    end_ms = start_ms
    for previous, frame in zip(frames, frames[1:]):
        interval = round(frame["duration"] * 1000)
        if previous.get("hold_ms", 0) > interval:
            raise ValueError(t(f'表情「{previous["name"]}」的结束时间不能晚于下一关键帧。',
                               f'“{display_name(previous["name"])}” must end by the next keyframe.'))
        end_ms += interval
    if frames:
        end_ms += frames[-1].get("hold_ms", 0)
    if duration_ms is None:
        duration_ms = max(MIN_DURATION_MS, end_ms or DEFAULT_DURATION_MS)
    if type(duration_ms) is not int or not MIN_DURATION_MS <= duration_ms <= MAX_DURATION_MS:
        raise ValueError(t("总时长须在 0.01 到 3600 秒之间。",
                           "Total duration must be between 0.01 and 3600 seconds."))
    if end_ms > duration_ms:
        raise ValueError(t("总时长不能短于最后一个关键帧的结束时间。",
                           "The timeline must include the entire last keyframe."))
    return duration_ms


def _playback(frames, duration_ms, blinks, loop, loop_count, *, version=VERSION):
    """Validate the optional motion layer separately from expression keyframes."""
    if type(loop) is not bool or not isinstance(blinks, list):
        raise ValueError(t("循环设置或眨眼列表格式不正确。", "Invalid loop setting or blink list."))
    if type(loop_count) is not int or not 1 <= loop_count <= MAX_LOOP_COUNT:
        raise ValueError(t(f"循环次数须为 1 到 {MAX_LOOP_COUNT} 之间的整数。",
                           f"Enter a whole number of cycles from 1 to {MAX_LOOP_COUNT}."))
    if version < 6 and blinks and not frames:
        raise ValueError(t("请先设置起始姿态，再添加眨眼。", "Set a starting pose before adding a blink."))
    events = []
    for event in blinks:
        if not isinstance(event, dict) or event.keys() != {"start_ms", "duration_ms"}:
            raise ValueError(t("眨眼需要起始时间和持续时间。", "A blink needs a start time and a duration."))
        start, length = event["start_ms"], event["duration_ms"]
        if type(start) is not int or start < 0:
            raise ValueError(t("眨眼的起始时间应为非负整数毫秒。",
                               "Enter a blink start time of zero or more whole milliseconds."))
        if type(length) is not int or not MIN_BLINK_MS <= length <= MAX_BLINK_MS:
            raise ValueError(t(f"眨眼时长须在 {MIN_BLINK_MS} 到 {MAX_BLINK_MS} 毫秒之间。",
                               f"A blink must last between {MIN_BLINK_MS} and {MAX_BLINK_MS} ms."))
        if start + length > duration_ms:
            raise ValueError(t("眨眼超出时间轴，请提前起点、缩短眨眼或延长总时长。",
                               "Blink extends past the end. Start it earlier, shorten it or extend the timeline."))
        events.append(event.copy())
    events.sort(key=lambda event: event["start_ms"])
    for prev, curr in zip(events, events[1:]):
        if prev["start_ms"] + prev["duration_ms"] > curr["start_ms"]:
            raise ValueError(t("两次眨眼不能重叠，请调整起始时间或时长。",
                               "Blinks cannot overlap. Adjust the start time or duration."))
    return events, loop, loop_count


def _snapshot_name(name):
    if not isinstance(name, str) or not name.isprintable():
        raise ValueError(t("请输入有效的时间轴名称。", "Enter a valid timeline name."))
    name = name.strip()
    if name.lower().endswith(".json"):
        name = name[:-5].rstrip()
    if not name or len(name) > 80:
        raise ValueError(t("时间轴名称须为 1 到 80 个字符。",
                           "Timeline names must contain 1 to 80 characters."))
    if name.endswith(".") or any(c in name for c in '<>:"/\\|?*'):
        raise ValueError(t('名称不能以句点结尾，也不能包含 < > : " / \\ | ? *。',
                           'Names cannot end with a period or contain < > : " / \\ | ? *.'))
    # Windows device names remain reserved even with extra file extensions.
    device = name.partition(".")[0].rstrip().upper()
    if device in {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} or (
            device[:-1] in {"COM", "LPT"} and device[-1] in "123456789¹²³"):
        raise ValueError(t("该名称为系统保留名称，请换一个名称。",
                           "The system reserves this name. Choose another one."))
    return name


def _publish_snapshot(staging, name):
    """Publish a completed file exclusively, even if two clocks agree."""
    stamp = datetime.now()
    index = 1
    while True:
        if name is None:
            stem = stamp.strftime("Koda_%Y%m%d_%H%M%S_%f")
        else:
            stem = name if index == 1 else f"{name} ({index})"
        path = staging.with_name(stem + ".json")
        try:
            # Windows rename fails on collision. POSIX rename would overwrite,
            # so create a second link and let the caller unlink the staging name.
            if os.name == "nt":
                os.rename(staging, path)
            else:
                os.link(staging, path)
            return path
        except FileExistsError:
            if name is None:
                stamp += timedelta(microseconds=1)
            else:
                index += 1


class PoseLibrary:
    """Persist edits immediately. A keyframe's duration is the start-to-start interval.

    The first frame is at start_ms. Its legacy duration is preserved but ignored.
    Optional hold_ms consumes part or all of the interval before the next key.
    The clip length in milliseconds may extend beyond the final keyframe.
    Linked frames resolve both eyes from the library at load and on every write.
    Timed blinks overlay these poses, or a neutral baseline on a blink-only track.
    """

    def __init__(self, path=None):
        self.path = Path(path) if path is not None else DEFAULT_PATH
        self._source = self._read()
        if self._source is None:
            self.expressions, self.frames = deepcopy(BUILTINS), []
            self.start_ms = 0
            self.duration_ms = DEFAULT_DURATION_MS
            self.blinks, self.loop, self.loop_count = [], False, DEFAULT_LOOP_COUNT
            return
        try:
            data = json.loads(self._source.decode("utf-8-sig"), object_pairs_hook=_unique_dict)
            version = data.get("version") if isinstance(data, dict) else None
            if type(version) is not int or not 1 <= version <= VERSION:
                raise ValueError(t("未识别的表情库格式或版本。",
                                   "Unrecognized expression library format or version."))
            fields = {"version", "expressions", "frames"}
            if version >= 2:
                fields.add("duration_ms")
            if version >= 4:
                fields.update(("blinks", "loop"))
            if version >= 5:
                fields.add("start_ms")
            if version >= 7:
                fields.add("loop_count")
            if data.keys() != fields or (version >= 2 and data["duration_ms"] is None):
                raise ValueError(t("表情库字段不正确。", "The expression library has invalid fields."))
            self.expressions, self.frames = _validate(data["expressions"], data["frames"], version=version)
            self.start_ms = data.get("start_ms", 0)
            self.duration_ms = _duration(self.frames, data.get("duration_ms"), self.start_ms)
            self.blinks, self.loop, self.loop_count = _playback(
                self.frames, self.duration_ms, data.get("blinks", []), data.get("loop", False),
                data.get("loop_count", DEFAULT_LOOP_COUNT), version=version)
        except (ValueError, RecursionError) as exc:
            if isinstance(exc, json.JSONDecodeError):
                detail = t(f"JSON 格式错误，位于第 {exc.lineno} 行第 {exc.colno} 列。", str(exc))
            elif isinstance(exc, UnicodeDecodeError):
                detail = t("文件应使用 UTF-8 编码。", "The file must use UTF-8 encoding.")
            elif isinstance(exc, RecursionError):
                detail = t("文件中的嵌套层级过多。", "The file is nested too deeply.")
            else:
                detail = str(exc)
            raise ValueError(t(f"无法读取 {self.path}，已保留原文件。\n{detail}",
                               f"Could not read {self.path}. The original file is unchanged.\n{detail}")) from exc

    def _read(self):
        try:
            return self.path.read_bytes()
        except FileNotFoundError:
            return None

    def _save(self, expressions, frames, duration_ms, *, blinks=None, loop=None, loop_count=None, start_ms=None,
              snapshot=False, snapshot_name=None):
        poses, sequence = _validate(expressions, frames)
        if start_ms is None:
            start_ms = self.start_ms if sequence else 0
        duration_ms = _duration(sequence, duration_ms, start_ms)
        events, loop, loop_count = _playback(
            sequence, duration_ms, self.blinks if blinks is None else blinks,
            self.loop if loop is None else loop, self.loop_count if loop_count is None else loop_count)
        content = json.dumps({"version": VERSION, "expressions": poses, "frames": sequence,
                              "start_ms": start_ms, "duration_ms": duration_ms,
                              "blinks": events, "loop": loop, "loop_count": loop_count},
                             ensure_ascii=False, allow_nan=False, indent=2)
        raw = (content + "\n").encode("utf-8")
        folder = self.path.parent / "timelines" if snapshot else self.path.parent
        folder.mkdir(parents=True, exist_ok=True)
        temp = NamedTemporaryFile(dir=folder, prefix=".poses-", suffix=".tmp", delete=False)
        staging = Path(temp.name)
        try:
            with temp:
                temp.write(raw)
                temp.flush()
                os.fsync(temp.fileno())
            # Do not silently replace data modified by another inspector.
            if self._source != self._read():
                raise ValueError(t("表情库已在其他窗口更改，请重新打开检查器后再保存。",
                                   "Another window changed the library. Reopen the inspector before saving."))
            if snapshot:
                return _publish_snapshot(staging, snapshot_name)
            os.replace(staging, self.path)
        finally:
            staging.unlink(missing_ok=True)
        self._source = raw
        self.expressions, self.frames = poses, sequence
        self.start_ms = start_ms
        self.duration_ms = duration_ms
        self.blinks, self.loop, self.loop_count = events, loop, loop_count

    def save_expression(self, name, angles, previous=None):
        """Add, or edit/rename 'previous' in place. Store only the two eyes."""
        name = _name(name)
        if previous is not None and previous not in self.expressions:
            raise ValueError(t("要编辑的表情不存在。",
                               "The expression you want to edit no longer exists."))
        if name != previous and name in self.expressions:
            raise ValueError(t(f"表情「{name}」已存在，请换一个名称。",
                               f"An expression named “{display_name(name)}” already exists. Choose another name."))
        keys = INPUT if isinstance(angles, dict) and angles.keys() == set(INPUT) else EYES
        pose = _angles(angles, keys)
        saved = {n: pose[n] for n in EYES}
        if previous is None:
            updated = {**self.expressions, name: saved}
        else:
            updated = {name if k == previous else k: saved if k == previous else v
                       for k, v in self.expressions.items()}
        frames = self.frames
        if previous is not None and name != previous:
            frames = [dict(f, expression=name, name=name if f["name"] == previous else f["name"])
                      if f.get("expression") == previous else f for f in self.frames]
        self._save(updated, frames, self.duration_ms)
        return name

    def delete_expression(self, name):
        if name not in self.expressions:
            raise ValueError(t("要删除的表情不存在。",
                               "The expression you want to delete no longer exists."))
        # Detach without deleting timestamps or losing the last saved motion.
        frames = [f.copy() for f in self.frames]
        for frame in frames:
            if frame.get("expression") == name:
                del frame["expression"]
        self._save({k: v for k, v in self.expressions.items() if k != name}, frames,
                   self.duration_ms)

    def restore_builtins(self):
        custom = {k: v for k, v in self.expressions.items() if k not in BUILTINS}
        self._save({**BUILTINS, **custom}, self.frames, self.duration_ms)

    def save_frames(self, frames, duration_ms=None, *, blinks=None, loop=None, loop_count=None, start_ms=None):
        """Commit the whole timeline. Pass blinks=[] to explicitly clear events.

        Omitting the length keeps the legacy behavior of ending at the last frame.
        Omit start_ms to retain the first timestamp, or reset to zero on clear.
        """
        self._save(self.expressions, frames, duration_ms, blinks=blinks, loop=loop,
                   loop_count=loop_count, start_ms=start_ms)

    def save_snapshot(self, name=None) -> Path:
        """Archive a self-contained copy without rewriting or upgrading autosave."""
        if not self.frames and not self.blinks:
            raise ValueError(t("请先添加表情或眨眼，再保存时间轴。",
                               "Add an expression or a blink before saving the timeline."))
        return self._save(self.expressions, self.frames, self.duration_ms, snapshot=True,
                          snapshot_name=_snapshot_name(name) if name is not None else None)

    def load_snapshot(self, path) -> None:
        """Restore timing and poses, preserving the active expression library."""
        if not isinstance(path, (str, os.PathLike)) or not Path(path).is_file():
            raise ValueError(t("请选择有效的时间轴文件。", "Select a valid timeline file."))
        clip = PoseLibrary(path)
        if not clip.frames and not clip.blinks:
            raise ValueError(t("文件中没有关键帧或眨眼，已保留当前时间轴。",
                               "The file contains no keyframes or blinks. The current timeline is unchanged."))
        # The snapshot's own expressions have resolved the saved eye angles.
        # Keep those as independent poses only when the live source is absent.
        for frame in clip.frames:
            if "expression" in frame and frame["expression"] not in self.expressions:
                del frame["expression"]
        self.save_frames(clip.frames, clip.duration_ms, blinks=clip.blinks, loop=clip.loop,
                         loop_count=clip.loop_count, start_ms=clip.start_ms)
