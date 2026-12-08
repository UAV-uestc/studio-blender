"""Persistent, scene-local settings for the shared LED effect stack.

Adapted from Skybrush Studio for Blender (GPL-3.0-or-later).
"""

from uuid import uuid4

import bpy
from bpy.props import (
    BoolProperty,
    CollectionProperty,
    EnumProperty,
    FloatProperty,
    FloatVectorProperty,
    IntProperty,
    IntVectorProperty,
    PointerProperty,
    StringProperty,
)
from bpy.types import Collection, Object, PropertyGroup, Scene, Texture

from .math import time_fraction
from .presets import get_preset_enum_items

PROCEDURAL_TYPE_ITEMS = (
    ("COLOR_RAMP", "颜色渐变", "通过色带和输出位置计算颜色", 1),
    ("IMAGE", "图像", "通过图像和输出位置采样颜色", 2),
    ("FUNCTION", "Python 函数", "使用已批准的 Python 函数计算颜色", 3),
)
PROCEDURAL_TYPE_VALUES = {item[0]: item[3] for item in PROCEDURAL_TYPE_ITEMS}
PROCEDURAL_TYPE_IDENTIFIERS = {item[3]: item[0] for item in PROCEDURAL_TYPE_ITEMS}

OUTPUT_ITEMS = (
    ("FIRST_COLOR", "首端颜色", "使用采样位置 0", 1),
    ("LAST_COLOR", "末端颜色", "使用采样位置 1", 2),
    ("INDEXED_BY_DRONES", "无人机序号", "按无人机名称的自然顺序分配采样位置", 3),
    ("GRADIENT_XYZ", "空间渐变 XYZ", "按世界坐标 X、Y、Z 的顺序映射采样位置", 4),
    ("GRADIENT_XZY", "空间渐变 XZY", "按世界坐标 X、Z、Y 的顺序映射采样位置", 5),
    ("GRADIENT_YXZ", "空间渐变 YXZ", "按世界坐标 Y、X、Z 的顺序映射采样位置", 6),
    ("GRADIENT_YZX", "空间渐变 YZX", "按世界坐标 Y、Z、X 的顺序映射采样位置", 7),
    ("GRADIENT_ZXY", "空间渐变 ZXY", "按世界坐标 Z、X、Y 的顺序映射采样位置", 8),
    ("GRADIENT_ZYX", "空间渐变 ZYX", "按世界坐标 Z、Y、X 的顺序映射采样位置", 9),
    ("TEMPORAL", "时间进度", "根据灯效时间进度计算采样位置", 10),
    ("DISTANCE", "距网格原点", "根据无人机到目标网格原点的距离映射采样位置", 11),
    ("CUSTOM", "自定义函数 V1", "使用已批准的 Python 函数逐架计算采样位置", 12),
    ("INDEXED_BY_FORMATION", "队形顶点序号", "按关联的队形顶点序号分配采样位置", 13),
    ("LIGHT_PRESET", "内置效果", "使用内置灯效计算采样位置", 14),
    ("CUSTOM_V2", "向量化函数 V2", "使用已批准的 Python 函数批量计算采样位置", 15),
)

MAPPING_ITEMS = (
    ("ORDERED", "等序排列", "按排序后的无人机均匀分配采样位置"),
    ("PROPORTIONAL", "比例映射", "按坐标或距离平方的范围映射采样位置"),
)

BLEND_ITEMS = tuple(
    (identifier, label, description, index)
    for index, (identifier, label, description) in enumerate(
        (
            ("NORMAL", "正常", "按灯效颜色和透明度混合"),
            ("MULTIPLY", "正片叠底", "将灯效颜色与已有颜色相乘"),
            ("SCREEN", "滤色", "使用滤色模式混合颜色"),
            ("DARKEN", "变暗", "使用较暗的颜色分量"),
            ("LIGHTEN", "变亮", "使用较亮的颜色分量"),
            ("OVERLAY", "叠加", "使用叠加模式混合颜色"),
            ("SOFT_LIGHT", "柔光", "使用柔光模式混合颜色"),
            ("HARD_LIGHT", "强光", "使用强光模式混合颜色"),
        ),
        1,
    )
)


def _video_lock_changed(effect, context):
    if not effect.video_end_locked:
        from ..video_projection import video_natural_end

        effect.duration = max(1, video_natural_end(effect) - effect.frame_start + 1)
    _effect_changed(effect, context)


