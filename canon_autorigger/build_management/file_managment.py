

from pathlib import Path
import maya.cmds as cmds

from Workshop.io.maya import export_maya_file, import_maya_file, new_maya_scene
from Workshop.config import RIG_BUILD_DIRECTORY, CANNON_DIRECTORY, CANNON_PROP_DIRECTORY
from Workshop.config import category_root


from Workshop.control.serialize import (
    apply_control_shapes_file,
    export_control_shapes_file,
)


def export_guides(rig:str, rig_type:str):
    model_file, guide_file, work_file = _resolve_path(rig=rig, rig_type=rig_type)


    top_level_nodes = cmds.ls(assemblies=True, type="transform")
    list_b = ["geo", "guides", "work"]
    exclude = set(list_b)
    difference = [obj for obj in top_level_nodes  if obj not in exclude]


    export_maya_file(filepath=Path(model_file), binary=True, nodes=['geo'] )
    export_maya_file(filepath=Path(guide_file), binary=True, nodes=['guides'] )
    if difference:
        print(f'{difference} will not be saved')
    if cmds.objExists('work'):
        export_maya_file(filepath=Path(work_file), binary=True, nodes=['work'] )

def import_guides(rig: str, rig_type: str, work:bool = True, new_scene:bool=False):
    if new_scene:
        new_maya_scene()
    model_file, guide_file, work_file = _resolve_path(
        rig=rig,
        rig_type=rig_type,
    )

    import_maya_file(filepath=Path(model_file))
    import_maya_file(filepath=Path(guide_file))

    if work:

        work_path = Path(f"{work_file}")

        if work_path.exists():
            result = cmds.confirmDialog(
                title="Import Work File",
                message=(
                    f"A work file was found for '{rig}'.\n\n"
                    "Would you like to import it?"
                ),
                button=["Import", "Skip"],
                defaultButton="Import",
                cancelButton="Skip",
                dismissString="Skip",
                icon="question",
            )

            if result == "Import":
                import_maya_file(filepath=work_path)

def _resolve_path(
    rig: str,
    rig_type: str,
) -> tuple[Path, Path, Path]:

    directory = category_root(rig_type) / rig

    return (
        directory / f"{rig}_model.mb",
        directory / f"{rig}_guides.mb",
        directory / f"{rig}_work.mb",
    )

"""def _resolve_path(rig:str, rig_type:str):
    if rig_type == 'prop':
        sub_direct = CANNON_PROP_DIRECTORY
    elif rig_type == 'Characters':
        sub_direct = CANNON_DIRECTORY
    model_file = rf'{RIG_BUILD_DIRECTORY}/{sub_direct}/{rig}/{rig}_model.mb'
    guide_file = rf'{RIG_BUILD_DIRECTORY}/{sub_direct}/{rig}/{rig}_guides.mb'
    work_file = rf'{RIG_BUILD_DIRECTORY}/{sub_direct}/{rig}/{rig}_work.mb'

    return [model_file, guide_file, work_file]"""



def resolve_control_shapes_path(
    rig: str,
    rig_type: str,
) -> Path:
    """Resolve the control shape JSON path for a rig."""
    return (
        category_root(rig_type)
        / rig
        / "control_data"
        / "control_shapes.json"
    )


def export_control_shapes(
    rig: str,
    rig_type: str,
) -> Path:
    """Export control shapes for the current rig."""
    path = resolve_control_shapes_path(rig, rig_type)

    path.parent.mkdir(parents=True, exist_ok=True)

    export_control_shapes_file(
        filepath=path,
        force=False,
    )

    return path


def import_control_shapes(
    rig: str,
    rig_type: str,
) -> bool:
    """Apply saved control shapes if available."""
    path = resolve_control_shapes_path(rig, rig_type)

    if not path.is_file():
        return False

    apply_control_shapes_file(filepath=path)

    return True