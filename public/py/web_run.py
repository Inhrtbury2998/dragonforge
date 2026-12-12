"""Browser bridge: run the dragon statue generator inside Pyodide.

All paths are files in the Pyodide MEMFS.  The function returns a JSON string
so the JavaScript side can post it back without any pickle / proxy helpers.
"""

import json
import os
import traceback

import generator as G


def run(config_json: str) -> str:
    try:
        cfg = json.loads(config_json)
        out_base = cfg["out_base"]
        os.makedirs(os.path.dirname(out_base), exist_ok=True)

        summary = G.generate(
            geo_path=cfg["geo_path"],
            out_base=out_base,
            body=cfg.get("body") or None,
            pose=cfg.get("pose") or "rest",
            statue_pose=int(cfg.get("statue_pose", 0)),
            anim_pose=cfg.get("anim_pose") or None,
            anim_time=float(cfg.get("anim_time", 0.0)),
            animation_path=cfg.get("animation_path") or None,
            animation_dir=cfg.get("animation_dir") or None,
            units_per_block=float(cfg.get("units_per_block", 0.5)),
            cell_units=float(cfg.get("cell_units", 0.125)),
            alpha_texture=cfg["skin_path"],
            alpha_threshold=int(cfg.get("alpha_threshold", 32)),
            alpha_scale=float(cfg.get("alpha_scale", 0.0)),
            dilate_solid=int(cfg.get("dilate_solid", 1)),
            preview=False,
            data_version=int(cfg.get("data_version", 3955)),
            color=True,
            shell_cells=int(cfg.get("shell_cells", 2)),
            allowed_blocks=cfg.get("allowed_blocks"),
            extra_blocks=cfg.get("extra_blocks"),
            allow_stairs=bool(cfg.get("allow_stairs", True)),
            allow_slabs=bool(cfg.get("allow_slabs", True)),
        )
        return json.dumps({"ok": True, "summary": summary})
    except BaseException as exc:  # SystemExit from the generator must not kill the worker
        traceback.print_exc()
        return json.dumps(
            {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        )
