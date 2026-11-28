import maya.cmds as cmds

from Workshop.name import get_unique_name
from Workshop.selection.position import (
    get_selection_average_position,
)


def create_selection_locator(
    components: str | list[str] | None = None,
    name: str = "temp_loc",
    size: float = 1.0,
    select: bool = False,
) -> str:
    """
    Create a locator at the average position of a selection.

    Args:
        components: Components or objects to sample.
            Uses the current selection if None.
        name: Desired locator name.
        size: Locator display size.
        select: Select the newly created locator.
            Otherwise, preserve the original selection.

    Returns:
        Created locator transform.
    """

    selection = cmds.ls(
        selection=True,
        long=True,
    ) or []

    position = get_selection_average_position(
        components=components,
    )

    name = get_unique_name(name)

    locator = cmds.spaceLocator(
        name=name,
    )[0]

    cmds.xform(
        locator,
        worldSpace=True,
        translation=position,
    )

    cmds.setAttr(
        f"{locator}.localScale",
        size,
        size,
        size,
        type="double3",
    )

    if select:
        cmds.select(locator, replace=True)

    elif selection:
        cmds.select(selection, replace=True)

    else:
        cmds.select(clear=True)

    return locator