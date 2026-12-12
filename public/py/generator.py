#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Dragon Survival 龙模型 -> Minecraft 方块雕像生成器

输入:
  - Bedrock geometry JSON (.geo.json)
  - 可选: 体型动画 JSON（dragon_center.json 等）中的 statue_pose_N，
          或任意动画在指定时刻的静态帧（--anim-pose fly_idle --anim-time 0），
          用于按体型隐藏多余部件并调整姿态。
  - 可选: 皮肤 PNG（--alpha-texture）：
      * 读取 alpha 通道剔除透明纹素（阈值 alpha<32，与 DragonBuildTools 一致），
        透明部位不生成方块；
      * 体素化前剔除所有非退化面均完全透明的立方体，避免 UV 边界
        采样到相邻纹理岛而产生孤立方块噪点；
      * 有皮肤时实体方块按“表面壳”方式生成（默认 shell_cells=2 层），
        雕像内部空心，只保留可见外壳；
      * 零厚度面片（翼膜、鳍等）按模型指定的主面采样 alpha，
        并按 Bedrock 标准面方向修正 UV，锯齿纹理不会被补成矩形；
      * 加 --color 时同时读取皮肤 RGB，按 redmean 感知色差匹配整块/半砖/楼梯，
        输出彩色雕像；不加 --color 则仍为纯石英。

输出:
  - Litematica 投影: .litematic（无 48^3 体积限制，适合投影 mod）
  - 原版结构 NBT: .nbt（结构与 Create 蓝图同格式，可放入 schematics/）
  - 可选预览: .png

体型与姿态:
  --body center/east/west/north/south 会隐藏小翼/大翼/前腿/后腿/蹼等
  该体型不需要的整棵骨骼子树。
  --pose rest（默认）= 绑定姿态；--pose spread = 手动展开翅膀，
  翼膜朝上、前肢在身体两侧，推荐用于展翅雕像；
  --pose statue = 读取 statue_pose_N（常折叠/缩小翅膀，可能把翼膜收进躯干）；
  --anim-pose fly_idle --anim-time 0 = 飞行上扑帧，翼膜会向内翻、腿收拢，
  仅在需要动画姿态时使用。

高分辨率:
  --units-per-block 1 --cell-units 0.25 表示每个方块切成 4x4x4 子体素，
  对应约 16 倍（相对 1 方块/单位）尺寸，适合大型机械动力蓝图/投影。

依赖: numpy。可选: Pillow（皮肤 alpha/颜色）、matplotlib（预览）。
不需要 Minecraft 本体或资源包，方块颜色调色板已内置。
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
import os
import struct
import time
from dataclasses import dataclass
from io import BytesIO
from typing import Any

import numpy as np

# ---------------------------------------------------------------------------
# NBT 写入（只实现本项目需要的标签类型，无第三方依赖）
# ---------------------------------------------------------------------------

TAG_END = 0
TAG_BYTE = 1
TAG_SHORT = 2
TAG_INT = 3
TAG_LONG = 4
TAG_FLOAT = 5
TAG_DOUBLE = 6
TAG_BYTE_ARRAY = 7
TAG_STRING = 8
TAG_LIST = 9
TAG_COMPOUND = 10
TAG_INT_ARRAY = 11
TAG_LONG_ARRAY = 12


class Long(int):
    """NBT TAG_Long；普通 int 默认写为 TAG_Int。"""


class LongArray:
    """TAG_Long_Array；values 可以是 list[int] 或 numpy uint64 数组。

    使用 numpy 时整段数据可一次性按大端写入，避免在 Pyodide 里
    对一百多万个 long 逐个 struct.pack。
    """

    def __init__(self, values):
        self.values = values


class IntArray(list):
    pass


class ByteArray(bytes):
    pass


class RawNBTList:
    """预编码的 TAG_List 负载，用于结构文件里 6 万多个方块 compound。"""

    def __init__(self, tag: int, count: int, payload: bytes):
        self.tag = tag
        self.count = count
        self.payload = payload


class NBTList:
    """显式指定元素类型，空列表也需要。"""

    def __init__(self, tag: int, items: list[Any]):
        self.tag = tag
        self.items = items


def tag_type(value: Any) -> int:
    if isinstance(value, Long):
        return TAG_LONG
    if isinstance(value, bool):
        return TAG_BYTE
    if isinstance(value, int):
        return TAG_INT
    if isinstance(value, float):
        return TAG_DOUBLE
    if isinstance(value, str):
        return TAG_STRING
    if isinstance(value, LongArray):
        return TAG_LONG_ARRAY
    if isinstance(value, IntArray):
        return TAG_INT_ARRAY
    if isinstance(value, ByteArray):
        return TAG_BYTE_ARRAY
    if isinstance(value, NBTList):
        return TAG_LIST
    if isinstance(value, RawNBTList):
        return TAG_LIST
    if isinstance(value, list):
        return TAG_LIST
    if isinstance(value, dict):
        return TAG_COMPOUND
    raise TypeError(f"unsupported NBT value: {type(value)!r}")


def _write_string(out, s: str) -> None:
    raw = s.encode("utf-8")
    out.write(struct.pack(">H", len(raw)))
    out.write(raw)


def _write_payload(out, tag: int, value: Any) -> None:
    if tag == TAG_BYTE:
        out.write(struct.pack(">b", int(value)))
    elif tag == TAG_SHORT:
        out.write(struct.pack(">h", int(value)))
    elif tag == TAG_INT:
        out.write(struct.pack(">i", int(value)))
    elif tag == TAG_LONG:
        out.write(struct.pack(">q", int(value)))
    elif tag == TAG_FLOAT:
        out.write(struct.pack(">f", float(value)))
    elif tag == TAG_DOUBLE:
        out.write(struct.pack(">d", float(value)))
    elif tag == TAG_STRING:
        _write_string(out, str(value))
    elif tag == TAG_BYTE_ARRAY:
        out.write(struct.pack(">i", len(value)))
        out.write(bytes(value))
    elif tag == TAG_INT_ARRAY:
        out.write(struct.pack(">i", len(value)))
        for v in value:
            out.write(struct.pack(">i", int(v)))
    elif tag == TAG_LONG_ARRAY:
        data = value.values if isinstance(value, LongArray) else value
        out.write(struct.pack(">i", len(data)))
        if isinstance(data, np.ndarray):
            # 大端 uint64 的字节位模式与 NBT 有符号 long 完全一致。
            if data.dtype.kind in "iu" and data.dtype.itemsize == 8:
                out.write(np.ascontiguousarray(data, dtype=">u8").tobytes())
            else:
                out.write(np.asarray(data, dtype=">i8").tobytes())
        else:
            for v in data:
                out.write(struct.pack(">q", int(v)))
    elif tag == TAG_LIST:
        if isinstance(value, RawNBTList):
            out.write(struct.pack(">b", value.tag))
            out.write(struct.pack(">i", value.count))
            out.write(value.payload)
            return
        if isinstance(value, NBTList):
            item_tag = value.tag
            items = value.items
        else:
            items = list(value)
            item_tag = tag_type(items[0]) if items else TAG_END
        out.write(struct.pack(">b", item_tag))
        out.write(struct.pack(">i", len(items)))
        for item in items:
            _write_payload(out, item_tag, item)
    elif tag == TAG_COMPOUND:
        for name, item in value.items():
            t = tag_type(item)
            out.write(struct.pack(">b", t))
            _write_string(out, name)
            _write_payload(out, t, item)
        out.write(struct.pack(">b", TAG_END))
    else:
        raise ValueError(f"bad tag {tag}")


def write_nbt_file(root: dict[str, Any], path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    # 先写入内存缓冲，再一次性 gzip：Pyodide 里对压缩流做上百万次
    # 小写入的开销远高于多占几 MB 内存。
    buf = BytesIO()
    buf.write(struct.pack(">b", TAG_COMPOUND))
    _write_string(buf, "")
    _write_payload(buf, TAG_COMPOUND, root)
    payload = buf.getvalue()
    with gzip.open(path, "wb", compresslevel=6) as out:
        out.write(payload)


# ---------------------------------------------------------------------------
# Bedrock geometry -> 世界空间立方体
# ---------------------------------------------------------------------------

# Bedrock 模型相对 Blockbench 的模型空间是 X 轴镜像的：
# 导入时位置 x 取反，group/cube 的 rotation 还要把 x、y 取反（z 不变）。
# 本项目直接用 Bedrock 坐标建模（不做整体 X 镜像），为了复现 Blockbench
# 中的观感，需要在欧拉角上把 z 再取反，即等价于 Rz(-rz) * Ry(ry) * Rx(-rx)。
# 旋转顺序仍是几何规范要求的 x-then-y-then-z，即 R = Rz * Ry * Rx。
# 之前 z 取 +1 会让带 roll 的方块（尤其是角/鬃毛）绕反方向滚转，
# 在雕像里表现为角部断裂、错位。
ROT_SIGNS = (-1.0, 1.0, -1.0)

# 不属于“雕像本体”的骨骼/占位件
EXCLUDE_BONES = {
    "MountingBone",
    "BackpackBone",
    "RightItem",
    "LeftItem",
    "LeftItem_jaw",
    "RightItem_jaw",
    "BreathSource",
    "MagicSource",
}

# 展开翅膀的展示姿态。模型绑定姿态（rest）是折叠翼；
# 展开后更适合做雕像。只改翼骨，不改变身体姿态。
# 注意 z 目标值已按 ROT_SIGNS 的 z=-1 约定书写；
# 若改回 z=+1 的旧约定，需要把这里所有 z 分量反号。
SPREAD_WINGS = {
    "WingRight": [0, 0, 25],
    "WingLeft": [0, 0, -25],
    "WingRightArm": [0, 0, 0],
    "WingLeftArm": [0, 0, 0],
    "WingRightHand": [0, 0, 0],
    "WingLeftHand": [0, 0, 0],
    "WingRightEdge": [0, 0, 0],
    "WingLeftEdge": [0, 0, 0],
    "WingNewMainRight": [0, 0, 0],
    "WingNewMainLeft": [0, 0, 0],
    "WingRightArm2": [0, 0, 0],
    "WingLeftArm2": [0, 0, 0],
}

# 各体型不需要的部件。隐藏一个骨骼时，它的整棵子树都会一起移除。
# 这些集合与 statue_pose_0 里的 scale=0 一致，作为没有动画文件时的兜底。
_FLIPPERS = (
    "FrontFlipperLeft",
    "FrontFlipperRight",
    "BackFlipperLeft",
    "BackFlipperRight",
    "FrontFlipperEdgeLeft",
    "FrontFlipperEdgeRight",
    "BackFlipperEdgeLeft",
    "BackFlipperEdgeRight",
)

BODY_HIDDEN_BONES: dict[str, tuple[str, ...]] = {
    # 中央体型：保留大翅膀，隐藏小翼和蹼
    "center": ("SmallWingLeft", "SmallWingRight", *_FLIPPERS),
    # 东方体型：隐藏大翼，使用小翼
    "east": ("WingLeftArm", "WingRightArm", *_FLIPPERS),
    # 西方体型：保留大翼与后腿，隐藏前腿、小翼和蹼
    "west": (
        "FrontLegLeft",
        "FrontLegRight",
        "SmallWingLeft",
        "SmallWingRight",
        *_FLIPPERS,
    ),
    # 北方体型：悬浮姿态，四条腿、小翼和蹼都隐藏
    "north": (
        "FrontLegLeft",
        "FrontLegRight",
        "BackLegLeft",
        "BackLegRight",
        "SmallWingLeft",
        "SmallWingRight",
        *_FLIPPERS,
    ),
    # 南方体型：隐藏大翼，使用小翼
    "south": ("WingLeftArm", "WingRightArm", *_FLIPPERS),
}


def _rot_x(deg: float) -> np.ndarray:
    r = math.radians(deg * ROT_SIGNS[0])
    c, s = math.cos(r), math.sin(r)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]], dtype=float)


def _rot_y(deg: float) -> np.ndarray:
    r = math.radians(deg * ROT_SIGNS[1])
    c, s = math.cos(r), math.sin(r)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], dtype=float)


def _rot_z(deg: float) -> np.ndarray:
    r = math.radians(deg * ROT_SIGNS[2])
    c, s = math.cos(r), math.sin(r)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], dtype=float)


def rotation_matrix(deg) -> np.ndarray:
    """Bedrock: x 先转，然后 y，最后 z。"""
    return _rot_z(deg[2]) @ _rot_y(deg[1]) @ _rot_x(deg[0])


def _translate(v) -> np.ndarray:
    m = np.eye(4)
    m[:3, 3] = v
    return m


def _rot4(r: np.ndarray) -> np.ndarray:
    m = np.eye(4)
    m[:3, :3] = r
    return m


def _scale4(s) -> np.ndarray:
    m = np.eye(4)
    m[0, 0], m[1, 1], m[2, 2] = s
    return m


@dataclass
class Cube:
    bone: str
    origin: np.ndarray          # 骨骼局部空间中的（膨胀后）最小角
    size: np.ndarray            # 膨胀后尺寸
    matrix: np.ndarray          # 骨骼局部 -> 世界
    world_corners: np.ndarray   # 8x3
    face_uv: tuple | None       # (face, uv0, uv_size) 用于零厚度面片
    alpha_coverage: float
    face_uvs: dict[str, tuple[np.ndarray, np.ndarray]] | None = None
    visible: bool = True        # 所有非退化面均完全透明时为 False（不参与体素化）
    eye: bool = False           # 眼睛块：按贴花投到头部外表面，避免颜色被稀释


@dataclass
class BonePose:
    """相对绑定姿态的增量（Bedrock/GeckoLib 动画语义）。"""

    rotation: np.ndarray | None = None
    position: np.ndarray | None = None
    scale: np.ndarray | None = None


def _vec3(value: Any) -> np.ndarray | None:
    """解析 [x,y,z] / {"vector":[x,y,z]} / 标量；Molang 字符串按缺失处理。"""
    if isinstance(value, dict):
        if "vector" in value:
            value = value["vector"]
        elif "0.0" in value:
            value = value["0.0"]
        else:
            return None
    if isinstance(value, str):
        return None
    if isinstance(value, (int, float)):
        return np.array([float(value)] * 3)
    if isinstance(value, list):
        if len(value) == 3 and all(isinstance(v, (int, float)) for v in value):
            return np.array(value, dtype=float)
        if len(value) == 1:
            return _vec3(value[0])
    return None


def load_statue_pose(path: str, pose_index: int = 0) -> tuple[dict[str, BonePose], str]:
    """读取体型动画文件中的 statue_pose_N。"""
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    animations = data.get("animations", {})
    pose_name = f"statue_pose_{pose_index}"
    entry = animations.get(pose_name)
    if entry is None:
        available = sorted(k for k in animations if k.startswith("statue_pose_"))
        raise SystemExit(f"{path} 中没有 {pose_name}；可用: {available}")
    pose: dict[str, BonePose] = {}
    for bone, channels in entry.get("bones", {}).items():
        pose[bone] = BonePose(
            rotation=_vec3(channels.get("rotation")),
            position=_vec3(channels.get("position")),
            scale=_vec3(channels.get("scale")),
        )
    return pose, pose_name


