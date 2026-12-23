import maya.cmds as cmds
from Workshop.tag.core import sets_tag
from Workshop.skin.core import skin_geometry, transfer_skin_weights
from Workshop.skin.ng import apply_ng_skin_weights, init_layers_from_transforms,  write_ng_skin_weights
from .load_guides import RIG_BUILD_DIRECTORY, CANNON_DIRECTORY
from pathlib import Path

import Workshop.skin.split.operations
from Workshop.config import category_root



SKINNABLE_TYPES = {
    "mesh",
    "nurbsSurface",
    "nurbsCurve",
}

def remove_non_joint_influences(geometry: str):
    """Remove any non-joint influences from skinClusters on geometry."""

    history = cmds.listHistory(geometry) or []
    skin_clusters = cmds.ls(history, type="skinCluster") or []

    for skin_cluster in skin_clusters:
        influences = cmds.skinCluster(
            skin_cluster,
            query=True,
            influence=True,
        ) or []

        non_joint_influences = [
            influence
            for influence in influences
            if cmds.nodeType(influence) != "joint"
        ]

        for influence in non_joint_influences:
            print(
                f"Removing non-joint influence "
                f"'{influence}' from '{skin_cluster}'"
            )

            cmds.skinCluster(
                skin_cluster,
                edit=True,
                removeInfluence=influence,
            )

def is_skinnable(obj: str) -> bool:
    shapes = cmds.listRelatives(
        obj,
        shapes=True,
        noIntermediate=True,
        fullPath=True
    ) or []

    return any(
        cmds.nodeType(shape) in SKINNABLE_TYPES
        for shape in shapes
    )


def skin_meshes(geo_root:str='geo', skin_method:int=0, joint_set:str='bind_joints_set', force_single_cluster:bool =True):
    '''
    args:
    geo_root:group in maya that holds geo
    skin_method:0-Classic Linear, 1-Dual Qaut, 2-Weight Blended
    joint_set:selectionset name
    force_single: skins mesh if already skinned
    '''

    joints = cmds.sets(joint_set, query=True) or []
    joints = cmds.ls(joints, type="joint") #type:ignore

    children = cmds.listRelatives(geo_root, children=True, type="transform", allDescendents=True) or []


    for geo in children:
        if force_single_cluster:
            history = cmds.listHistory(geo) or []
            if cmds.ls(history, type="skinCluster"): #type:ignore
                continue
        skin = is_skinnable(obj=geo)
        if skin:
            skin_geometry(bind_joints=joints, geometry=geo, skin_method=skin_method,)
        else:
            pass
            #print(f'{geo} not skinnable')


def geo_tags(geo_root:str='geo'):
    children = cmds.listRelatives(geo_root, children=True, type="transform") or []
    for geo in children:
        sets_tag(geo, ['unreal_set'])


def apply_skins(
    character: str,
    geo_root: str = "geo",
    primary_mesh: str = "Cannon_UBM",
    rig_type: str = "Characters",
):
    skin_directory = (
        category_root(rig_type)
        / character
        / "skin_data"
    )

    # --------------------------------------------------
    # PRIMARY MESH
    # --------------------------------------------------

    primary_file = skin_directory / f"{primary_mesh}.json"
    primary_loaded = False

    if primary_file.is_file():
        apply_ng_skin_weights(
            weights_file=primary_file,
            geometry=primary_mesh,
        )

        Workshop.skin.split.operations.auto_split_weights(
            [primary_mesh]
        )

        primary_loaded = True

    else:
        cmds.warning(f"No primary skin weights found: {primary_file}")

    # --------------------------------------------------
    # SECONDARY MESHES
    # --------------------------------------------------

    children = cmds.listRelatives(
        geo_root,
        allDescendents=True,
        type="transform",
    ) or []

    for geo in children:

        if geo == primary_mesh or not is_skinnable(obj=geo):
            continue

        weights_file = skin_directory / f"{geo}.json"

        try:
            if weights_file.is_file():

                apply_ng_skin_weights(
                    weights_file=weights_file,
                    geometry=geo,
                )

                Workshop.skin.split.operations.auto_split_weights(
                    [geo]
                )

            elif primary_loaded:

                transfer_skin_weights(
                    source=primary_mesh,
                    target=geo,
                )

            else:
                cmds.warning(f"No saved skin weights for {geo}")

        except Exception as exc:
            cmds.warning(f"Skinning failed for {geo}: {exc}")