def _get_frame_end(effect):
    if effect.type == "VIDEO" and effect.video_end_locked:
        from ..video_projection import video_natural_end

        return video_natural_end(effect)
    return effect.frame_start + effect.duration - 1


def _get_list_tooltip(effect):
    return f"{effect.name}\n生效帧范围：[{effect.frame_start}-{effect.frame_end}]（含起止帧）"


def _set_frame_end(effect, value):
    if value <= effect.frame_start:
        effect.frame_start = value
        effect.duration = 1
    else:
        effect.duration = value - effect.frame_start + 1


def _mesh_only(_self, obj):
    return obj.type == "MESH"


def _unique_name(name, entries, *, exclude_pointer=None):
    name = name.strip() or "Untitled"
    used = {
        entry.name
        for entry in entries
        if entry.as_pointer() != exclude_pointer
    }
    if name not in used:
        return name
    number = 1
    while f"{name} ({number})" in used:
        number += 1
    return f"{name} ({number})"


def _effect_changed(value, _context):
    scene = value.id_data
    if isinstance(scene, Scene):
        from .runtime import invalidate

        invalidate(scene)
        scene.update_tag()


def _effect_type_changed(effect, context):
    if effect.type != "VIDEO" and effect.texture is None:
        texture = bpy.data.textures.new("DroneAnim Light Effect", type="IMAGE")
        texture["drones_anim_light_effect_owner"] = effect.effect_id
        texture.use_color_ramp = True
        for element in texture.color_ramp.elements:
            element.alpha = 1.0
        effect.texture = texture
    _effect_changed(effect, context)


def _get_procedural_type(effect):
    return PROCEDURAL_TYPE_VALUES.get(effect.type, 1)


def _set_procedural_type(effect, value):
    if effect.type != "VIDEO":
        effect.type = PROCEDURAL_TYPE_IDENTIFIERS[value]


def _drag_requested(effect, context):
    if not effect.drag_handle:
        return
    effect.drag_handle = False
    if context.window is not None and context.area is not None and context.region is not None:
        bpy.ops.drones_anim.drag_light_effect("INVOKE_DEFAULT", effect_id=effect.effect_id)


def _name_updated(effect, _context):
    scene = effect.id_data
    stack = getattr(scene, "drones_anim_light_effects", None)
    if stack is None:
        return
    name = _unique_name(effect.name, stack.entries, exclude_pointer=effect.as_pointer())
    if effect.name != name:
        effect.name = name
    _effect_changed(effect, _context)


class DroneAnimLightFunctionProperties(PropertyGroup):
    """A user-selected Python file and function; execution needs separate trust."""

    path: StringProperty(name="Python 文件", description="选择包含自定义函数的 Python 文件", subtype="FILE_PATH", update=_effect_changed)
    name: StringProperty(name="函数名称", description="输入要调用的函数名称", update=_effect_changed)


class DroneAnimLightVideoTarget(PropertyGroup):
    drone: PointerProperty(type=Object, update=_effect_changed)