def _pose_value(channel: Any, time: float = 0.0) -> np.ndarray | None:
    """从动画通道取某一时刻的向量；支持直接向量/vector/pre/post/关键帧。"""
    if channel is None:
        return None
    value = channel
    if isinstance(value, dict) and not any(k in value for k in ("vector", "pre", "post")):
        keyed = []
        for k in value:
            try:
                keyed.append((float(k), k))
            except (TypeError, ValueError):
                return None
        if not keyed:
            return None
        keyed.sort()
        chosen = None
        for t, k in keyed:
            if abs(t - time) < 1e-6:
                chosen = value[k]
                break
            if t <= time:
                chosen = value[k]
        if chosen is None:
            chosen = value[keyed[0][1]]
        value = chosen
    while isinstance(value, dict):
        for k in ("post", "pre", "vector"):
            if k in value:
                value = value[k]
                break
        else:
            return None
    return _vec3(value)


def load_animation_pose(
    path: str, name: str, time: float = 0.0
) -> tuple[dict[str, BonePose], str]:
    """读取任意动画在指定时刻的静态姿态（Molang 通道按缺失处理）。"""
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    entry = data.get("animations", {}).get(name)
    if entry is None:
        available = sorted(data.get("animations", {}))
        raise SystemExit(f"{path} 中没有动画 {name}；可用: {available}")
    pose: dict[str, BonePose] = {}
    for bone, channels in entry.get("bones", {}).items():
        pose[bone] = BonePose(
            rotation=_pose_value(channels.get("rotation"), time),
            position=_pose_value(channels.get("position"), time),
            scale=_pose_value(channels.get("scale"), time),
        )
    return pose, name


def targets_to_delta(bones, targets: dict[str, list[float]]) -> dict[str, BonePose]:
    """把“目标绝对旋转”换算成相对绑定姿态的增量。"""
    by_name = {b["name"]: b for b in bones}
    out: dict[str, BonePose] = {}
    for name, target in targets.items():
        if name not in by_name:
            continue
        rest = np.array(by_name[name].get("rotation", [0, 0, 0]), dtype=float)
        out[name] = BonePose(rotation=np.array(target, dtype=float) - rest)
    return out


def compute_hidden_bones(
    bones,
    pose: dict[str, BonePose],
    extra_hidden: tuple[str, ...] = (),
) -> set[str]:
    """收集需要隐藏的骨骼，并扩展到整棵子树。"""
    by_name = {b["name"]: b for b in bones}
    children: dict[str | None, list[str]] = {}
    for b in bones:
        children.setdefault(b.get("parent"), []).append(b["name"])

    roots: set[str] = set()
    for name, p in pose.items():
        if name not in by_name or p.scale is None:
            continue
        if float(np.max(np.abs(p.scale))) < 1e-4:
            roots.add(name)
    for name in extra_hidden:
        if name in by_name:
            roots.add(name)

    hidden: set[str] = set()
    stack = list(roots)
    while stack:
        name = stack.pop()
        if name in hidden:
            continue
        hidden.add(name)
        stack.extend(children.get(name, []))
    return hidden


def load_geometry(path: str):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    geo = data["minecraft:geometry"][0]
    bones = geo["bones"]
    return data, geo, bones


def build_world_matrices(
    bones,
    pose: dict[str, BonePose] | None = None,
    extra_hidden: tuple[str, ...] = (),
):
    """按绑定姿态 + 动画增量构建世界矩阵。

    rotation = rest + anim
    position = pivot + anim_position
    scale    = anim_scale（绕 pivot 缩放，并影响整棵子树）
    scale≈0 的骨骼与 extra_hidden 会连同子树一起跳过。
    """
    pose = pose or {}
    by_name = {b["name"]: b for b in bones}
    children: dict[str | None, list[str]] = {}
    for b in bones:
        children.setdefault(b.get("parent"), []).append(b["name"])

    hidden = compute_hidden_bones(bones, pose, extra_hidden)
    world: dict[str, np.ndarray] = {}

    def walk(name: str, parent_matrix: np.ndarray) -> None:
        if name in hidden:
            return
        b = by_name[name]
        pivot = np.array(b.get("pivot", [0, 0, 0]), dtype=float)
        rotation = np.array(b.get("rotation", [0, 0, 0]), dtype=float)
        position = np.zeros(3)
        scale = np.ones(3)
        p = pose.get(name)
        if p is not None:
            if p.rotation is not None:
                rotation = rotation + p.rotation
            if p.position is not None:
                position = position + p.position
            if p.scale is not None:
                scale = scale * p.scale
        # scale=0 的骨骼已在 hidden 中；这里避免非零极小值导致矩阵不可逆
        scale = np.where(np.abs(scale) < 1e-6, 1e-6, scale)
        local = (
            _translate(pivot + position)
            @ _rot4(rotation_matrix(rotation))
            @ _scale4(scale)
            @ _translate(-pivot)
        )
        m = parent_matrix @ local
        world[name] = m
        for child in children.get(name, []):
            walk(child, m)

    for root in [b["name"] for b in bones if "parent" not in b]:
        walk(root, np.eye(4))
    return by_name, world, hidden


def _box_uv_layout(uv, size):
    """Bedrock 列表式 box UV 的六面矩形。"""
    u, v = float(uv[0]), float(uv[1])
    w, h, d = (float(x) for x in size)
    return {
        "up": (np.array([u + d, v]), np.array([w, d])),
        "down": (np.array([u + d + w, v]), np.array([w, d])),
        "east": (np.array([u, v + d]), np.array([d, h])),
        "north": (np.array([u + d, v + d]), np.array([w, h])),
        "west": (np.array([u + d + w, v + d]), np.array([d, h])),
        "south": (np.array([u + d + w + d, v + d]), np.array([w, h])),
    }


def _cube_face_uvs(cube: dict, base_size) -> dict[str, tuple[np.ndarray, np.ndarray]] | None:
    uv = cube.get("uv")
    if isinstance(uv, dict):
        out: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        for face, entry in uv.items():
            if not isinstance(entry, dict):
                continue
            p = entry.get("uv")
            s = entry.get("uv_size")
            if p is None or s is None:
                continue
            out[face] = (np.array(p, dtype=float), np.array(s, dtype=float))
        return out or None
    if isinstance(uv, list) and len(uv) >= 2:
        return _box_uv_layout(uv, base_size)
    return None


def _face_uv(cube: dict, thin_axis: int):
    uv = cube.get("uv")
    if not isinstance(uv, dict):
        return None
    face_names = {
        0: ("east", "west"),
        1: ("up", "down"),
        2: ("north", "south"),
    }[thin_axis]
    best = None
    best_area = 0.0
    for face in face_names:
        entry = uv.get(face)
        if not entry:
            continue
        us, vs = entry.get("uv_size", [0, 0])
        area = abs(us * vs)
        if area > best_area:
            best_area = area
            best = (face, entry["uv"], (us, vs))
    return best


def collect_cubes(
    bones,
    world,
    alpha_texture: str | None,
    alpha_threshold: int,
    alpha_scale: float,
) -> list[Cube]:
    by_name = {b["name"]: b for b in bones}

    # 根骨骼过滤：只保留龙本体
    roots = {b["name"] for b in bones if "parent" not in b}
    root_of: dict[str, str] = {}
    for b in bones:
        name = b["name"]
        cur = name
        while by_name[cur].get("parent"):
            cur = by_name[cur]["parent"]
        root_of[name] = cur

    tex = None
    tex_w = tex_h = 0
    if alpha_texture:
        try:
            from PIL import Image
        except ImportError as exc:
            raise SystemExit("使用 --alpha-texture 需要 Pillow: pip install pillow") from exc
        img = Image.open(alpha_texture).convert("RGBA")
        tex = np.array(img)
        tex_h, tex_w = tex.shape[:2]

    cubes: list[Cube] = []
    for b in bones:
        name = b["name"]
        if not b.get("cubes"):
            continue
        if name not in world:
            continue
        if (
            name in EXCLUDE_BONES
            or "Claws" in name
            or name.startswith("Magic")
            or root_of[name] != "MolangHandlerDragon"
        ):
            continue

        for c in b["cubes"]:
            base_size = np.array(c["size"], dtype=float)
            origin = np.array(c["origin"], dtype=float)
            size = np.array(c["size"], dtype=float)
            inflate = float(c.get("inflate", 0.0))
            origin = origin - inflate
            size = np.maximum(size + 2.0 * inflate, 0.0)

            m = world[name].copy()
            if "rotation" in c:
                pivot = np.array(c.get("pivot", [0, 0, 0]), dtype=float)
                m = m @ _translate(pivot) @ _rot4(rotation_matrix(c["rotation"])) @ _translate(-pivot)

            corners = []
            for dx in (0, 1):
                for dy in (0, 1):
                    for dz in (0, 1):
                        corners.append(
                            [
                                origin[0] + dx * size[0],
                                origin[1] + dy * size[1],
                                origin[2] + dz * size[2],
                                1.0,
                            ]
                        )
            corners = np.array(corners)
            world_corners = (m @ corners.T).T[:, :3]

            face_uv = None
            coverage = 1.0
            face_uvs = _cube_face_uvs(c, base_size)
            if tex is not None and size.min() < 0.01:
                thin_axis = int(np.argmin(size))
                face_uv = _face_uv(c, thin_axis)
                if face_uv is not None:
                    coverage = _alpha_coverage(face_uv, tex, alpha_scale, alpha_threshold)
                    # 主面完全透明时改用背面（模型常只给可见侧画纹理），
                    # 否则翼缘等面片会被整块跳过。
                    if coverage < 0.01:
                        opposite = {
                            "up": "down", "down": "up",
                            "east": "west", "west": "east",
                            "north": "south", "south": "north",
                        }.get(face_uv[0])
                        uv = c.get("uv")
                        entry = uv.get(opposite) if isinstance(uv, dict) else None
                        if entry:
                            cand = (
                                opposite,
                                entry["uv"],
                                tuple(entry.get("uv_size", [0, 0])),
                            )
                            cov2 = _alpha_coverage(
                                cand, tex, alpha_scale, alpha_threshold
                            )
                            if cov2 > coverage:
                                face_uv, coverage = cand, cov2
                    # 有皮肤时不再把低覆盖的面片回退成实心；让 alpha 直接决定
                    # 哪些位置可见。没有 face_uv 的面片才会保持实心。

            # 体素化前的可见性裁剪：所有非退化面都完全透明时，
            # 该立方体不可能产生任何可见方块，直接标记为不可见。
            # 仍保留在列表里用于计算包围盒，避免剔除后整个体素网格
            # 原点/对齐发生偏移。
            visible = True
            if tex is not None and face_uvs:
                visible = _cube_texture_visible(
                    base_size, face_uvs, tex, alpha_scale, alpha_threshold
                )

            lower = name.lower()
            is_eye = "eye" in lower and "brow" not in lower

            cubes.append(
                Cube(
                    bone=name,
                    origin=origin,
                    size=size,
                    matrix=m,
                    world_corners=world_corners,
                    face_uv=face_uv,
                    alpha_coverage=coverage,
                    face_uvs=face_uvs,
                    visible=visible,
                    eye=is_eye,
                )
            )
    return cubes


def _uv_pixel_range(
    uv0, uv_size, tex_w: int, tex_h: int, alpha_scale: float
) -> tuple[int, int, int, int] | None:
    """UV 矩形对应的纹素闭区间。

    UV 的 1.0 端点正好落在矩形右/下边界上，直接 astype(int) 会额外
    采样到相邻 1 个纹素；对完全透明的零厚度面片来说，这一列/行往往
    属于旁边不透明的纹理岛，会在边缘生成孤立方块噪点。这里把范围
    限制在 [floor(lo), ceil(hi)-1]，只取矩形真正覆盖的纹素。
    """
    scale = alpha_scale if alpha_scale > 0 else 1.0
    xa = float(uv0[0]) * scale
    xb = float(uv0[0] + uv_size[0]) * scale
    ya = float(uv0[1]) * scale
    yb = float(uv0[1] + uv_size[1]) * scale
    x0 = int(math.floor(min(xa, xb)))
    x1 = int(math.ceil(max(xa, xb))) - 1
    y0 = int(math.floor(min(ya, yb)))
    y1 = int(math.ceil(max(ya, yb))) - 1
    if x1 < 0 or y1 < 0 or x0 >= tex_w or y0 >= tex_h:
        return None
    x0, x1 = max(0, x0), min(tex_w - 1, x1)
    y0, y1 = max(0, y0), min(tex_h - 1, y1)
    if x1 < x0 or y1 < y0:
        return None
    return x0, x1, y0, y1


def _uv_sample(tex: np.ndarray, uv0, uv_size, uu, vv, alpha_scale: float):
    """按 UV 采样纹理，并把结果限制在 UV 矩形内部。"""
    h, w = tex.shape[:2]
    bounds = _uv_pixel_range(uv0, uv_size, w, h, alpha_scale)
    if bounds is None:
        return None
    x0, x1, y0, y1 = bounds
    scale = alpha_scale if alpha_scale > 0 else 1.0
    tu = (float(uv0[0]) + np.asarray(uu) * float(uv_size[0])) * scale
    tv = (float(uv0[1]) + np.asarray(vv) * float(uv_size[1])) * scale
    ix = np.clip(np.floor(tu).astype(np.int64), x0, x1)
    iy = np.clip(np.floor(tv).astype(np.int64), y0, y1)
    return tex[iy, ix]


def _alpha_coverage(face_uv, tex, alpha_scale: float, threshold: int) -> float:
    _, uv0, uv_size = face_uv
    h, w = tex.shape[:2]
    nu = max(2, min(64, int(abs(uv_size[0]))))
    nv = max(2, min(64, int(abs(uv_size[1]))))
    uu = np.linspace(0.0, 1.0, nu)
    vv = np.linspace(0.0, 1.0, nv)
    u, v = np.meshgrid(uu, vv, indexing="ij")
    sample = _uv_sample(tex, uv0, uv_size, u, v, alpha_scale)
    if sample is None:
        return 0.0
    return float((sample[..., 3] > threshold).mean())


def _uv_has_opaque(
    uv0, uv_size, tex: np.ndarray, alpha_scale: float, threshold: int
) -> bool:
    """UV 矩形内是否存在任何不透明纹素（全分辨率，避免漏掉细小细节）。"""
    h, w = tex.shape[:2]
    bounds = _uv_pixel_range(uv0, uv_size, w, h, alpha_scale)
    if bounds is None:
        return False
    x0, x1, y0, y1 = bounds
    return bool((tex[y0 : y1 + 1, x0 : x1 + 1, 3] > threshold).any())


def _cube_texture_visible(
    base_size: np.ndarray,
    face_uvs: dict[str, tuple[np.ndarray, np.ndarray]],
    tex: np.ndarray,
    alpha_scale: float,
    threshold: int,
) -> bool:
    """立方体是否存在可见面；零厚度立方体只检查两个非退化面。"""
    for face, (uv0, uv_size) in face_uvs.items():
        axes = _FACE_AXES.get(face)
        if axes is None:
            continue
        a, b, _ = axes
        if base_size[a] <= 1e-9 or base_size[b] <= 1e-9:
            continue
        if _uv_has_opaque(uv0, uv_size, tex, alpha_scale, threshold):
            return True
    return False


# ---------------------------------------------------------------------------
# 体素化
# ---------------------------------------------------------------------------

