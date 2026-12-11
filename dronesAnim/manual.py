"""Open the bundled offline manual in the user's browser."""

from pathlib import Path
from urllib.parse import quote

import bpy
from bpy.props import EnumProperty
from bpy.types import Operator


HELP_TOPICS = {
    "QUICK_START": ("快速开始", "quick-start.html", ""),
    "LED": ("LED 基础颜色", "lighting/led.html", ""),
    "UV": ("UV 纹理采样", "lighting/uv-sampling.html", ""),
    "SAFETY": ("实时安全检查", "validation/safety.html", ""),
    "ANALYSIS": ("运动分析", "validation/motion-analysis.html", ""),
    "MAT": ("导出 MAT", "export/mat.html", ""),
    "VIDEO": ("视频灯效", "lighting/effects.html", "video-effects"),
}


def open_manual(operator, page, *, anchor=""):
    path = Path(__file__).resolve().parent / "help" / "site" / page
    if not path.is_file():
        operator.report({"ERROR"}, "帮助手册文件缺失，请重新安装完整插件包")
        return {"CANCELLED"}
    try:
        url = path.as_uri()
        if anchor:
            url += "#" + quote(anchor, safe="-_")
        result = bpy.ops.wm.url_open(url=url)
    except RuntimeError as exc:
        operator.report({"ERROR"}, f"无法打开帮助手册：{exc}")
        return {"CANCELLED"}
    return result


class DroneAnimOpenManualOperator(Operator):
    bl_idname = "drones_anim.open_manual"
    bl_label = "打开帮助手册"
    bl_description = "在浏览器中打开对应的离线帮助章节"

    topic: EnumProperty(
        name="帮助章节",
        items=tuple((key, value[0], f"打开{value[0]}手册") for key, value in HELP_TOPICS.items()),
        default="QUICK_START",
        options={"HIDDEN", "SKIP_SAVE"},
    )

    @classmethod
    def description(cls, context, properties):
        title = HELP_TOPICS[properties.topic][0]
        return f"在浏览器中打开{title}手册"

    def execute(self, context):
        title, page, anchor = HELP_TOPICS[self.topic]
        return open_manual(self, page, anchor=anchor)


def draw_help_button(layout, topic):
    """Draw a compact question mark linking to a bundled manual topic."""
    layout.operator(
        DroneAnimOpenManualOperator.bl_idname, text="", icon="QUESTION", emboss=False,
    ).topic = topic