class DroneAnimLightEffect(PropertyGroup):
    """Settings and texture references for one procedural or video effect."""

    drag_handle: BoolProperty(
        name="拖动灯效", description="按住六点手柄上下拖动，松开后调整顺序",
        default=False, options={"SKIP_SAVE", "HIDDEN"}, update=_drag_requested,
    )
    effect_id: StringProperty(name="Identifier", options={"HIDDEN"})
    name: StringProperty(name="名称", description="设置灯效名称", default="Untitled", update=_name_updated)
    list_tooltip: StringProperty(
        get=_get_list_tooltip, options={"SKIP_SAVE", "HIDDEN"},
    )
    enabled: BoolProperty(name="启用灯效", description="启用或暂停此灯效", default=True, update=_effect_changed)
    type: EnumProperty(
        name="颜色来源",
        description="选择灯效颜色的来源",
        items=(*PROCEDURAL_TYPE_ITEMS, ("VIDEO", "视频投影", "使用视频投影计算颜色", 4)),
        default="COLOR_RAMP",
        update=_effect_type_changed,
    )
    # The sidebar edits this filtered view without changing the stored type enum.
    procedural_type: EnumProperty(
        name="颜色来源",
        description="选择灯效颜色的来源",
        items=PROCEDURAL_TYPE_ITEMS,
        options={"SKIP_SAVE"},
        get=_get_procedural_type,
        set=_set_procedural_type,
    )
    frame_start: IntProperty(name="起始帧", description="灯效生效的第一帧（含）", default=0, update=_effect_changed)
    duration: IntProperty(name="持续帧数", description="灯效生效的帧数，包含起始帧和结束帧", default=1, min=1, update=_effect_changed)
    frame_end: IntProperty(name="结束帧", description="灯效生效的最后一帧（含）", get=_get_frame_end, set=_set_frame_end)
    fade_in_duration: IntProperty(name="淡入帧数", description="灯效开始时逐渐增强影响的帧数；0 表示不淡入", default=0, min=0, update=_effect_changed)
    fade_out_duration: IntProperty(name="淡出帧数", description="灯效结束时逐渐减弱影响的帧数；0 表示不淡出", default=0, min=0, update=_effect_changed)
    output: EnumProperty(name="输出 X", description="选择色带或图像水平采样位置的计算方式", items=OUTPUT_ITEMS, default="LAST_COLOR", update=_effect_changed)
    output_y: EnumProperty(name="输出 Y", description="选择图像垂直采样位置的计算方式", items=OUTPUT_ITEMS, default="LAST_COLOR", update=_effect_changed)
    output_mapping_mode: EnumProperty(name="映射 X", description="选择空间或距离输出的映射方式", items=MAPPING_ITEMS, update=_effect_changed)
    output_mapping_mode_y: EnumProperty(name="映射 Y", description="选择空间或距离输出的映射方式", items=MAPPING_ITEMS, update=_effect_changed)
    output_function: PointerProperty(type=DroneAnimLightFunctionProperties)
    output_function_y: PointerProperty(type=DroneAnimLightFunctionProperties)
    color_function: PointerProperty(type=DroneAnimLightFunctionProperties)
    preset_id: EnumProperty(name="内置效果", description="选择用于计算采样位置的内置灯效", items=get_preset_enum_items, default=0, update=_effect_changed)
    texture: PointerProperty(type=Texture, name="Texture", options={"HIDDEN"}, update=_effect_changed)
    mesh: PointerProperty(type=Object, name="目标网格", description="用于空间目标筛选或距离输出的网格对象", poll=_mesh_only, update=_effect_changed)
    drone_group: PointerProperty(type=Collection, name="无人机集合", description="仅影响此集合及其子集合中的无人机；留空时不按集合筛选", update=_effect_changed)
    missing_mesh_name: StringProperty(options={"HIDDEN"}, update=_effect_changed)
    missing_group_name: StringProperty(options={"HIDDEN"}, update=_effect_changed)
    missing_image_name: StringProperty(options={"HIDDEN"}, update=_effect_changed)
    target: EnumProperty(
        name="空间目标",
        description="按无人机与目标网格的位置关系筛选作用范围",
        items=(
            ("ALL", "全部无人机", "不按空间位置筛选无人机", 1),
            ("INSIDE_MESH", "网格内部", "影响目标网格内部或表面的无人机", 2),
            ("FRONT_SIDE", "首个面前方", "影响目标网格第一个面法线前方或平面上的无人机", 3),
        ),
        default="ALL",
        update=_effect_changed,
    )
    invert_target: BoolProperty(name="反向选择", description="反转空间目标的筛选结果，不反转无人机集合", default=False, update=_effect_changed)
    blend_mode: EnumProperty(name="混合模式", description="选择灯效颜色与已有颜色的混合方式", items=BLEND_ITEMS, default="NORMAL", update=_effect_changed)
    influence: FloatProperty(name="影响程度", description="设置灯效的整体作用强度；0 表示无影响", default=1.0, min=0.0, soft_max=1.0, update=_effect_changed)
    randomness: FloatProperty(name="随机偏移", description="随机偏移色带或图像的采样位置", default=0.0, min=0.0, soft_max=1.0, update=_effect_changed)

    video_texture: PointerProperty(type=Texture, update=_effect_changed)
    video_duration: IntProperty(min=0, update=_effect_changed)
    video_view_captured: BoolProperty(update=_effect_changed)
    video_view_matrix: FloatVectorProperty(size=16, update=_effect_changed)
    video_viewport_size: IntVectorProperty(size=2, min=1, update=_effect_changed)
    video_targets: CollectionProperty(type=DroneAnimLightVideoTarget)
    video_end_locked: BoolProperty(name="锁定到视频结束帧", description="锁定时按素材时长播放一轮；解锁后可截短或延长循环", default=True, update=_video_lock_changed)
    video_end: IntProperty(get=_get_frame_end, set=_set_frame_end, update=_effect_changed)

    # The decoder uses these aliases; enabled and frame range live in the shared model.
    @property
    def video_enabled(self):
        return self.enabled

    @property
    def video_start(self):
        return self.frame_start

    def get_time_fraction_for_frame(self, frame):
        return time_fraction(self.frame_start, self.duration, frame)