def dilate3(mask: np.ndarray, iterations: int) -> np.ndarray:
    """3x3x3 二值膨胀，numpy 实现，避免 scipy 依赖。"""
    for _ in range(iterations):
        p = np.pad(mask, 1, constant_values=False)
        out = mask.copy()
        sx, sy, sz = mask.shape
        for dx in (0, 1, 2):
            for dy in (0, 1, 2):
                for dz in (0, 1, 2):
                    out |= p[dx : dx + sx, dy : dy + sy, dz : dz + sz]
        mask = out
    return mask


def _quantize_chunk(
    occ: np.ndarray,
    surf: np.ndarray | None,
    k: int,
    keep_any_solid: bool,
    block_any: np.ndarray | None = None,
) -> np.ndarray:
    """量化一段 x 切片内的子体素（供 quantize_blocks 分片调用）。"""
    nbx, nby, nbz = occ.shape[0] // k, occ.shape[1] // k, occ.shape[2] // k
    h = k // 2
    occ_b = occ.reshape(nbx, k, nby, k, nbz, k)

    # 雕像通常只占包围盒的不到 1%；先压缩到“有实体的方块”，
    # 后续 11 种形状的代价只在活跃方块上计算，避免数十个
    # 8M 级 float32 临时数组把 Pyodide 的内存和带宽吃满。
    # block_any 可由体素化阶段顺带记录，省掉一次 5 亿格的全图扫描。
    if block_any is None:
        block_any = occ_b.any(axis=(1, 3, 5))
    active = np.flatnonzero(np.asarray(block_any).ravel())
    out = np.zeros(nbx * nby * nbz, dtype=np.int16)
    if active.size == 0:
        return out.reshape(nbx, nby, nbz)

    # 8 个卦限内的实体子体素数量，只保留活跃方块。
    # 一次性按坐标 gather 出活跃方块的 4×4×4 子体素，再沿三个半轴求和；
    # 比逐卦限 transpose + ascontiguousarray 快约 3 倍且结果完全一致。
    bx = active // (nby * nbz)
    rem = active % (nby * nbz)
    by = rem // nbz
    bz = rem % nbz
    sub = occ_b[bx, :, by, :, bz, :]
    counts = sub.reshape(active.size, 2, h, 2, h, 2, h).sum(
        axis=(2, 4, 6), dtype=np.float32
    )
    # reshape 后最后一维顺序即 (ox, oy, oz) 的 C 序：ox*4 + oy*2 + oz。
    filled = np.ascontiguousarray(counts.reshape(active.size, 8).T)

    surf_count = None
    if not keep_any_solid:
        surf_count = (
            surf.reshape(nbx, k, nby, k, nbz, k)
            .sum(axis=(1, 3, 5), dtype=np.float32)
            .ravel()[active]
        )

    cells_oct = float(h * h * h)
    cells_all = cells_oct * 8.0
    total = filled.sum(axis=0)
    # filled 的行顺序是 (ox, oy, oz) 的 C 序：ox*4 + oy*2 + oz。
    top_east = filled[6] + filled[7]
    top_west = filled[2] + filled[3]
    top_south = filled[3] + filled[7]
    top_north = filled[2] + filled[6]
    bottom_east = filled[4] + filled[5]
    bottom_west = filled[0] + filled[1]
    bottom_south = filled[1] + filled[5]
    bottom_north = filled[0] + filled[4]
    bottom = bottom_west + bottom_east
    top = top_west + top_east

    empty = cells_oct - filled
    e_all = empty.sum(axis=0)
    # 与旧版 etotal(oxs/oys/ozs) 完全一致的组合（注意组合取的是对侧）。
    e_ox0_oy1 = empty[2] + empty[3]
    e_ox1_oy1 = empty[6] + empty[7]
    e_oz0_oy1 = empty[2] + empty[6]
    e_oz1_oy1 = empty[3] + empty[7]
    e_ox0_oy0 = empty[0] + empty[1]
    e_ox1_oy0 = empty[4] + empty[5]
    e_oz0_oy0 = empty[0] + empty[4]
    e_oz1_oy0 = empty[1] + empty[5]
    e_bottom = e_ox0_oy0 + e_ox1_oy0
    e_top = e_ox0_oy1 + e_ox1_oy1

    vol_full = cells_all
    vol_slab = cells_all * 0.5
    vol_stair = cells_all * 0.75

    costs = np.empty((11, active.size), dtype=np.float32)
    costs[0] = e_all * 0.12 + vol_full * 0.02
    costs[1] = top * 1.0 + e_bottom * 0.12 + vol_slab * 0.02
    costs[2] = bottom * 1.0 + e_top * 0.12 + vol_slab * 0.02
    costs[3] = top_east * 1.0 + e_ox0_oy1 * 0.12 + vol_stair * 0.02
    costs[4] = top_west * 1.0 + e_ox1_oy1 * 0.12 + vol_stair * 0.02
    costs[5] = top_south * 1.0 + e_oz0_oy1 * 0.12 + vol_stair * 0.02
    costs[6] = top_north * 1.0 + e_oz1_oy1 * 0.12 + vol_stair * 0.02
    costs[7] = bottom_east * 1.0 + e_ox0_oy0 * 0.12 + vol_stair * 0.02
    costs[8] = bottom_west * 1.0 + e_ox1_oy0 * 0.12 + vol_stair * 0.02
    costs[9] = bottom_south * 1.0 + e_oz0_oy0 * 0.12 + vol_stair * 0.02
    costs[10] = bottom_north * 1.0 + e_oz1_oy0 * 0.12 + vol_stair * 0.02

    best = np.argmin(costs, axis=0).astype(np.int16) + 1
    if keep_any_solid:
        # 表面壳模式：单个可见子体素也要保留，否则薄壳会被当成噪点删掉
        keep = total > 0
    else:
        best_cost = costs.min(axis=0)
        keep = (surf_count > 0) | (total >= best_cost)
    out[active] = np.where(keep, best, 0).astype(np.int16)
    return out.reshape(nbx, nby, nbz)


def quantize_blocks(
    occ: np.ndarray,
    surf: np.ndarray,
    k: int,
    keep_any_solid: bool = False,
    slab_blocks: int = 4,
    block_any: np.ndarray | None = None,
) -> np.ndarray:
    """把 K^3 子体素量化为方块状态（按 x 分片，控制内存峰值）。

    候选顺序与 BLOCK_STATES[1:] 一致：
      1 整块, 2 下半砖, 3 上半砖,
      4-7 下楼梯 west/east/north/south,
      8-11 上楼梯 west/east/north/south。
    代价: 缺失实体 1.0 + 多出空气 0.12 + 体积 0.02。

    大雕像的体素网格可达数亿格；整块量化会同时创建多个
    float32 临时数组（数 GB）。方块状态只依赖本块内的 K^3 子体素，
    因此按 x 切片逐段量化，结果与整块计算完全一致。
    """
    nbx, nby, nbz = occ.shape[0] // k, occ.shape[1] // k, occ.shape[2] // k
    out = np.zeros((nbx, nby, nbz), dtype=np.int16)
    for x0 in range(0, nbx, slab_blocks):
        x1 = min(nbx, x0 + slab_blocks)
        occ_chunk = occ[x0 * k : x1 * k]
        surf_chunk = None if keep_any_solid else surf[x0 * k : x1 * k]
        any_chunk = None if block_any is None else block_any[x0:x1]
        out[x0:x1] = _quantize_chunk(
            occ_chunk, surf_chunk, k, keep_any_solid, any_chunk
        )
    return out


def _collapse_vertical_stairs(blocks: np.ndarray) -> int:
    """消除同一 (x,z) 柱上 y 与 y+1 叠放的楼梯。

    楼梯只适合横向台阶；两格竖直相连都量化成楼梯时，会在同一柱上形成
    竖直锯齿。这里把每段连续竖排楼梯除顶端外全部压成整块；顶端若被
    整块盖住也一并压成整块，避免留下被埋住的楼梯。
    返回被修改的方块数。
    """
    stairs = (blocks >= 4) & (blocks <= 11)
    if not stairs.any():
        return 0

    upper_is_stair = np.zeros_like(stairs)
    upper_is_stair[:, :-1, :] = stairs[:, 1:, :]
    lower_is_stair = np.zeros_like(stairs)
    lower_is_stair[:, 1:, :] = stairs[:, :-1, :]
    above = np.zeros_like(blocks)
    above[:, :-1, :] = blocks[:, 1:, :]

    convert = (stairs & upper_is_stair) | (
        stairs & lower_is_stair & ~upper_is_stair & (above == 1)
    )
    changed = int(convert.sum())
    if changed:
        blocks[convert] = 1
    return changed


def _flip_exposed_top_stairs(blocks: np.ndarray) -> int:
    """把雕像顶面暴露的倒置楼梯翻正。

    上半楼梯（8-11）适合表现屋檐/悬挑的下表面。但顶面壳体只有半格厚，
    量化时也容易把顶面匹配成上半楼梯，于是顶部出现“倒置台阶”。
    这里只翻转同时满足“上方是空气、下方是实体”的上半楼梯：它必然位于
    顶面且有支撑，翻成同朝向的下半楼梯（4-7）。下方悬空（悬挑底面）或
    上方仍被实体压住的合法倒置楼梯不受影响。
    返回被翻转的方块数。
    """
    top = (blocks >= 8) & (blocks <= 11)
    if not top.any():
        return 0
    above_air = np.zeros_like(top)
    above_air[:, :-1, :] = blocks[:, 1:, :] == 0
    above_air[:, -1, :] = True  # 裁剪后最上层朝外即空气
    below_solid = np.zeros_like(top)
    below_solid[:, 1:, :] = blocks[:, :-1, :] > 0
    convert = top & above_air & below_solid
    changed = int(convert.sum())
    if changed:
        blocks[convert] -= 4
    return changed


def voxelize(
    cubes: list[Cube],
    units_per_block: float,
    cell_units: float,
    alpha_texture: str | None,
    alpha_threshold: int,
    alpha_scale: float,
    dilate_solid: int,
) -> tuple[np.ndarray, np.ndarray]:
    """
    返回:
      blocks: int16 (bx,by,bz)，0=空气，1..N 为调色板索引
      size:   (sx, sy, sz) 方块尺寸
    """
    k = int(round(units_per_block / cell_units))
    if k not in (2, 4, 8):
        raise SystemExit("units_per_block / cell_units 必须是 2、4 或 8")

    pts = np.vstack([c.world_corners for c in cubes])
    mn = pts.min(0)
    mx = pts.max(0)
    pad = 2.0 * cell_units
    origin = mn - pad
    dims = np.ceil((mx - mn + 2.0 * pad) / cell_units).astype(int)
    dims = (dims + k - 1) // k * k
    nx, ny, nz = (int(v) for v in dims)

    xs = origin[0] + (np.arange(nx) + 0.5) * cell_units
    ys = origin[1] + (np.arange(ny) + 0.5) * cell_units
    zs = origin[2] + (np.arange(nz) + 0.5) * cell_units

    solid = np.zeros((nx, ny, nz), dtype=bool)
    sheet = np.zeros((nx, ny, nz), dtype=bool)

    tex = None
    tex_h = tex_w = 0
    if alpha_texture:
        try:
            from PIL import Image
        except ImportError as exc:
            raise SystemExit("使用 --alpha-texture 需要 Pillow: pip install pillow") from exc
        img = Image.open(alpha_texture).convert("RGBA")
        tex = np.array(img)
        tex_h, tex_w = tex.shape[:2]

    def cell_slice(lo, hi, axis_vals, axis_origin):
        i0 = max(0, int(math.floor((lo - axis_origin) / cell_units)) - 1)
        i1 = min(len(axis_vals) - 1, int(math.ceil((hi - axis_origin) / cell_units)) + 1)
        return i0, i1

    for cube in cubes:
        o = cube.origin
        s = cube.size
        m = cube.matrix
        rot = m[:3, :3]
        trans = m[:3, 3]
        inv = np.linalg.inv(m)
        lo = cube.world_corners.min(0)
        hi = cube.world_corners.max(0)
        i0, i1 = cell_slice(lo[0], hi[0], xs, origin[0])
        j0, j1 = cell_slice(lo[1], hi[1], ys, origin[1])
        k0, k1 = cell_slice(lo[2], hi[2], zs, origin[2])
        if i1 < i0 or j1 < j0 or k1 < k0:
            continue

        if s.min() < 0.01:
            # 零厚度/极薄面片：采样中面，可用 alpha 裁剪
            thin = int(np.argmin(s))
            long_axes = [a for a in range(3) if a != thin]
            a, b = long_axes
            na = max(2, int(math.ceil(s[a] / (cell_units * 0.4))) + 1)
            nb = max(2, int(math.ceil(s[b] / (cell_units * 0.4))) + 1)
            na = min(na, 800)
            nb = min(nb, 800)
            uu = np.linspace(0.0, s[a], na)
            vv = np.linspace(0.0, s[b], nb)
            u, v = np.meshgrid(uu, vv, indexing="ij")
            local = np.zeros((na * nb, 3), dtype=float)
            local[:, thin] = o[thin] + s[thin] * 0.5
            local[:, a] = o[a] + u.ravel()
            local[:, b] = o[b] + v.ravel()

            keep = np.ones(len(local), dtype=bool)
            if tex is not None and cube.face_uv is not None:
                face, uv0, uv_size = cube.face_uv
                if thin == 1:
                    ta, tb = 0, 2
                elif thin == 0:
                    ta, tb = 2, 1
                else:
                    ta, tb = 0, 1
                sample = _uv_sample(
                    tex,
                    uv0,
                    uv_size,
                    u.ravel() / max(s[a], 1e-9),
                    v.ravel() / max(s[b], 1e-9),
                    alpha_scale,
                )
                if sample is None:
                    keep = np.zeros(len(local), dtype=bool)
                else:
                    keep = sample[..., 3] > alpha_threshold

            world = (rot @ local.T).T + trans
            ix = np.floor((world[:, 0] - origin[0]) / cell_units).astype(int)
            iy = np.floor((world[:, 1] - origin[1]) / cell_units).astype(int)
            iz = np.floor((world[:, 2] - origin[2]) / cell_units).astype(int)
            msk = (
                (ix >= 0) & (ix < nx)
                & (iy >= 0) & (iy < ny)
                & (iz >= 0) & (iz < nz)
                & keep
            )
            sheet[ix[msk], iy[msk], iz[msk]] = True
        else:
            i_idx = np.arange(i0, i1 + 1)
            j_idx = np.arange(j0, j1 + 1)
            k_idx = np.arange(k0, k1 + 1)
            ii, jj, kk = np.meshgrid(i_idx, j_idx, k_idx, indexing="ij")
            p = np.stack([xs[ii], ys[jj], zs[kk]], axis=-1).reshape(-1, 3)
            # 骨骼可能带非均匀 scale，必须用仿射逆矩阵而不是转置
            local = p @ inv[:3, :3].T + inv[:3, 3]
            inside = np.all(
                (local >= o - 1e-4) & (local <= o + s + 1e-4), axis=1
            ).reshape(ii.shape)
            sl = (slice(i0, i1 + 1), slice(j0, j1 + 1), slice(k0, k1 + 1))
            solid[sl] |= inside

    if dilate_solid > 0:
        solid = dilate3(solid, dilate_solid)

    # bool 占用图即可，避免 2 GB 级 float32 临时数组（Pyodide 更容易 OOM）。
    occ = solid | sheet
    surf = sheet

    # 按 K^3 子体素一次性聚合，避免逐方块 Python 循环
    blocks = quantize_blocks(occ, surf, k)

    # 裁掉空气边
    idx = np.argwhere(blocks > 0)
    if len(idx) == 0:
        raise SystemExit("模型体素化为空，请提高分辨率或检查输入")
    lo = idx.min(0)
    hi = idx.max(0)
    blocks = blocks[lo[0] : hi[0] + 1, lo[1] : hi[1] + 1, lo[2] : hi[2] + 1]
    _flip_exposed_top_stairs(blocks)
    _collapse_vertical_stairs(blocks)
    return blocks, tuple(int(v) for v in blocks.shape)