def export_skins(
    character: str,
    rig_type: str = "Characters",
    geo_root: str = "geo",
) -> list[Path]:
    """Export selected skin weights into the asset's skin_data directory."""

    selection = cmds.ls(
        selection=True,
        objectsOnly=True,
        long=True,
    ) or []

    # --------------------------------------------------
    # RESOLVE GEOMETRY
    # --------------------------------------------------

    if not selection:

        result = cmds.confirmDialog(
            title="Export Skin Weights",
            message=(
                "No objects are selected.\n\n"
                "Would you like to export all skinned geometry "
                f"under '{geo_root}'?"
            ),
            button=["Export All", "Cancel"],
            defaultButton="Cancel",
            cancelButton="Cancel",
            dismissString="Cancel",
            icon="question",
        )

        if result != "Export All":
            return []

        selection = cmds.listRelatives(
            geo_root,
            allDescendents=True,
            type="transform",
            fullPath=True,
        ) or []

    # --------------------------------------------------
    # FILTER SKINNED GEOMETRY
    # --------------------------------------------------

    geometry = []

    for obj in selection:

        # Resolve selected shapes to their transforms.
        if cmds.objectType(obj, isAType="shape"):

            parents = cmds.listRelatives(
                obj,
                parent=True,
                fullPath=True,
            ) or []

            if not parents:
                continue

            obj = parents[0]

        if not is_skinnable(obj):
            continue

        history = cmds.listHistory(obj) or []

        if not cmds.ls(history, type="skinCluster"):
            cmds.warning(f"Skipping unskinned geometry: {obj}")
            continue

        geometry.append(obj)

    # Remove duplicate geometry.
    geometry = list(dict.fromkeys(geometry))

    if not geometry:
        cmds.warning("No skinned geometry to export.")
        return []

    # --------------------------------------------------
    # RESOLVE EXPORT DIRECTORY
    # --------------------------------------------------

    skin_directory = (
        category_root(rig_type)
        / character
        / "skin_data"
    )

    skin_directory.mkdir(parents=True, exist_ok=True)

    export_paths: dict[Path, str] = {}

    for geo in geometry:

        # Remove DAG path and namespace.
        name = geo.rsplit("|", 1)[-1]
        name = name.rsplit(":", 1)[-1]

        path = skin_directory / f"{name}.json"

        if path in export_paths:
            raise ValueError(
                f"Multiple geometry objects resolve to {path.name}"
            )

        export_paths[path] = geo

    # --------------------------------------------------
    # EXPORT SKIN WEIGHTS
    # --------------------------------------------------

    exported: list[Path] = []

    for path, geo in export_paths.items():

        try:
            previous_modified = (
                path.stat().st_mtime_ns
                if path.is_file()
                else None
            )

            write_ng_skin_weights(
                filepath=path,
                geometry=geo,
                force=False,
            )

            # Verify that the exporter created the file.
            if not path.is_file():
                cmds.warning(
                    f"No skin weights file created: {path}"
                )
                continue

            # An unchanged file may indicate a cancelled overwrite.
            if path.stat().st_mtime_ns == previous_modified:
                print(f"Skin weights unchanged: {path}")
                continue

            exported.append(path)

            print(f"Exported skin weights: {path}")

        except Exception as exc:
            cmds.warning(
                f"Failed to export skin weights for {geo}: {exc}"
            )

    return exported