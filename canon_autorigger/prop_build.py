from dataclasses import dataclass
import maya.cmds as cmds

from Workshop.tag.core import get_tags

from .build_management.skin_geo import skin_meshes, apply_skins
from .build_management.load_guides import load_guides

from .prop_auto_resolve import (
    auto_build_prop,
    PropBuildResults,
)
from .build_management.config_scene import configure_canon_scene

from Workshop.canon_autorigger import modules
from Workshop.guide.core import read_guide
from Workshop.guide.resolver import ModuleInstance
from .build_management.file_managment import import_control_shapes


@dataclass
class PropRigConfig:
    rig_size: float = 1.0
    build_modules: bool = True
    skin: bool = False
    cleanup: bool = False


def build(
    rig_name: str,
    config: PropRigConfig | None = None,
) -> PropBuildResults | None:

    if config is None:
        config = PropRigConfig()

    # --------------------------------------------------
    # SCENE CONFIGURATION
    # --------------------------------------------------

    cmds.file(new=True, force=True)
    imported_nodes = load_guides(rig_type="Props", rig=rig_name)

    scene = configure_canon_scene(
        rig_name=rig_name,
        correctives=False,
    )

    cmds.refresh()

    # --------------------------------------------------
    # AUTO MODULE BUILD
    # --------------------------------------------------

    results = None

    if config.build_modules:

        # --------------------------------------------------
        # ROOT MODULE
        # --------------------------------------------------

        root = modules.Root(
            rig_size=scene.scene_size,
            joint_parent=scene.joints,
            parent=scene.rig,
            guides=[read_guide("root_M_guide")],
            root_control_shape='Prop_base',
        )

        root_info = root.build()

        root_instance = ModuleInstance(
            module="root",
            part="root",
            guides=["root_M_guide"],
        )

        # --------------------------------------------------
        # AUTO MODULE BUILD
        # --------------------------------------------------

        results = auto_build_prop(
            root="root_M_guide",
            parent=scene.rig,
            rig_size=scene.scene_size,
            build_root=False,
            external_instances=[root_instance],
        )

        # Include the explicitly built root in the results.
        results.instances.insert(0, root_instance)

        results.modules = {
            "root:root:M": root_info,
            **results.modules,
        }


    rig_nodes = cmds.listRelatives(scene.top, allDescendents=True, fullPath=False, shapes=False, type="transform")
    
    for node in rig_nodes:
        get_tags(node)

    #cmds.delete('guides')
    cmds.hide('guides')


    # skin geo start

    children = cmds.listRelatives(
        scene.geo,
        children=True,
        type="transform",
    ) or []

    first_child = children[0] if children else None

    object_attr = "root_M_guide.driver"
    value = None

    if cmds.objExists(object_attr):
        if cmds.getAttr(object_attr, type=True) == "string":
            candidate = cmds.getAttr(object_attr)

            if candidate and cmds.objExists(candidate):
                value = candidate

    primary_object = value if value else first_child

    skin_meshes()

    import_control_shapes(
        rig=rig_name,
        rig_type="Props",
    )
    apply_skins(character=rig_name, primary_mesh=primary_object, rig_type="Props",)

    return results