# ---------------------------------------------------------------------------
# 方块调色板与形状候选
# ---------------------------------------------------------------------------

# 固定顺序，下标 0 是空气。顺序与 quantize_blocks() 的候选一致。
BLOCK_STATES: list[tuple[str, dict[str, str]] | None] = [
    None,
    ("minecraft:quartz_block", {}),
    ("minecraft:quartz_slab", {"type": "bottom"}),
    ("minecraft:quartz_slab", {"type": "top"}),
    ("minecraft:quartz_stairs", {"facing": "west", "half": "bottom", "shape": "straight"}),
    ("minecraft:quartz_stairs", {"facing": "east", "half": "bottom", "shape": "straight"}),
    ("minecraft:quartz_stairs", {"facing": "north", "half": "bottom", "shape": "straight"}),
    ("minecraft:quartz_stairs", {"facing": "south", "half": "bottom", "shape": "straight"}),
    ("minecraft:quartz_stairs", {"facing": "west", "half": "top", "shape": "straight"}),
    ("minecraft:quartz_stairs", {"facing": "east", "half": "top", "shape": "straight"}),
    ("minecraft:quartz_stairs", {"facing": "north", "half": "top", "shape": "straight"}),
    ("minecraft:quartz_stairs", {"facing": "south", "half": "top", "shape": "straight"}),
]


_FACE_AXES = {
    "up": (0, 2, 1),
    "down": (0, 2, 1),
    "east": (2, 1, 0),
    "west": (2, 1, 0),
    "south": (0, 1, 2),
    "north": (0, 1, 2),
}
_FACE_NORMAL = {
    "up": np.array([0.0, 1.0, 0.0]),
    "down": np.array([0.0, -1.0, 0.0]),
    "east": np.array([1.0, 0.0, 0.0]),
    "west": np.array([-1.0, 0.0, 0.0]),
    "south": np.array([0.0, 0.0, 1.0]),
    "north": np.array([0.0, 0.0, -1.0]),
}
_FACE_SIGN = {
    "up": 1,
    "down": -1,
    "east": 1,
    "west": -1,
    "south": 1,
    "north": -1,
}
# Bedrock 标准面 UV 方向：u=沿物理轴 a 的比例，v=沿物理轴 b 的比例。
# 侧面 v 轴在纹理中向下；南/东面的 u 轴与 +X/+Z 相反。
_FACE_UV_SIGN = {
    "north": (1, -1),
    "south": (-1, -1),
    "east": (-1, -1),
    "west": (1, -1),
    "up": (1, 1),
    # 该模型的 down 面 UV 已用负 uv_size 编码了翻转，这里不再二次翻转
    "down": (1, 1),
}



def _colors_from_blocks(
    bc_sum: np.ndarray,
    bc_cnt: np.ndarray,
    blocks: np.ndarray,
) -> np.ndarray:
    """把方块级的颜色累加值变成平均色；缺失的方块用邻居/全局均值补齐。"""
    colors = np.zeros((*blocks.shape, 3), dtype=np.float32)
    known = bc_cnt > 0
    colors[known] = bc_sum[known] / bc_cnt[known, None]
    target = (blocks > 0) & ~known
    for _ in range(4):
        if not target.any():
            break
        p = np.pad(colors, ((1, 1), (1, 1), (1, 1), (0, 0)))
        c = np.pad(known.astype(np.int16), 1)
        s = (
            p[0:-2, 1:-1, 1:-1]
            + p[2:, 1:-1, 1:-1]
            + p[1:-1, 0:-2, 1:-1]
            + p[1:-1, 2:, 1:-1]
            + p[1:-1, 1:-1, 0:-2]
            + p[1:-1, 1:-1, 2:]
        )
        cnt = (
            c[0:-2, 1:-1, 1:-1]
            + c[2:, 1:-1, 1:-1]
            + c[1:-1, 0:-2, 1:-1]
            + c[1:-1, 2:, 1:-1]
            + c[1:-1, 1:-1, 0:-2]
            + c[1:-1, 1:-1, 2:]
        )
        upd = target & (cnt > 0)
        colors[upd] = s[upd] / cnt[upd, None]
        known |= upd
        target = (blocks > 0) & ~known
    if target.any():
        gm = colors[known].mean(0) if known.any() else np.array([200, 200, 200])
        colors[target] = gm
    return colors


def _paint_eye_decals(
    cubes: list[Cube],
    blocks: np.ndarray,
    bc_sum: np.ndarray,
    bc_cnt: np.ndarray,
    tex: np.ndarray,
    origin: np.ndarray,
    units_per_block: float,
    alpha_threshold: int,
    alpha_scale: float,
) -> None:
    """把眼睛块的虹膜纹理贴到头部外表面。

    模型里眼睛方块通常缩在颅骨内部（只比颅骨表面凸出 0.01 单位），
    而且 Bedrock per-face UV 的 east/west 名称与几何方向相反：
    虹膜（紫色/蓝色瞳孔）画在朝头内的那一面。按普通实体块采样时，
    眼睛颜色会和颅骨表面颜色混在一起被稀释，成品里几乎看不出眼睛。
    这里把眼睛块当作贴花：取虹膜所在面的 UV，投到实际朝外一侧的
    最外层方块上并直接覆盖颜色。
    """
    bshape = np.array(blocks.shape, dtype=int)
    flat_blocks = blocks.ravel()
    for cube in cubes:
        if not cube.visible or not cube.eye or not cube.face_uvs:
            continue
        if cube.size.min() < 0.01:
            continue
        o, s, m = cube.origin, cube.size, cube.matrix
        cx = float(o[0] + s[0] * 0.5)
        if abs(cx) < 1e-6:
            continue
        side = 1.0 if cx > 0 else -1.0
        out_face = "east" if side > 0 else "west"
        # east/west UV 名称与几何方向镜像：朝外的面用另一个名字的 UV。
        src = cube.face_uvs.get("west" if side > 0 else "east")
        if src is None:
            src = cube.face_uvs.get(out_face)
        if src is None:
            continue
        uv0, uv_size = src

        # 外侧平面（骨骼局部 x），沿 z/y 铺采样网格。
        plane = float(o[0] + (s[0] if side > 0 else 0.0))
        na = max(2, min(200, int(math.ceil(s[2] / (units_per_block * 0.25))) + 1))
        nb = max(2, min(200, int(math.ceil(s[1] / (units_per_block * 0.25))) + 1))
        uu = np.linspace(0.0, float(s[2]), na)
        vv = np.linspace(0.0, float(s[1]), nb)
        u, v = np.meshgrid(uu, vv, indexing="ij")
        local = np.tile(o, (u.size, 1)).astype(float)
        local[:, 0] = plane
        local[:, 1] = o[1] + v.ravel()
        local[:, 2] = o[2] + u.ravel()

        fu = u.ravel() / max(float(s[2]), 1e-9)
        fv = v.ravel() / max(float(s[1]), 1e-9)
        su, sv = _FACE_UV_SIGN[out_face]
        if su < 0:
            fu = 1.0 - fu
        if sv < 0:
            fv = 1.0 - fv
        sample = _uv_sample(tex, uv0, uv_size, fu, fv, alpha_scale)
        if sample is None:
            continue
        keep = sample[..., 3] > alpha_threshold
        if not keep.any():
            continue

        # 沿朝向向内推 0.1 个方块：落到眼睛所在的头部最外层方块。
        local[:, 0] = plane - side * units_per_block * 0.1
        world = local @ m[:3, :3].T + m[:3, 3]
        bidx = np.floor((world - origin) / units_per_block).astype(int)
        inside = keep & np.all((bidx >= 0) & (bidx < bshape), axis=1)
        if not inside.any():
            continue
        bidx = bidx[inside]
        rgb = sample[inside, :3].astype(np.float32)

        flat = np.ravel_multi_index(
            (bidx[:, 0], bidx[:, 1], bidx[:, 2]), blocks.shape
        )
        exists = flat_blocks[flat] > 0
        flat, rgb = flat[exists], rgb[exists]
        if len(flat) == 0:
            continue
        order = np.argsort(flat)
        flat, rgb = flat[order], rgb[order]
        uniq, start = np.unique(flat, return_index=True)
        counts = np.diff(np.append(start, len(flat)))
        sums = np.add.reduceat(rgb, start, axis=0)
        bx, by, bz = np.unravel_index(uniq, blocks.shape)
        bc_sum[bx, by, bz] = sums / counts[:, None]
        bc_cnt[bx, by, bz] = 1


