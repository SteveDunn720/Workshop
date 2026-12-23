from Workshop.util import ensure_list
from Workshop.tag.core import add_tag, tag_info
import maya.cmds as cmds
import json
from pathlib import Path
import re


RIG_NAME_ATTR = 'rig_name'
RIG_VERSION_ATTR = 'rig_version'

RIG_NAME_TAG_NODE_LIST = ['geo', 'guides', 'root']
RIG_VERSION = 'Beta_v02'



def add_rig_name_metadata(rig_name:str, nodes_to_tag:str|list):
    nodes:list[str] = ensure_list(value=nodes_to_tag)
    for node in nodes:
        add_tag(object=node, tag_type=RIG_NAME_ATTR, tag_value=rig_name)


def resolve_version_path(
    rig_name: str,
    directory: Path,
) -> Path:
    return directory / "_versions" / f"{rig_name}.json"


def resolve_rig_sub_version(
    rig_name: str,
    directory: Path,
) -> int:
    """Return the next available publish version."""

    path = resolve_version_path(rig_name, directory)

    if not path.is_file():
        return 1

    with path.open("r", encoding="utf-8") as file:
        data = json.load(file)

    return int(data["version"]) + 1


def save_rig_sub_version(
    rig_name: str,
    directory: Path,
    version: int,
) -> None:
    """Record a successful rig publish."""

    path = resolve_version_path(rig_name, directory)
    path.parent.mkdir(parents=True, exist_ok=True)

    data = {
        "rig_name": rig_name,
        "rig_version": RIG_VERSION,
        "version": version,
    }

    temporary_path = path.with_suffix(".tmp")

    with temporary_path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=4)

    temporary_path.replace(path)


def add_rig_version_metadata(
    rig_name: str,
    version: int,
    node_to_tag: str = "root",
) -> None:

    add_tag(
        object=node_to_tag,
        tag_type=RIG_VERSION_ATTR,
        tag_value=f"{RIG_VERSION} : {rig_name}_{version:03d}",
    )


def get_rig_name_metadata() -> dict[str, str]:
    """Collect available rig name metadata from scene nodes."""

    results = {}

    for node in RIG_NAME_TAG_NODE_LIST:

        plug = f"{node}.{RIG_NAME_ATTR}"

        if not cmds.objExists(plug):
            continue

        if cmds.getAttr(plug, type=True) != "string":
            continue

        value = cmds.getAttr(plug)

        if value and value.strip():
            results[node] = value.strip()

    return results


def get_ubm_rig_names() -> dict[str, str]:
    """Resolve possible rig names from UBM geometry."""

    results = {}

    shapes = cmds.ls(
        type="mesh",
        noIntermediate=True,
        long=True,
    ) or []

    for shape in shapes:

        transform = shape.rsplit("|", 1)[0]

        name = transform.rsplit("|", 1)[-1]
        name = name.rsplit(":", 1)[-1]

        match = re.fullmatch(
            r"(.+?)_UBM(?:_.*)?",
            name,
            flags=re.IGNORECASE,
        )

        if match:
            results[transform] = match.group(1)

    return results


def validate_rig_name(rig_name: str) -> bool:
    """
    Validate the expected rig against scene metadata and geometry.

    Returns True if the operation is allowed to continue.
    """

    expected = rig_name.strip().casefold()

    if not expected:
        raise ValueError("Expected rig name cannot be empty.")

    metadata = get_rig_name_metadata()
    ubm_names = get_ubm_rig_names()

    discrepancies = []

    # --------------------------------------------------
    # VALIDATE METADATA
    # --------------------------------------------------

    for node, name in metadata.items():

        if name.casefold() != expected:
            discrepancies.append(
                f"Metadata ({node}): {name}"
            )

    # --------------------------------------------------
    # VALIDATE UBM GEOMETRY
    # --------------------------------------------------

    for node, name in ubm_names.items():

        if name.casefold() != expected:
            discrepancies.append(
                f"Geometry ({node.rsplit('|', 1)[-1]}): {name}"
            )

    # No conflicting information was found.
    if not discrepancies:
        return True

    # --------------------------------------------------
    # CONFIRM DISCREPANCY
    # --------------------------------------------------

    result = cmds.confirmDialog(
        title="Rig Name Mismatch",
        message=(
            f"Expected rig: {rig_name}\n\n"
            "The following discrepancies were found:\n\n"
            + "\n".join(discrepancies)
            + "\n\nAre you sure you want to continue?"
        ),
        button=[
            "Cancel",
            "Continue",
            "Continue and Update Metadata",
        ],
        defaultButton="Cancel",
        cancelButton="Cancel",
        dismissString="Cancel",
        icon="warning",
    )

    if result == "Continue and Update Metadata":

        nodes = [
            node
            for node in RIG_NAME_TAG_NODE_LIST
            if cmds.objExists(node)
        ]

        add_rig_name_metadata(
            rig_name=rig_name,
            nodes_to_tag=nodes,
        )

        return True

    return result == "Continue"