from Workshop.io import export_maya_file
from Workshop.skin.ng import cleanup_ng_data_nodes
from pathlib import Path
import maya.cmds as cmds


def publish_rig(rig_name:str, directory:Path, variant:str|None = None):

    cmds.delete('guides')
    cmds.setAttr('DEV_offset.visibility', lock=False)
    cmds.setAttr('DEV_offset.visibility', 0)
    cmds.setAttr('visibility_options_ctrl.rig_vis', 0)
    cmds.setAttr('visibility_options_ctrl.skel_vis', 0)
    cleanup_ng_data_nodes()

    publish_FBX()
    publish_USD()
    suffix = f"_{variant}" if variant else ""

    export_maya_file(
        filepath=directory / f"{rig_name}{suffix}.mb",
        binary=True,
        nodes=["root"],
    )


def publish_USD():
    pass

def publish_FBX():
    pass