def voxelize_textured(
    cubes: list[Cube],
    units_per_block: float,
    cell_units: float,
    alpha_texture: str,
    alpha_threshold: int,
    alpha_scale: float,
    shell_cells: int = 2,
) -> tuple[np.ndarray, np.ndarray, tuple[int, int, int]]:
    """带皮肤的体素化：按纹理表面采样，alpha 透明处不生成方块。

    - 实体方块只生成“表面壳”，不再无条件填满内部；
    - 所有非退化面均完全透明的立方体只参与包围盒计算，不参与采样；
    - 零厚度面片按 alpha 裁剪，透明覆盖率再低也不会回退成实心；
    - 每个输出方块记录采样到的皮肤 RGB，供上色使用。
    """
    try:
        from PIL import Image
    except ImportError as exc:
        raise SystemExit("使用皮肤纹理需要 Pillow: pip install pillow") from exc

    k = int(round(units_per_block / cell_units))
    if k not in (2, 4, 8):
        raise SystemExit("units_per_block / cell_units 必须是 2、4 或 8")

    pts = np.vstack([c.world_corners for c in cubes])
    mn = pts.min(0)
    mx = pts.max(0)
    pad = 2.0 * cell_units
    origin = mn - pad
    dims = np.ceil((mx - mn + 2.0 * pad) / cell_units).astype(int)
    dims = (dims + k - 1) // k * k
    nx, ny, nz = (int(v) for v in dims)
    nbx, nby, nbz = nx // k, ny // k, nz // k

    solid = np.zeros((nx, ny, nz), dtype=bool)
    # 零厚度面片直接在方块栅格上采样，保持 1 像素宽的锯齿/条纹
    plane_blocks = np.zeros((nbx, nby, nbz), dtype=bool)
    # 体素化时顺带记录哪些方块被写到，量化阶段就不必再扫一遍 5 亿格。
    block_any = np.zeros((nbx, nby, nbz), dtype=bool)
    bc_sum = np.zeros((nbx, nby, nbz, 3), dtype=np.float32)
    bc_cnt = np.zeros((nbx, nby, nbz), dtype=np.int32)

    img = Image.open(alpha_texture).convert("RGBA")
    tex = np.array(img)
    tex_h, tex_w = tex.shape[:2]
    default_rgb = np.array([200.0, 200.0, 200.0], dtype=np.float32)
    shell_cells = max(1, int(shell_cells))
    depths = (np.arange(shell_cells) + 0.5) * cell_units

    def add_color(world: np.ndarray, rgb: np.ndarray) -> None:
        if len(world) == 0:
            return
        bx = np.clip(
            np.floor((world[:, 0] - origin[0]) / units_per_block).astype(int),
            0,
            nbx - 1,
        )
        by = np.clip(
            np.floor((world[:, 1] - origin[1]) / units_per_block).astype(int),
            0,
            nby - 1,
        )
        bz = np.clip(
            np.floor((world[:, 2] - origin[2]) / units_per_block).astype(int),
            0,
            nbz - 1,
        )
        np.add.at(bc_sum, (bx, by, bz), rgb)
        np.add.at(bc_cnt, (bx, by, bz), 1)

    for cube in cubes:
        if not cube.visible:
            continue
        if cube.eye and cube.size.min() >= 0.01:
            # 眼睛块缩在头部内部，普通采样会把虹膜颜色稀释掉；
            # 量化后由 _paint_eye_decals 贴到外表面。
            continue
        o = cube.origin
        s = cube.size
        m = cube.matrix
        inv = np.linalg.inv(m)
        lo = cube.world_corners.min(0)
        hi = cube.world_corners.max(0)

        if s.min() < 0.01:
            # 零厚度面片：按“方块中心投影到面片”采样。
            # 不用子体素采样，否则 1 像素宽的锯齿会被“任意子体素占用”并成矩形。
            thin = int(np.argmin(s))
            a, b = [ax for ax in range(3) if ax != thin]
            b0 = np.floor((lo - origin) / units_per_block).astype(int) - 1
            b1 = np.ceil((hi - origin) / units_per_block).astype(int) + 1
            b0 = np.clip(b0, 0, [nbx - 1, nby - 1, nbz - 1])
            b1 = np.clip(b1, 0, [nbx - 1, nby - 1, nbz - 1])
            if np.any(b1 < b0):
                continue
            xs = origin[0] + (np.arange(b0[0], b1[0] + 1) + 0.5) * units_per_block
            ys = origin[1] + (np.arange(b0[1], b1[1] + 1) + 0.5) * units_per_block
            zs = origin[2] + (np.arange(b0[2], b1[2] + 1) + 0.5) * units_per_block
            ii, jj, kk = np.meshgrid(
                np.arange(len(xs)), np.arange(len(ys)), np.arange(len(zs)),
                indexing="ij",
            )
            p = np.stack([xs[ii], ys[jj], zs[kk]], axis=-1).reshape(-1, 3)
            local = p @ inv[:3, :3].T + inv[:3, 3]
            fu = (local[:, a] - o[a]) / max(float(s[a]), 1e-6)
            fv = (local[:, b] - o[b]) / max(float(s[b]), 1e-6)
            # 只保留真正被面片穿过的方块（法向距离约半个方块），
            # 不能把整个 AABB 柱体都填满
            scale_thin = float(np.linalg.norm(m[:3, thin]))
            tol = units_per_block * 0.87 / max(scale_thin, 1e-6) + 1e-6
            dist = local[:, thin] - (o[thin] + s[thin] * 0.5)
            inside = (
                (np.abs(dist) <= tol)
                & (fu >= -1e-4)
                & (fu <= 1.0 + 1e-4)
                & (fv >= -1e-4)
                & (fv <= 1.0 + 1e-4)
            )

            # 只使用模型指定的主面：另一侧的 UV 常是另一套花纹甚至实心区域，
            # 取并集会把锯齿/翼膜补成矩形。
            if cube.face_uv is not None:
                fn, uv0, uv_size = cube.face_uv
                # 面 UV 的 u/v 轴必须按该面的实际朝向取，不能一律用两个长轴。
                # 尤其 thin==0 的竖直面（鬃毛、头冠、侧鳍）是 east/west 面：
                # u 沿 Z、v 沿 Y；旧代码把 u/v 轴写反，等于把纹理旋转 90°，
                # 鬃毛的锯齿被横向切断，投影里只剩零散方块。
                # (u_axis, u_sign, v_axis, v_sign)
                face_uv_axes = {
                    "east": (2, -1, 1, -1),
                    "west": (2, 1, 1, -1),
                    "north": (0, 1, 1, -1),
                    "south": (0, -1, 1, -1),
                    "up": (0, 1, 2, -1),
                    "down": (0, 1, 2, 1),
                }.get(fn)
                if face_uv_axes is None:
                    continue
                ua, su, va, sv = face_uv_axes
                uu = np.clip(
                    (local[:, ua] - o[ua]) / max(float(s[ua]), 1e-6), 0.0, 1.0
                )
                vv = np.clip(
                    (local[:, va] - o[va]) / max(float(s[va]), 1e-6), 0.0, 1.0
                )
                if su < 0:
                    uu = 1.0 - uu
                if sv < 0:
                    vv = 1.0 - vv
                sample = _uv_sample(tex, uv0, uv_size, uu, vv, alpha_scale)
                if sample is None:
                    continue
                keep = inside & (sample[..., 3] > alpha_threshold)
                rgb = sample[..., :3].astype(np.float32)
            else:
                keep = inside
                rgb = np.tile(default_rgb, (p.shape[0], 1))

            if keep.any():
                bx = b0[0] + ii.ravel()[keep]
                by = b0[1] + jj.ravel()[keep]
                bz = b0[2] + kk.ravel()[keep]
                plane_blocks[bx, by, bz] = True
                add_color(p[keep], rgb[keep])
            continue

        face_uvs = cube.face_uvs
        if not face_uvs:
            # 没有 UV 的实体块：保持原来的实心填充
            i0 = max(0, int(math.floor((lo[0] - origin[0]) / cell_units)) - 1)
            i1 = min(nx - 1, int(math.ceil((hi[0] - origin[0]) / cell_units)) + 1)
            j0 = max(0, int(math.floor((lo[1] - origin[1]) / cell_units)) - 1)
            j1 = min(ny - 1, int(math.ceil((hi[1] - origin[1]) / cell_units)) + 1)
            k0 = max(0, int(math.floor((lo[2] - origin[2]) / cell_units)) - 1)
            k1 = min(nz - 1, int(math.ceil((hi[2] - origin[2]) / cell_units)) + 1)
            if i1 >= i0 and j1 >= j0 and k1 >= k0:
                xs = origin[0] + (np.arange(i0, i1 + 1) + 0.5) * cell_units
                ys = origin[1] + (np.arange(j0, j1 + 1) + 0.5) * cell_units
                zs = origin[2] + (np.arange(k0, k1 + 1) + 0.5) * cell_units
                ii, jj, kk = np.meshgrid(
                    np.arange(len(xs)), np.arange(len(ys)), np.arange(len(zs)), indexing="ij"
                )
                p = np.stack([xs[ii], ys[jj], zs[kk]], axis=-1).reshape(-1, 3)
                local = p @ inv[:3, :3].T + inv[:3, 3]
                inside = np.all(
                    (local >= o - 1e-4) & (local <= o + s + 1e-4), axis=1
                ).reshape(ii.shape)
                solid[
                    i0 : i1 + 1, j0 : j1 + 1, k0 : k1 + 1
                ] |= inside
                block_any[
                    i0 // k : i1 // k + 1,
                    j0 // k : j1 // k + 1,
                    k0 // k : k1 // k + 1,
                ] = True
            continue

        # 有 UV 的实体块：六个面各自按纹理采样，只生成透明的表面壳
        for face, (uv0, uv_size) in face_uvs.items():
            if face not in _FACE_AXES:
                continue
            a, b, naxis = _FACE_AXES[face]
            if s[a] <= 1e-9 or s[b] <= 1e-9:
                continue
            sign = _FACE_SIGN[face]
            plane = o[naxis] + (s[naxis] if sign > 0 else 0.0)
            na = max(2, min(400, int(math.ceil(s[a] / cell_units)) + 1))
            nb = max(2, min(400, int(math.ceil(s[b] / cell_units)) + 1))
            uu = np.linspace(0.0, float(s[a]), na)
            vv = np.linspace(0.0, float(s[b]), nb)
            u, v = np.meshgrid(uu, vv, indexing="ij")
            local = np.tile(o, (u.size, 1)).astype(float)
            local[:, a] = o[a] + u.ravel()
            local[:, b] = o[b] + v.ravel()
            local[:, naxis] = plane

            su, sv = _FACE_UV_SIGN[face]
            fu = u.ravel() / float(s[a])
            fv = v.ravel() / float(s[b])
            if su < 0:
                fu = 1.0 - fu
            if sv < 0:
                fv = 1.0 - fv
            sample = _uv_sample(tex, uv0, uv_size, fu, fv, alpha_scale)
            if sample is None:
                continue
            opaque = sample[..., 3] > alpha_threshold
            if not opaque.any():
                continue
            rgb = sample[..., :3].astype(np.float32)

            normal = _FACE_NORMAL[face]
            local_in = local[:, None, :] - normal[None, None, :] * depths[None, :, None]
            world = local_in.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]
            cidx = np.floor((world - origin) / cell_units).astype(int)
            valid = np.all(
                (cidx >= 0) & (cidx < np.array([nx, ny, nz])), axis=1
            ) & np.repeat(opaque, shell_cells)
            if not valid.any():
                continue
            solid[cidx[valid, 0], cidx[valid, 1], cidx[valid, 2]] = True
            block_index = cidx[valid] // k
            block_any[
                block_index[:, 0], block_index[:, 1], block_index[:, 2]
            ] = True
            add_color(
                world[valid],
                np.repeat(rgb, shell_cells, axis=0)[valid],
            )

    # 只把有实体子体素的方块交给量化；plane_blocks 是零厚度面片，
    # 量化阶段不需要处理，稍后直接 OR 进结果。
    blocks = quantize_blocks(
        solid, solid, k, keep_any_solid=True, block_any=block_any
    )
    solid_blocks = blocks.copy()
    del solid  # 释放数亿格占用图，给上色和写文件留出内存
    blocks |= plane_blocks
    _paint_eye_decals(
        cubes,
        blocks,
        bc_sum,
        bc_cnt,
        tex,
        origin,
        units_per_block,
        alpha_threshold,
        alpha_scale,
    )
    colors = _colors_from_blocks(bc_sum, bc_cnt, blocks)
    del bc_sum, bc_cnt
    # 把薄面片（翼膜边缘、鳍齿等）与附近 1-3 格的实体连接，
    # 避免它们在投影里变成悬空的独立条
    _connect_loose_planes(blocks, plane_blocks, solid_blocks, colors, max_gap=3)

    idx = np.argwhere(blocks > 0)
    if len(idx) == 0:
        raise SystemExit("模型体素化为空，请提高分辨率或检查输入")
    lo_i = idx.min(0)
    hi_i = idx.max(0)
    sl = (
        slice(lo_i[0], hi_i[0] + 1),
        slice(lo_i[1], hi_i[1] + 1),
        slice(lo_i[2], hi_i[2] + 1),
    )
    blocks = blocks[sl]
    colors = colors[sl]
    _flip_exposed_top_stairs(blocks)
    _collapse_vertical_stairs(blocks)
    return blocks, colors, tuple(int(v) for v in blocks.shape)


# ---------------------------------------------------------------------------
# 上色调色板（参考 DragonBuildTools 的感知颜色距离与同色系回落）
# ---------------------------------------------------------------------------

_CONCRETE_COLORS = [
    ("white", 207, 213, 214),
    ("light_gray", 125, 125, 115),
    ("gray", 54, 57, 61),
    ("black", 8, 10, 15),
    ("brown", 96, 59, 31),
    ("red", 142, 32, 32),
    ("orange", 224, 97, 1),
    ("yellow", 241, 175, 21),
    ("lime", 94, 169, 24),
    ("green", 73, 91, 36),
    ("cyan", 21, 119, 136),
    ("light_blue", 35, 137, 198),
    ("blue", 44, 46, 143),
    ("purple", 100, 31, 156),
    ("magenta", 169, 48, 159),
    ("pink", 213, 101, 142),
]

_WOOL_COLORS = [
    ("white", 233, 236, 236),
    ("light_gray", 142, 142, 134),
    ("gray", 62, 68, 71),
    ("black", 20, 21, 25),
    ("brown", 114, 71, 40),
    ("red", 160, 39, 34),
    ("orange", 240, 118, 19),
    ("yellow", 248, 197, 39),
    ("lime", 112, 185, 25),
    ("green", 84, 109, 27),
    ("cyan", 21, 137, 145),
    ("light_blue", 58, 175, 217),
    ("blue", 53, 57, 157),
    ("purple", 121, 42, 172),
    ("magenta", 189, 68, 179),
    ("pink", 237, 141, 172),
]

_TERRACOTTA_COLORS = [
    ("minecraft:terracotta", 152, 94, 67),
    ("minecraft:white_terracotta", 209, 178, 161),
    ("minecraft:light_gray_terracotta", 135, 107, 98),
    ("minecraft:gray_terracotta", 57, 42, 35),
    ("minecraft:black_terracotta", 37, 22, 16),
    ("minecraft:brown_terracotta", 77, 51, 35),
    ("minecraft:red_terracotta", 143, 61, 46),
    ("minecraft:orange_terracotta", 161, 83, 37),
    ("minecraft:yellow_terracotta", 186, 133, 35),
    ("minecraft:lime_terracotta", 103, 117, 52),
    ("minecraft:green_terracotta", 76, 83, 42),
    ("minecraft:cyan_terracotta", 86, 91, 91),
    ("minecraft:light_blue_terracotta", 113, 108, 137),
    ("minecraft:blue_terracotta", 74, 59, 91),
    ("minecraft:purple_terracotta", 118, 70, 86),
    ("minecraft:magenta_terracotta", 149, 88, 108),
    ("minecraft:pink_terracotta", 161, 78, 78),
]

_FULL_EXTRA = [
    ("minecraft:snow_block", 249, 254, 254),
    ("minecraft:quartz_block", 235, 229, 222),
    ("minecraft:smooth_quartz", 238, 233, 228),
    ("minecraft:calcite", 223, 224, 220),
    ("minecraft:diorite", 188, 188, 189),
    ("minecraft:polished_diorite", 192, 193, 195),
    ("minecraft:clay", 160, 166, 179),
    ("minecraft:stone", 125, 125, 125),
    ("minecraft:smooth_stone", 158, 158, 158),
    ("minecraft:andesite", 136, 136, 136),
    ("minecraft:cobblestone", 127, 127, 127),
    ("minecraft:stone_bricks", 122, 121, 122),
    ("minecraft:deepslate", 80, 80, 82),
    ("minecraft:polished_deepslate", 72, 72, 73),
    ("minecraft:deepslate_bricks", 70, 70, 71),
    ("minecraft:deepslate_tiles", 54, 54, 55),
    ("minecraft:blackstone", 42, 35, 40),
    ("minecraft:polished_blackstone", 53, 48, 56),
    ("minecraft:polished_blackstone_bricks", 48, 42, 49),
    ("minecraft:obsidian", 15, 10, 24),
    ("minecraft:coal_block", 16, 15, 15),
    ("minecraft:mud", 60, 57, 60),
    ("minecraft:packed_mud", 142, 106, 79),
    ("minecraft:mud_bricks", 137, 103, 79),
    ("minecraft:dripstone_block", 134, 107, 92),
    ("minecraft:granite", 149, 103, 85),
    ("minecraft:polished_granite", 154, 106, 89),
    ("minecraft:bricks", 150, 97, 83),
    ("minecraft:dirt", 134, 96, 67),
    ("minecraft:coarse_dirt", 119, 85, 59),
    ("minecraft:sand", 219, 207, 163),
    ("minecraft:red_sand", 190, 102, 33),
    ("minecraft:end_stone", 219, 222, 158),
    ("minecraft:end_stone_bricks", 218, 224, 162),
    ("minecraft:moss_block", 89, 109, 45),
    ("minecraft:prismarine", 99, 156, 151),
    ("minecraft:prismarine_bricks", 99, 171, 158),
    ("minecraft:dark_prismarine", 51, 91, 75),
    ("minecraft:purpur_block", 169, 125, 169),
    ("minecraft:amethyst_block", 133, 97, 191),
    ("minecraft:nether_bricks", 44, 21, 26),
    ("minecraft:red_nether_bricks", 69, 7, 9),
    ("minecraft:netherrack", 97, 38, 38),
    ("minecraft:iron_block", 220, 220, 220),
    ("minecraft:gold_block", 246, 208, 61),
    ("minecraft:diamond_block", 98, 237, 228),
    ("minecraft:emerald_block", 42, 203, 87),
    ("minecraft:lapis_block", 30, 67, 140),
    ("minecraft:redstone_block", 175, 24, 5),
    ("minecraft:raw_iron_block", 166, 135, 107),
    ("minecraft:raw_gold_block", 221, 169, 46),
    ("minecraft:raw_copper_block", 154, 105, 79),
    ("minecraft:copper_block", 192, 107, 79),
    ("minecraft:exposed_copper", 161, 125, 103),
    ("minecraft:weathered_copper", 108, 153, 110),
    ("minecraft:oxidized_copper", 82, 162, 132),
    ("minecraft:honeycomb_block", 229, 148, 29),
    ("minecraft:shroomlight", 240, 146, 70),
    ("minecraft:ochre_froglight", 250, 245, 206),
    ("minecraft:verdant_froglight", 229, 244, 228),
    ("minecraft:pearlescent_froglight", 245, 228, 241),
    ("minecraft:oak_planks", 162, 130, 78),
    ("minecraft:spruce_planks", 114, 84, 48),
    ("minecraft:birch_planks", 192, 175, 121),
    ("minecraft:jungle_planks", 160, 115, 80),
    ("minecraft:acacia_planks", 168, 90, 50),
    ("minecraft:dark_oak_planks", 66, 43, 20),
    ("minecraft:mangrove_planks", 117, 54, 48),
    ("minecraft:cherry_planks", 226, 178, 172),
    ("minecraft:bamboo_planks", 193, 173, 80),
    ("minecraft:crimson_planks", 101, 48, 70),
    ("minecraft:warped_planks", 43, 104, 99),
]

FULL_BLOCK_PALETTE: list[tuple[str, int, int, int]] = (
    [(f"minecraft:{n}_concrete", r, g, b) for n, r, g, b in _CONCRETE_COLORS]
    + [(f"minecraft:{n}_wool", r, g, b) for n, r, g, b in _WOOL_COLORS]
    + _TERRACOTTA_COLORS
    + _FULL_EXTRA
)

