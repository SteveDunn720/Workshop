
from Workshop.io import export_maya_file
from Workshop.skin.ng import cleanup_ng_data_nodes
from pathlib import Path
import maya.cmds as cmds
from .meta_data import (
    add_rig_name_metadata,
    add_rig_version_metadata,
    resolve_rig_sub_version,
    save_rig_sub_version,
    validate_rig_name
)


def publish_rig(rig_name:str, directory:Path, variant:str|None = None):
    if not validate_rig_name(rig_name):
        return None
    if cmds.objExists('guides'):

        cmds.delete('guides')
    cmds.setAttr('DEV_offset.visibility', lock=False)
    cmds.setAttr('DEV_offset.visibility', 0)
    cmds.setAttr('visibility_options_ctrl.rig_vis', 0)
    cmds.setAttr('visibility_options_ctrl.skel_vis', 0)
    cleanup_ng_data_nodes()

    # --------------------------------------------------
    # RIG METADATA
    # --------------------------------------------------
    version = resolve_rig_sub_version(
        rig_name=rig_name,
        directory=directory,
    )

    add_rig_name_metadata(
        rig_name=rig_name,
        nodes_to_tag=["root", "geo"],
    )

    add_rig_version_metadata(
        rig_name=rig_name,
        version=version,
    )

    suffix = f"_{variant}" if variant else ""

    ## other publishes

    publish_FBX()
    publish_USD()

    ## rig publish

    export_maya_file(
        filepath=directory / f"{rig_name}{suffix}.mb",
        binary=True,
        nodes=["root"],
    )

    save_rig_sub_version(
        rig_name=rig_name,
        directory=directory,
        version=version,
    )


def publish_USD():
    pass

def publish_FBX():
    pass