class DroneAnimLightEffectCollection(PropertyGroup):
    """Scene-specific effect stack and its current selection."""

    list_version: IntProperty(default=0, options={"HIDDEN"})
    enabled: BoolProperty(name="启用灯光效果", description="启用或暂停整个灯效列表", default=True, update=_effect_changed)
    entries: CollectionProperty(type=DroneAnimLightEffect)
    active_entry_index: IntProperty(name="Active effect", default=0, min=0)
    drag_target: IntProperty(default=-1, options={"SKIP_SAVE", "HIDDEN"})
    random_seed: IntProperty(name="随机种子", description="调整灯效采样位置的随机偏移结果", default=0, update=_effect_changed)

    @property
    def active_entry(self):
        index = self.active_entry_index
        return self.entries[index] if 0 <= index < len(self.entries) else None

    def append_effect(self, name="Untitled", *, select=True, effect_type="COLOR_RAMP", at_top=True):
        self.list_version = 2
        entry = self.entries.add()
        entry.effect_id = uuid4().hex
        entry.name = name
        entry.type = effect_type
        index = len(self.entries) - 1
        if at_top:
            from .ordering import move
            move(self.id_data, index, 0)
            index = 0
        if select:
            self.active_entry_index = index
        _effect_changed(self, None)
        return self.entries[index]

    def duplicate_active(self):
        index = self.active_entry_index
        if self.active_entry is None:
            return None
        copy = self.entries.add()
        source = self.entries[index]
        copy.effect_id = uuid4().hex
        copy.name = source.name
        for attr in (
            "enabled",
            "type",
            "frame_start",
            "duration",
            "fade_in_duration",
            "fade_out_duration",
            "output",
            "output_y",
            "output_mapping_mode",
            "output_mapping_mode_y",
            "preset_id",
            "mesh",
            "drone_group",
            "missing_mesh_name",
            "missing_group_name",
            "missing_image_name",
            "target",
            "invert_target",
            "blend_mode",
            "influence",
            "randomness",
            "video_texture", "video_duration", "video_view_captured",
            "video_view_matrix", "video_viewport_size", "video_end_locked",
        ):
            setattr(copy, attr, getattr(source, attr))
        for attr in ("output_function", "output_function_y", "color_function"):
            source_fn = getattr(source, attr)
            target_fn = getattr(copy, attr)
            target_fn.path = source_fn.path
            target_fn.name = source_fn.name
        if source.texture is not None:
            previous_texture = copy.texture
            texture = source.texture.copy()
            texture["drones_anim_light_effect_owner"] = copy.effect_id
            copy.texture = texture
            if previous_texture is not None and previous_texture.users == 0:
                bpy.data.textures.remove(previous_texture)
        copy.duration = source.duration
        for target in source.video_targets:
            copy.video_targets.add().drone = target.drone
        from .ordering import move
        move(self.id_data, len(self.entries) - 1, index + 1)
        self.active_entry_index = index + 1
        return self.active_entry

    def remove_active(self):
        entry = self.active_entry
        if entry is None:
            return
        index = self.active_entry_index
        effect_id = entry.effect_id
        video_texture = entry.video_texture
        entry.video_texture = None
        entry.texture = None
        self.entries.remove(index)
        for texture in tuple(bpy.data.textures):
            if (
                texture.get("drones_anim_light_effect_owner") == effect_id
                and texture.users == 0
            ):
                bpy.data.textures.remove(texture)
        from ..video_projection import discard_unused_video

        discard_unused_video(video_texture)
        self.active_entry_index = max(0, min(index, len(self.entries) - 1))
        _effect_changed(self, None)

    def move_active(self, direction):
        index = self.active_entry_index
        destination = index + direction
        if self.active_entry is not None and 0 <= destination < len(self.entries):
            from .ordering import move
            move(self.id_data, index, destination)
            self.active_entry_index = destination
            _effect_changed(self, None)


def register():
    Scene.drones_anim_light_effects = PointerProperty(type=DroneAnimLightEffectCollection)


def unregister():
    if hasattr(Scene, "drones_anim_light_effects"):
        del Scene.drones_anim_light_effects