# (名称, r, g, b, 整块, 楼梯, 半砖)
SUB_FAMILIES: list[tuple[str, int, int, int, str, str, str]] = [
    ("oak", 162, 130, 78, "minecraft:oak_planks", "minecraft:oak_stairs", "minecraft:oak_slab"),
    ("spruce", 114, 84, 48, "minecraft:spruce_planks", "minecraft:spruce_stairs", "minecraft:spruce_slab"),
    ("birch", 192, 175, 121, "minecraft:birch_planks", "minecraft:birch_stairs", "minecraft:birch_slab"),
    ("jungle", 160, 115, 80, "minecraft:jungle_planks", "minecraft:jungle_stairs", "minecraft:jungle_slab"),
    ("acacia", 168, 90, 50, "minecraft:acacia_planks", "minecraft:acacia_stairs", "minecraft:acacia_slab"),
    ("dark_oak", 66, 43, 20, "minecraft:dark_oak_planks", "minecraft:dark_oak_stairs", "minecraft:dark_oak_slab"),
    ("mangrove", 117, 54, 48, "minecraft:mangrove_planks", "minecraft:mangrove_stairs", "minecraft:mangrove_slab"),
    ("cherry", 226, 178, 172, "minecraft:cherry_planks", "minecraft:cherry_stairs", "minecraft:cherry_slab"),
    ("bamboo", 193, 173, 80, "minecraft:bamboo_planks", "minecraft:bamboo_stairs", "minecraft:bamboo_slab"),
    ("crimson", 101, 48, 70, "minecraft:crimson_planks", "minecraft:crimson_stairs", "minecraft:crimson_slab"),
    ("warped", 43, 104, 99, "minecraft:warped_planks", "minecraft:warped_stairs", "minecraft:warped_slab"),
    ("stone", 125, 125, 125, "minecraft:stone", "minecraft:stone_stairs", "minecraft:stone_slab"),
    ("smooth_stone", 158, 158, 158, "minecraft:smooth_stone", "minecraft:stone_stairs", "minecraft:smooth_stone_slab"),
    ("cobblestone", 127, 127, 127, "minecraft:cobblestone", "minecraft:cobblestone_stairs", "minecraft:cobblestone_slab"),
    ("mossy_cobblestone", 110, 118, 94, "minecraft:mossy_cobblestone", "minecraft:mossy_cobblestone_stairs", "minecraft:mossy_cobblestone_slab"),
    ("stone_bricks", 122, 121, 122, "minecraft:stone_bricks", "minecraft:stone_brick_stairs", "minecraft:stone_brick_slab"),
    ("mossy_stone_bricks", 115, 121, 105, "minecraft:mossy_stone_bricks", "minecraft:mossy_stone_brick_stairs", "minecraft:mossy_stone_brick_slab"),
    ("granite", 149, 103, 85, "minecraft:granite", "minecraft:granite_stairs", "minecraft:granite_slab"),
    ("polished_granite", 154, 106, 89, "minecraft:polished_granite", "minecraft:polished_granite_stairs", "minecraft:polished_granite_slab"),
    ("diorite", 188, 188, 189, "minecraft:diorite", "minecraft:diorite_stairs", "minecraft:diorite_slab"),
    ("polished_diorite", 192, 193, 195, "minecraft:polished_diorite", "minecraft:polished_diorite_stairs", "minecraft:polished_diorite_slab"),
    ("andesite", 136, 136, 136, "minecraft:andesite", "minecraft:andesite_stairs", "minecraft:andesite_slab"),
    ("polished_andesite", 132, 134, 133, "minecraft:polished_andesite", "minecraft:polished_andesite_stairs", "minecraft:polished_andesite_slab"),
    ("cobbled_deepslate", 77, 77, 80, "minecraft:cobbled_deepslate", "minecraft:cobbled_deepslate_stairs", "minecraft:cobbled_deepslate_slab"),
    ("polished_deepslate", 72, 72, 73, "minecraft:polished_deepslate", "minecraft:polished_deepslate_stairs", "minecraft:polished_deepslate_slab"),
    ("deepslate_bricks", 70, 70, 71, "minecraft:deepslate_bricks", "minecraft:deepslate_brick_stairs", "minecraft:deepslate_brick_slab"),
    ("deepslate_tiles", 54, 54, 55, "minecraft:deepslate_tiles", "minecraft:deepslate_tile_stairs", "minecraft:deepslate_tile_slab"),
    ("bricks", 150, 97, 83, "minecraft:bricks", "minecraft:brick_stairs", "minecraft:brick_slab"),
    ("mud_bricks", 137, 103, 79, "minecraft:mud_bricks", "minecraft:mud_brick_stairs", "minecraft:mud_brick_slab"),
    ("sandstone", 216, 203, 155, "minecraft:sandstone", "minecraft:sandstone_stairs", "minecraft:sandstone_slab"),
    ("smooth_sandstone", 224, 214, 170, "minecraft:smooth_sandstone", "minecraft:smooth_sandstone_stairs", "minecraft:smooth_sandstone_slab"),
    ("red_sandstone", 186, 99, 29, "minecraft:red_sandstone", "minecraft:red_sandstone_stairs", "minecraft:red_sandstone_slab"),
    ("smooth_red_sandstone", 189, 101, 31, "minecraft:smooth_red_sandstone", "minecraft:smooth_red_sandstone_stairs", "minecraft:smooth_red_sandstone_slab"),
    ("prismarine", 99, 156, 151, "minecraft:prismarine", "minecraft:prismarine_stairs", "minecraft:prismarine_slab"),
    ("prismarine_bricks", 99, 171, 158, "minecraft:prismarine_bricks", "minecraft:prismarine_brick_stairs", "minecraft:prismarine_brick_slab"),
    ("dark_prismarine", 51, 91, 75, "minecraft:dark_prismarine", "minecraft:dark_prismarine_stairs", "minecraft:dark_prismarine_slab"),
    ("nether_bricks", 44, 21, 26, "minecraft:nether_bricks", "minecraft:nether_brick_stairs", "minecraft:nether_brick_slab"),
    ("red_nether_bricks", 69, 7, 9, "minecraft:red_nether_bricks", "minecraft:red_nether_brick_stairs", "minecraft:red_nether_brick_slab"),
    ("blackstone", 42, 35, 40, "minecraft:blackstone", "minecraft:blackstone_stairs", "minecraft:blackstone_slab"),
    ("polished_blackstone", 53, 48, 56, "minecraft:polished_blackstone", "minecraft:polished_blackstone_stairs", "minecraft:polished_blackstone_slab"),
    ("polished_blackstone_bricks", 48, 42, 49, "minecraft:polished_blackstone_bricks", "minecraft:polished_blackstone_brick_stairs", "minecraft:polished_blackstone_brick_slab"),
    ("end_stone_bricks", 218, 224, 162, "minecraft:end_stone_bricks", "minecraft:end_stone_brick_stairs", "minecraft:end_stone_brick_slab"),
    ("purpur_block", 169, 125, 169, "minecraft:purpur_block", "minecraft:purpur_stairs", "minecraft:purpur_slab"),
    ("quartz", 235, 229, 222, "minecraft:quartz_block", "minecraft:quartz_stairs", "minecraft:quartz_slab"),
    ("smooth_quartz", 238, 233, 228, "minecraft:smooth_quartz", "minecraft:smooth_quartz_stairs", "minecraft:smooth_quartz_slab"),
    ("cut_copper", 192, 107, 79, "minecraft:cut_copper", "minecraft:cut_copper_stairs", "minecraft:cut_copper_slab"),
    ("exposed_cut_copper", 161, 125, 103, "minecraft:exposed_cut_copper", "minecraft:exposed_cut_copper_stairs", "minecraft:exposed_cut_copper_slab"),
    ("weathered_cut_copper", 108, 153, 110, "minecraft:weathered_cut_copper", "minecraft:weathered_cut_copper_stairs", "minecraft:weathered_cut_copper_slab"),
    ("oxidized_cut_copper", 82, 162, 132, "minecraft:oxidized_cut_copper", "minecraft:oxidized_cut_copper_stairs", "minecraft:oxidized_cut_copper_slab"),
    # 染料/羊毛/混凝土颜色没有对应的楼梯半砖，退回到最接近的石材/木材系
    ("white", 233, 236, 236, "minecraft:white_concrete", "minecraft:smooth_quartz_stairs", "minecraft:smooth_quartz_slab"),
    ("light_gray", 142, 142, 134, "minecraft:light_gray_concrete", "minecraft:andesite_stairs", "minecraft:andesite_slab"),
    ("gray", 62, 68, 71, "minecraft:gray_concrete", "minecraft:deepslate_tile_stairs", "minecraft:deepslate_tile_slab"),
    ("black", 20, 21, 25, "minecraft:black_concrete", "minecraft:blackstone_stairs", "minecraft:blackstone_slab"),
    ("brown", 114, 71, 40, "minecraft:brown_concrete", "minecraft:spruce_stairs", "minecraft:spruce_slab"),
    ("red", 160, 39, 34, "minecraft:red_concrete", "minecraft:mangrove_stairs", "minecraft:mangrove_slab"),
    ("orange", 240, 118, 19, "minecraft:orange_concrete", "minecraft:red_sandstone_stairs", "minecraft:red_sandstone_slab"),
    ("yellow", 248, 197, 39, "minecraft:yellow_concrete", "minecraft:sandstone_stairs", "minecraft:sandstone_slab"),
    ("lime", 112, 185, 25, "minecraft:lime_concrete", "minecraft:mossy_cobblestone_stairs", "minecraft:mossy_cobblestone_slab"),
    ("green", 84, 109, 27, "minecraft:green_concrete", "minecraft:dark_prismarine_stairs", "minecraft:dark_prismarine_slab"),
    ("cyan", 21, 137, 145, "minecraft:cyan_concrete", "minecraft:warped_stairs", "minecraft:warped_slab"),
    ("light_blue", 58, 175, 217, "minecraft:light_blue_concrete", "minecraft:prismarine_brick_stairs", "minecraft:prismarine_brick_slab"),
    ("blue", 53, 57, 157, "minecraft:blue_concrete", "minecraft:dark_prismarine_stairs", "minecraft:dark_prismarine_slab"),
    ("purple", 121, 42, 172, "minecraft:purple_concrete", "minecraft:crimson_stairs", "minecraft:crimson_slab"),
    ("magenta", 189, 68, 179, "minecraft:magenta_concrete", "minecraft:purpur_stairs", "minecraft:purpur_slab"),
    ("pink", 237, 141, 172, "minecraft:pink_concrete", "minecraft:cherry_stairs", "minecraft:cherry_slab"),
]


def _rgb_distance(r1, g1, b1, r2, g2, b2):
    """DragonBuildTools 使用的 redmean 感知距离 + 高饱和惩罚。"""
    rmean = (r1 + r2) * 0.5
    dr, dg, db = r1 - r2, g1 - g2, b1 - b2
    dist = (2.0 + rmean / 256.0) * dr * dr + 4.0 * dg * dg
    dist += (2.0 + (255.0 - rmean) / 256.0) * db * db
    c1 = max(r1, g1, b1) - min(r1, g1, b1)
    c2 = max(r2, g2, b2) - min(r2, g2, b2)
    if c1 <= 14 and c2 > 16:
        dist += 5.0 * (c2 - c1) ** 2
    return float(dist)


def _nearest_rgb(rgb, palette) -> int:
    r, g, b = float(rgb[0]), float(rgb[1]), float(rgb[2])
    best = 0
    best_d = float("inf")
    for i, entry in enumerate(palette):
        pr, pg, pb = entry[1], entry[2], entry[3]
        d = _rgb_distance(r, g, b, pr, pg, pb)
        if d < best_d:
            best_d = d
            best = i
    return best


def _nearest_rgb_batch(queries: np.ndarray, palette) -> np.ndarray:
    """批量版的 _nearest_rgb，按 2048 个查询分块向量化。"""
    q = np.asarray(queries, dtype=np.float64).reshape(-1, 3)
    result = np.empty(q.shape[0], dtype=np.int32)
    if not palette or q.size == 0:
        result.fill(0)
        return result
    pal = np.array([[p[1], p[2], p[3]] for p in palette], dtype=np.float64)
    pr, pg, pb = pal[:, 0], pal[:, 1], pal[:, 2]
    c2 = pal.max(axis=1) - pal.min(axis=1)
    palette_gap = c2 > 16
    chunk = 2048
    for start in range(0, q.shape[0], chunk):
        part = q[start : start + chunk]
        r = part[:, 0:1]
        g = part[:, 1:2]
        b = part[:, 2:3]
        rmean = (r + pr[None, :]) * 0.5
        dr = r - pr[None, :]
        dg = g - pg[None, :]
        db = b - pb[None, :]
        dist = (2.0 + rmean / 256.0) * dr * dr + 4.0 * dg * dg
        dist += (2.0 + (255.0 - rmean) / 256.0) * db * db
        c1 = part.max(axis=1) - part.min(axis=1)
        penalty = (c1[:, None] <= 14) & palette_gap[None, :]
        dist += np.where(penalty, 5.0 * (c2[None, :] - c1[:, None]) ** 2, 0.0)
        result[start : start + part.shape[0]] = np.argmin(dist, axis=1)
    return result


_STAIR_META = {
    4: ("west", "bottom"),
    5: ("east", "bottom"),
    6: ("north", "bottom"),
    7: ("south", "bottom"),
    8: ("west", "top"),
    9: ("east", "top"),
    10: ("north", "top"),
    11: ("south", "top"),
}


def _palette_candidates(
    allowed_blocks: list[str] | None,
    extra_blocks: list[dict[str, Any]] | None,
):
    """构建可按形状匹配的候选方块：完整方块 / 半砖 / 台阶。

    allowed_blocks 为 None 表示全部允许；否则只保留白名单中的方块 ID。
    extra_blocks 用于第三方 mod：每项 {id, kind, rgb}。
    """
    allowed = set(allowed_blocks) if allowed_blocks is not None else None

    full: list[tuple[str, int, int, int]] = []
    seen: set[str] = set()
    for name, r, g, b in FULL_BLOCK_PALETTE:
        if allowed is not None and name not in allowed:
            continue
        if name in seen:
            continue
        seen.add(name)
        full.append((name, int(r), int(g), int(b)))

    def add_extra(entry: dict[str, Any], kind: str, target: list, seen_ids: set) -> None:
        block_id = str(entry.get("id") or "").strip()
        if not block_id:
            return
        if allowed is not None and block_id not in allowed:
            return
        if block_id in seen_ids:
            return
        rgb = entry.get("rgb") or [180, 180, 180]
        try:
            r, g, b = (int(max(0, min(255, round(float(v))))) for v in rgb[:3])
        except Exception:
            r, g, b = 180, 180, 180
        seen_ids.add(block_id)
        target.append((block_id, r, g, b))

    slabs: list[tuple[str, int, int, int]] = []
    stairs: list[tuple[str, int, int, int]] = []
    seen_slab: set[str] = set()
    seen_stair: set[str] = set()
    for _key, r, g, b, _full, stair_id, slab_id in SUB_FAMILIES:
        if (allowed is None or slab_id in allowed) and slab_id not in seen_slab:
            seen_slab.add(slab_id)
            slabs.append((slab_id, int(r), int(g), int(b)))
        if (allowed is None or stair_id in allowed) and stair_id not in seen_stair:
            seen_stair.add(stair_id)
            stairs.append((stair_id, int(r), int(g), int(b)))

    for entry in extra_blocks or []:
        kind = str(entry.get("kind") or "full")
        if kind == "slab":
            add_extra(entry, kind, slabs, seen_slab)
        elif kind == "stairs":
            add_extra(entry, kind, stairs, seen_stair)
        else:
            add_extra(entry, kind, full, seen)

    return full, slabs, stairs


def make_state_palette(
    shape_blocks: np.ndarray,
    colors: np.ndarray | None,
    color_mode: bool,
    allowed_blocks: list[str] | None = None,
    extra_blocks: list[dict[str, Any]] | None = None,
    need_rgb: bool = False,
    allow_stairs: bool = True,
    allow_slabs: bool = True,
) -> tuple[list[Any], np.ndarray, np.ndarray | None]:
    """把“形状编号 + 每方块颜色”转换成动态方块调色板。

    返回 (palette, indices, preview_rgb)：
      palette[0] = 空气；indices 是调色板下标。
    allowed_blocks / extra_blocks 用于限制方块和追加 mod 方块。
    allow_stairs / allow_slabs 为 False 时，对应形状退回完整方块。
    need_rgb=False 时不复制整张 RGB 体积（浏览器预览不需要），
    可省掉一个 8M×3 float32 数组。
    """
    if not color_mode:
        palette: list[Any] = [None] + [s for s in BLOCK_STATES[1:]]
        indices = shape_blocks.astype(np.int16)
        if not allow_stairs:
            indices[(indices >= 4) & (indices <= 11)] = 1
        if not allow_slabs:
            indices[(indices == 2) | (indices == 3)] = 1
        rgb = None
        if need_rgb:
            rgb = np.full((*shape_blocks.shape, 3), (235, 229, 222), dtype=np.float32)
        return palette, indices, rgb

    if colors is None:
        raise SystemExit("彩色模式需要皮肤纹理")

    full_candidates, slab_candidates, stair_candidates = _palette_candidates(
        allowed_blocks, extra_blocks
    )
    if not full_candidates:
        raise SystemExit("当前允许使用的方块中没有完整方块，请至少勾选一种完整方块")

    indices = np.zeros(shape_blocks.shape, dtype=np.int16)
    mask = shape_blocks > 0
    if not mask.any():
        return [None], indices, None

    codes = shape_blocks[mask].astype(np.int64)
    if not allow_stairs:
        codes = np.where((codes >= 4) & (codes <= 11), 1, codes)
    if not allow_slabs:
        codes = np.where((codes == 2) | (codes == 3), 1, codes)
    rgb_values = np.asarray(colors[mask], dtype=np.float32)
    r = np.clip(rgb_values[:, 0], 0, 255).astype(np.int64)
    g = np.clip(rgb_values[:, 1], 0, 255).astype(np.int64)
    b = np.clip(rgb_values[:, 2], 0, 255).astype(np.int64)
    packed = (r << 16) | (g << 8) | b
    unique_packed, key_inverse = np.unique(packed, return_inverse=True)
    unique_rgb = np.stack(
        [
            (unique_packed >> 16) & 255,
            (unique_packed >> 8) & 255,
            unique_packed & 255,
        ],
        axis=1,
    ).astype(np.float32)

    full_nearest = _nearest_rgb_batch(unique_rgb, full_candidates)
    slab_nearest = _nearest_rgb_batch(unique_rgb, slab_candidates)
    stair_nearest = _nearest_rgb_batch(unique_rgb, stair_candidates)
    full_lookup = [full_candidates[int(i)] for i in full_nearest]
    slab_lookup = (
        [slab_candidates[int(i)] for i in slab_nearest] if slab_candidates else []
    )
    stair_lookup = (
        [stair_candidates[int(i)] for i in stair_nearest] if stair_candidates else []
    )

    num_keys = int(unique_packed.size)
    combo = codes * num_keys + key_inverse
    unique_combo, combo_inverse = np.unique(combo, return_inverse=True)

    palette: list[Any] = [None]
    state_to_index: dict[Any, int] = {}
    combo_lut = np.zeros(unique_combo.size, dtype=np.int16)
    for position, value in enumerate(unique_combo):
        code = int(value // num_keys)
        key_index = int(value % num_keys)
        if code == 1:
            entry = full_lookup[key_index]
            state = (entry[0], ())
        elif code in (2, 3):
            if slab_candidates:
                entry = slab_lookup[key_index]
                state = (
                    entry[0],
                    (("type", "bottom" if code == 2 else "top"),),
                )
            else:
                state = (full_lookup[key_index][0], ())
        else:
            if stair_candidates:
                entry = stair_lookup[key_index]
                facing, half = _STAIR_META[code]
                state = (
                    entry[0],
                    (("facing", facing), ("half", half), ("shape", "straight")),
                )
            else:
                state = (full_lookup[key_index][0], ())
        palette_index = state_to_index.get(state)
        if palette_index is None:
            palette_index = len(palette)
            palette.append(state)
            state_to_index[state] = palette_index
        combo_lut[position] = palette_index

    indices[mask] = combo_lut[combo_inverse]
    out_rgb = None
    if need_rgb:
        out_rgb = np.zeros((*shape_blocks.shape, 3), dtype=np.float32)
        out_rgb[mask] = rgb_values
    return palette, indices, out_rgb


def _state_root(state) -> dict[str, Any]:
    if state is None:
        return {"Name": "minecraft:air"}
    name, props = state
    item: dict[str, Any] = {"Name": name}
    if props:
        item["Properties"] = dict(props)
    return item


def _pack_longs(values, bits: int) -> np.ndarray:
    """Litematica 的位流打包：每个值低位在先，跨 64 位字连续排列。

    使用 numpy 位矩阵 + packbits，替代逐值 Python 循环；
    Pyodide 中 170 万个方块索引的打包从数秒降到一次向量化操作。
    """
    arr = np.asarray(values, dtype=np.uint64).ravel()
    if arr.size == 0:
        return np.zeros(0, dtype=np.int64)
    bit_rows = np.empty((arr.size, bits), dtype=np.uint8)
    for bit in range(bits):
        bit_rows[:, bit] = (arr >> np.uint64(bit)) & np.uint8(1)
    stream = bit_rows.reshape(-1)
    pad = (-stream.size) % 64
    if pad:
        stream = np.pad(stream, (0, pad))
    packed = np.packbits(stream, bitorder="little")
    # 输出长度此时一定是 8 的倍数。
    return packed.view("<u8").astype(np.int64)


def write_litematic(
    path: str,
    palette: list[Any],
    indices: np.ndarray,
    name: str,
    data_version: int = 3465,
) -> None:
    sx, sy, sz = indices.shape
    palette_root = [_state_root(s) for s in palette]
    bits = max(2, (len(palette_root) - 1).bit_length())
    # Litematica 索引顺序: x + z*sx + y*sx*sz
    flat = np.ascontiguousarray(indices.transpose(1, 2, 0).ravel(), dtype=np.uint64)
    packed = _pack_longs(flat, bits)
    total_blocks = int(np.count_nonzero(indices))
    now = int(time.time() * 1000)

    root = {
        "MinecraftDataVersion": int(data_version),
        "Version": 6,
        "SubVersion": 1,
        "Metadata": {
            "Name": name,
            "Author": "dragon_statue_generator",
            "Description": "Dragon Survival dragon model -> quartz statue",
            "RegionCount": 1,
            "TotalVolume": int(sx * sy * sz),
            "TotalBlocks": total_blocks,
            "EnclosingSize": {"x": int(sx), "y": int(sy), "z": int(sz)},
            "TimeCreated": Long(now),
            "TimeModified": Long(now),
        },
        "Regions": {
            "DragonStatue": {
                "Position": {"x": 0, "y": 0, "z": 0},
                "Size": {"x": int(sx), "y": int(sy), "z": int(sz)},
                "BlockStatePalette": palette_root,
                "BlockStates": LongArray(packed),
                "TileEntities": NBTList(TAG_COMPOUND, []),
                "Entities": NBTList(TAG_COMPOUND, []),
                "PendingBlockTicks": NBTList(TAG_COMPOUND, []),
                "PendingFluidTicks": NBTList(TAG_COMPOUND, []),
            }
        },
    }
    write_nbt_file(root, path)


def write_structure(
    path: str,
    palette: list[Any],
    indices: np.ndarray,
    data_version: int = 3465,
) -> None:
    sx, sy, sz = indices.shape
    used = sorted(int(c) for c in np.unique(indices) if c > 0)
    remap = {code: i for i, code in enumerate(used)}
    palette_out = [_state_root(palette[code]) for code in used]

    coords = np.argwhere(indices > 0)
    count = int(coords.shape[0])
    if count:
        lookup = np.zeros(max(used) + 1, dtype=np.int32)
        for code, mapped in remap.items():
            lookup[code] = mapped
        states = lookup[indices[coords[:, 0], coords[:, 1], coords[:, 2]]]
    else:
        states = np.zeros(0, dtype=np.int32)

    # blocks 列表里每个 compound 都是固定 35 字节：
    #   pos: TAG_Int_Array(1)+name(2+3)+len(4)+3*int(12) = 22
    #   state: TAG_Int(1)+name(2+5)+int(4) = 12
    #   TAG_End = 1
    # 直接一次性构造整块字节，避免 6 万个 dict + 逐 tag 写入。
    records = np.zeros((count, 35), dtype=np.uint8)
    records[:, :10] = np.frombuffer(
        struct.pack(">bH3s", TAG_INT_ARRAY, 3, b"pos") + struct.pack(">i", 3),
        dtype=np.uint8,
    )
    records[:, 22] = TAG_INT
    records[:, 23:25] = np.frombuffer(struct.pack(">H", 5), dtype=np.uint8)
    records[:, 25:30] = np.frombuffer(b"state", dtype=np.uint8)
    records[:, 34] = TAG_END
    if count:
        for offset, axis in ((10, 0), (14, 1), (18, 2)):
            column = np.ascontiguousarray(coords[:, axis], dtype=">i4").tobytes()
            records[:, offset : offset + 4] = np.frombuffer(
                column, dtype=np.uint8
            ).reshape(count, 4)
        records[:, 30:34] = np.frombuffer(
            np.ascontiguousarray(states, dtype=">i4").tobytes(), dtype=np.uint8
        ).reshape(count, 4)

    root = {
        "size": IntArray([int(sx), int(sy), int(sz)]),
        "palette": palette_out,
        "blocks": RawNBTList(TAG_COMPOUND, count, records.tobytes()),
        "entities": NBTList(TAG_COMPOUND, []),
        "DataVersion": int(data_version),
    }
    write_nbt_file(root, path)


# ---------------------------------------------------------------------------
# 预览
# ---------------------------------------------------------------------------

def write_preview(
    path: str,
    blocks: np.ndarray,
    colors: np.ndarray | None,
    title: str,
) -> None:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    except ImportError:
        print("未安装 matplotlib，跳过预览")
        return

    sx, sy, sz = blocks.shape
    info = {
        1: ("full", {}),
        2: ("bottom_slab", {}),
        3: ("top_slab", {}),
        4: ("bottom_stairs", {"facing": "west"}),
        5: ("bottom_stairs", {"facing": "east"}),
        6: ("bottom_stairs", {"facing": "north"}),
        7: ("bottom_stairs", {"facing": "south"}),
        8: ("top_stairs", {"facing": "west"}),
        9: ("top_stairs", {"facing": "east"}),
        10: ("top_stairs", {"facing": "north"}),
        11: ("top_stairs", {"facing": "south"}),
    }

    def shape_boxes(kind: str, props: dict):
        if kind == "full":
            return [(0, 0, 0, 1, 1, 1)]
        if kind == "bottom_slab":
            return [(0, 0, 0, 1, 0.5, 1)]
        if kind == "top_slab":
            return [(0, 0, 0.5, 1, 1, 1)]
        if kind == "bottom_stairs":
            f = props["facing"]
            out = [(0, 0, 0, 1, 0.5, 1)]
            if f == "east":
                out.append((0.5, 0.5, 0, 1, 1, 1))
            elif f == "west":
                out.append((0, 0.5, 0, 0.5, 1, 1))
            elif f == "south":
                out.append((0, 0.5, 0.5, 1, 1, 1))
            else:
                out.append((0, 0.5, 0, 1, 1, 0.5))
            return out
        if kind == "top_stairs":
            f = props["facing"]
            out = [(0, 0.5, 0, 1, 1, 1)]
            if f == "east":
                out.append((0.5, 0, 0, 1, 0.5, 1))
            elif f == "west":
                out.append((0, 0, 0, 0.5, 0.5, 1))
            elif f == "south":
                out.append((0, 0, 0.5, 1, 0.5, 1))
            else:
                out.append((0, 0, 0, 1, 0.5, 0.5))
            return out
        return [(0, 0, 0, 1, 1, 1)]

    faces = [
        [0, 1, 2, 3],
        [4, 5, 6, 7],
        [0, 1, 5, 4],
        [1, 2, 6, 5],
        [2, 3, 7, 6],
        [3, 0, 4, 7],
    ]
    shade = [0.72, 0.72, 0.90, 0.68, 0.68, 0.95]
    base_color = np.array([0.93, 0.90, 0.84])

    def draw(ax, mode: str, crop=None):
        polys = []
        face_colors = []
        for x, y, z in np.argwhere(blocks > 0):
            code = int(blocks[x, y, z])
            kind, props = info.get(code, ("full", {}))
            if colors is None:
                c = base_color
            else:
                c = np.clip(np.array(colors[x, y, z], dtype=float) / 255.0, 0.0, 1.0)
            for bx in shape_boxes(kind, props):
                x0, y0, z0, x1, y1, z1 = bx
                X0, X1 = x + x0, x + x1
                Y0, Y1 = z + z0, z + z1
                Z0, Z1 = y + y0, y + y1
                v = np.array(
                    [
                        [X0, Y0, Z0],
                        [X1, Y0, Z0],
                        [X1, Y1, Z0],
                        [X0, Y1, Z0],
                        [X0, Y0, Z1],
                        [X1, Y0, Z1],
                        [X1, Y1, Z1],
                        [X0, Y1, Z1],
                    ]
                )
                for fi, f in enumerate(faces):
                    polys.append(v[f])
                    face_colors.append(tuple(np.clip(c * shade[fi], 0, 1)))
        ax.add_collection3d(
            Poly3DCollection(polys, facecolors=face_colors, edgecolors="none", alpha=1.0)
        )
        if crop is None:
            ax.set_xlim(-2, sx + 2)
            ax.set_ylim(-2, sz + 2)
            ax.set_zlim(-1, sy + 2)
        else:
            ax.set_xlim(crop[0], crop[1])
            ax.set_ylim(crop[2], crop[3])
            ax.set_zlim(crop[4], crop[5])
        if mode == "iso":
            ax.view_init(elev=20, azim=-55)
        elif mode == "front":
            ax.view_init(elev=4, azim=-90)
        elif mode == "side":
            ax.view_init(elev=4, azim=0)
        elif mode == "top":
            ax.view_init(elev=90, azim=-90)
        ax.set_proj_type("ortho")
        ax.set_box_aspect((max(1, sx), max(1, sz), max(1, sy)))
        ax.axis("off")

    fig = plt.figure(figsize=(14, 12), dpi=130)
    for i, mode in enumerate(["top", "iso", "front", "side"]):
        ax = fig.add_subplot(2, 2, i + 1, projection="3d")
        draw(ax, mode)
        ax.set_title(mode)
    fig.suptitle(title)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------

def _connect_loose_planes(
    blocks: np.ndarray,
    plane_blocks: np.ndarray,
    solid_blocks: np.ndarray,
    colors: np.ndarray,
    max_gap: int = 3,
) -> None:
    """把薄面片方块与 max_gap 格内的实体方块连通。

    翼膜边缘、背鳍齿等零厚度面片在方块化后可能与身体只差 1-3 格，
    看起来像悬空的独立条；这里补上短连接，让它们读作鳍/膜而不是噪点。
    """
    plane = plane_blocks & ~solid_blocks
    if not plane.any():
        return
    sx, sy, sz = blocks.shape
    dirs = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))
    for p in np.argwhere(plane):
        x0, y0, z0 = int(p[0]), int(p[1]), int(p[2])
        src_rgb = colors[x0, y0, z0].copy()
        for dx, dy, dz in dirs:
            hit = 0
            for step in range(1, max_gap + 1):
                x, y, z = x0 + dx * step, y0 + dy * step, z0 + dz * step
                if not (0 <= x < sx and 0 <= y < sy and 0 <= z < sz):
                    break
                if solid_blocks[x, y, z]:
                    hit = step
                    break
            if hit:
                for step in range(1, hit):
                    x, y, z = x0 + dx * step, y0 + dy * step, z0 + dz * step
                    if blocks[x, y, z] == 0:
                        blocks[x, y, z] = 1
                        colors[x, y, z] = src_rgb
                break


def pool_preview_blocks(
    blocks: np.ndarray,
    colors: np.ndarray,
    factor: int,
) -> tuple[np.ndarray, np.ndarray]:
    """把 factor^3 个方块合并成一个预览单元。

    占用取“任一非空”，颜色取这些非空方块的平均色；预览单元统一按整块绘制。
    这样 1 格厚的翼膜、锯齿鳍在低分辨率预览里仍会保留，不会被重新体素化抹掉。
    """
    if factor <= 1:
        return blocks, colors
    sx, sy, sz = blocks.shape
    px, py, pz = (-sx) % factor, (-sy) % factor, (-sz) % factor
    occ = blocks > 0
    if px or py or pz:
        occ = np.pad(occ, ((0, px), (0, py), (0, pz)))
        col = np.pad(colors, ((0, px), (0, py), (0, pz), (0, 0)))
    else:
        col = colors
    nx, ny, nz = occ.shape[0] // factor, occ.shape[1] // factor, occ.shape[2] // factor
    occ6 = occ.reshape(nx, factor, ny, factor, nz, factor)
    pooled_occ = occ6.any(axis=(1, 3, 5))
    cnt = occ6.sum(axis=(1, 3, 5)).astype(np.float32)
    csum = (col * occ[..., None]).reshape(
        nx, factor, ny, factor, nz, factor, 3
    ).sum(axis=(1, 3, 5))
    pooled_rgb = csum / np.maximum(cnt, 1.0)[..., None]
    return pooled_occ.astype(np.int16), pooled_rgb.astype(np.float32)


def generate(
    geo_path: str,
    out_base: str,
    body: str | None,
    pose: str | None,
    statue_pose: int,
    anim_pose: str | None,
    anim_time: float,
    animation_path: str | None,
    animation_dir: str | None,
    units_per_block: float,
    cell_units: float,
    alpha_texture: str | None,
    alpha_threshold: int,
    alpha_scale: float,
    dilate_solid: int,
    preview: bool,
    data_version: int,
    color: bool = False,
    shell_cells: int = 2,
    allowed_blocks: list[str] | None = None,
    extra_blocks: list[dict[str, Any]] | None = None,
    allow_stairs: bool = True,
    allow_slabs: bool = True,
) -> None:
    _, geo, bones = load_geometry(geo_path)

    # 默认使用绑定姿态：与 Blockbench/游戏内模型外观一致，翅膀自然展开。
    # 需要体型动画的折叠姿态时显式传 --pose statue。
    pose_mode = pose or "rest"
    pose_data: dict[str, BonePose] = {}
    pose_label = pose_mode
    extra_hidden = BODY_HIDDEN_BONES.get(body, ()) if body else ()

    if anim_pose:
        anim_path = animation_path
        if anim_path is None:
            if not body or not animation_dir:
                raise SystemExit("--anim-pose 需要 --animation 或 --body + --animation-dir")
            anim_path = os.path.join(animation_dir, f"dragon_{body}.json")
        if not os.path.isfile(anim_path):
            raise SystemExit(f"找不到体型动画: {anim_path}")
        pose_data, anim_name = load_animation_pose(anim_path, anim_pose, anim_time)
        pose_label = f"{body or 'dragon'}:{anim_name}@{anim_time:g}s"
        print(f"体型姿态: {pose_label}  ({anim_path})")
    elif pose_mode == "spread":
        pose_data = targets_to_delta(bones, SPREAD_WINGS)
    elif pose_mode == "statue":
        anim_path = animation_path
        if anim_path is None:
            if not body:
                raise SystemExit("statue 姿态需要 --body 或 --animation")
            if not animation_dir:
                raise SystemExit(
                    "使用 --body 时需要 --animation-dir（目录中包含 dragon_<body>.json）"
                )
            anim_path = os.path.join(animation_dir, f"dragon_{body}.json")
        if not os.path.isfile(anim_path):
            raise SystemExit(f"找不到体型动画: {anim_path}")
        pose_data, anim_name = load_statue_pose(anim_path, statue_pose)
        pose_label = f"{body or 'dragon'}:{anim_name}"
        print(f"体型姿态: {pose_label}  ({anim_path})")

    by_name, world, hidden = build_world_matrices(bones, pose_data, extra_hidden)
    if body:
        print(f"体型: {body}；隐藏骨骼（含子树）: {len(hidden)} 个")

    if alpha_texture and alpha_scale <= 0:
        try:
            from PIL import Image
        except ImportError as exc:
            raise SystemExit("使用 --alpha-texture 需要 Pillow: pip install pillow") from exc
        actual_w = Image.open(alpha_texture).size[0]
        base_w = float(geo["description"].get("texture_width", 256))
        alpha_scale = actual_w / base_w

    cubes = collect_cubes(
        bones,
        world,
        alpha_texture,
        alpha_threshold,
        alpha_scale,
    )
    print(
        f"收集 {len(cubes)} 个立方体"
        f"（可见 {sum(1 for c in cubes if c.visible)}，"
        f"零厚度面片 {sum(1 for c in cubes if c.size.min() < 0.01)} 个）"
    )

    if color and not alpha_texture:
        raise SystemExit("--color 需要同时提供 --alpha-texture 皮肤")

    def run_voxel(up: float, cu: float):
        if alpha_texture:
            return voxelize_textured(
                cubes,
                up,
                cu,
                alpha_texture,
                alpha_threshold,
                alpha_scale,
                shell_cells,
            )
        b, sz = voxelize(
            cubes,
            up,
            cu,
            None,
            alpha_threshold,
            alpha_scale,
            dilate_solid,
        )
        return b, None, sz

    blocks, vox_colors, size = run_voxel(units_per_block, cell_units)
    color_mode = bool(color and alpha_texture)
    palette, indices, preview_rgb = make_state_palette(
        blocks,
        vox_colors,
        color_mode,
        allowed_blocks=allowed_blocks,
        extra_blocks=extra_blocks,
        need_rgb=preview,
        allow_stairs=allow_stairs,
        allow_slabs=allow_slabs,
    )
    sx, sy, sz = size

    counts: dict[str, int] = {}
    for code in np.unique(indices):
        code = int(code)
        if code <= 0:
            continue
        state = palette[code]
        counts[state[0]] = counts.get(state[0], 0) + int((indices == code).sum())
    print(f"雕像尺寸: {sx} x {sy} x {sz} blocks, 非空气方块: {int(np.count_nonzero(indices))}")
    print("方块构成:", dict(sorted(counts.items())))

    os.makedirs(os.path.dirname(os.path.abspath(out_base)), exist_ok=True)
    litematic_path = out_base + ".litematic"
    nbt_path = out_base + ".nbt"
    write_litematic(litematic_path, palette, indices, os.path.basename(out_base), data_version)
    write_structure(nbt_path, palette, indices, data_version)
    print("写入:", litematic_path)
    print("写入:", nbt_path, "（原版结构格式，可直接作为 Create 蓝图放入 schematics/）")

    # 渲染器无法解析任意命名空间；为第三方 mod 方块另外写一份
    # “预览专用”投影，把方块 ID 换成 minecraft:dragonforge_*，
    # 真正的下载文件仍保留 modid:block 名称。
    preview_map: dict[str, str] = {}
    for entry in extra_blocks or []:
        preview_id = str(entry.get("preview_id") or "").strip()
        if preview_id:
            preview_map[str(entry.get("id"))] = preview_id

    preview_litematic_path = None
    if preview_map:
        preview_palette = []
        changed = False
        for state in palette:
            if state is None:
                preview_palette.append(None)
                continue
            block_id, props = state
            mapped = preview_map.get(block_id, block_id)
            if mapped != block_id:
                changed = True
            preview_palette.append((mapped, props))
        if changed:
            preview_litematic_path = out_base + "_preview.litematic"
            write_litematic(
                preview_litematic_path,
                preview_palette,
                indices,
                os.path.basename(out_base) + "_preview",
                data_version,
            )
            print("写入:", preview_litematic_path, "（渲染器预览用方块名映射）")

    if preview:
        # 预览直接对最终方块做最大值降采样，不再用低分辨率重新体素化：
        # 这样 1 格厚的翼膜/锯齿鳍不会在预览里被抹掉或变成孤立条。
        preview_blocks = blocks
        preview_colors = preview_rgb
        factor = 1
        while factor < 16 and np.count_nonzero(preview_blocks) > 3500:
            factor += 1
            preview_blocks, preview_colors = pool_preview_blocks(
                blocks, preview_rgb, factor
            )
        if factor > 1:
            print(f"预览降采样: 每 {factor}x{factor}x{factor} 方块合并为 1 个显示单元")
        png_path = out_base + "_preview.png"
        write_preview(
            png_path,
            preview_blocks,
            preview_colors,
            f"{os.path.basename(out_base)} [{pose_label}]",
        )
        print("写入:", png_path)

    return {
        "size": [int(sx), int(sy), int(sz)],
        "blocks": int(np.count_nonzero(indices)),
        "types": len(counts),
        "materials": counts,
        "pose": pose_label,
        "litematic": litematic_path,
        "nbt": nbt_path,
        "preview_litematic": preview_litematic_path,
    }


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Dragon Survival 龙模型 -> 石英雕像 (.litematic / Create 蓝图 .nbt)"
    )
    ap.add_argument("--geo", required=True, help="输入 .geo.json")
    ap.add_argument("--out", default=None, help="输出文件名前缀（不含扩展名）")
    ap.add_argument(
        "--body",
        choices=["center", "east", "west", "north", "south"],
        default=None,
        help="体型；读取对应动画的 statue_pose_N，并隐藏该体型多余部件",
    )
    ap.add_argument("--statue-pose", type=int, default=0, help="使用 statue_pose_N，默认 0")
    ap.add_argument(
        "--pose",
        choices=["rest", "spread", "statue"],
        default=None,
        help="rest=绑定姿态（默认，模型自然外观），spread=完全展开翅膀，statue=体型动画姿态（可能折叠翅膀）",
    )
    ap.add_argument(
        "--anim-pose",
        default=None,
        help="按动画名取静态姿态，例如 fly_idle / fly_soaring（配合 --anim-time）",
    )
    ap.add_argument(
        "--anim-time",
        type=float,
        default=0.0,
        help="--anim-pose 的采样时间（秒），默认 0",
    )
    ap.add_argument("--animation", default=None, help="体型动画 JSON 路径；优先于 --animation-dir")
    ap.add_argument(
        "--animation-dir",
        default=None,
        help="包含 dragon_center.json 等文件的目录，例如 assets/dragonsurvival/animations",
    )
    ap.add_argument(
        "--units-per-block",
        type=float,
        default=2.0,
        help="多少模型单位=1方块；2=8 倍原模型（默认），1=16 倍",
    )
    ap.add_argument(
        "--cell-units",
        type=float,
        default=0.5,
        help="体素单元大小（模型单位）；默认 0.5，配合 2 得到每方块 4^3 子体素",
    )
    ap.add_argument(
        "--alpha-texture",
        default=None,
        help="皮肤 PNG；alpha<阈值的纹素不生成方块，并用于零厚度面片裁剪",
    )
    ap.add_argument("--alpha-threshold", type=int, default=32, help="alpha 阈值 0-255，默认 32")
    ap.add_argument("--alpha-scale", type=float, default=0.0, help="UV->纹理像素缩放；0=自动按纹理宽度/geo.texture_width")
    ap.add_argument(
        "--color",
        action="store_true",
        help="用皮肤 RGB 给方块上色；需要 --alpha-texture。关闭时仍为石英",
    )
    ap.add_argument(
        "--shell-cells",
        type=int,
        default=2,
        help="有皮肤时实体方块生成的表面壳厚度（子体素格数），默认 2",
    )
    ap.add_argument("--dilate-solid", type=int, default=1, help="无皮肤时实体体素膨胀格数；有皮肤时不使用")
    ap.add_argument("--data-version", type=int, default=3465, help="目标数据版本：3465=1.20.1，3955=1.21.1")
    ap.add_argument(
        "--allowed-blocks",
        default=None,
        help="逗号分隔的方块 ID 白名单，例如 minecraft:quartz_block,minecraft:oak_slab",
    )
    ap.add_argument(
        "--extra-blocks",
        default=None,
        help="额外方块调色盘 JSON，每项 {id, kind, rgb}；用于第三方 mod 方块",
    )
    ap.add_argument(
        "--no-stairs",
        action="store_true",
        help="禁用楼梯，台阶形状回退为完整方块",
    )
    ap.add_argument(
        "--no-slabs",
        action="store_true",
        help="禁用半砖，半砖形状回退为完整方块",
    )
    ap.add_argument("--no-preview", action="store_true", help="不生成 PNG 预览")
    args = ap.parse_args()

    out_base = args.out
    if out_base is None:
        out_base = f"output/dragon_{args.body}_statue" if args.body else "output/dragon_statue"

    allowed_blocks = None
    if args.allowed_blocks:
        allowed_blocks = [
            item.strip() for item in args.allowed_blocks.split(",") if item.strip()
        ]
    extra_blocks = None
    if args.extra_blocks:
        with open(args.extra_blocks, "r", encoding="utf-8") as f:
            extra_blocks = json.load(f)

    generate(
        geo_path=args.geo,
        out_base=out_base,
        body=args.body,
        pose=args.pose,
        statue_pose=args.statue_pose,
        anim_pose=args.anim_pose,
        anim_time=args.anim_time,
        animation_path=args.animation,
        animation_dir=args.animation_dir,
        units_per_block=args.units_per_block,
        cell_units=args.cell_units,
        alpha_texture=args.alpha_texture,
        alpha_threshold=args.alpha_threshold,
        alpha_scale=args.alpha_scale,
        dilate_solid=args.dilate_solid,
        preview=not args.no_preview,
        data_version=args.data_version,
        color=args.color,
        shell_cells=args.shell_cells,
        allowed_blocks=allowed_blocks,
        extra_blocks=extra_blocks,
        allow_stairs=not args.no_stairs,
        allow_slabs=not args.no_slabs,
    )


if __name__ == "__main__":
    main()
