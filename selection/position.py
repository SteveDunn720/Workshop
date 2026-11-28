import maya.cmds as cmds

from Workshop.poly.convert import flatten_components, to_verts
from Workshop.poly.vertex import get_vertex_positions


Position = tuple[float, float, float]


def get_selection_positions(
    components: str | list[str] | None = None,
) -> list[Position]:
    """
    Get world-space positions from a selection.

    Polygon components are converted to unique vertices.
    NURBS CVs and other point components are queried directly.
    Transforms are sampled at their world-space rotate pivots.

    Args:
        components: Components or objects to sample.
            Uses the current selection if None.

    Returns:
        List of world-space XYZ positions.
    """

    if components is None:
        components = cmds.ls(
            selection=True,
            long=True,
        ) or []

    components = flatten_components(components)

    components = cmds.ls(
        components,
        long=True,
        flatten=True,
    ) or []

    vertices: list[str] = []
    points: list[str] = []
    transforms: list[str] = []

    poly_types = (
        ".vtx[",
        ".e[",
        ".f[",
        ".map[",
        ".vtxFace[",
    )

    for component in components:

        if any(
            component_type in component
            for component_type in poly_types
        ):
            vertices.append(component)

        elif "." in component:
            points.append(component)

        elif cmds.objectType(
            component,
            isAType="transform",
        ):
            transforms.append(component)

        else:
            raise ValueError(
                f"Unsupported selection: '{component}'."
            )

    positions: list[Position] = []

    # Polygon components
    if vertices:
        vertices = to_verts(vertices)

        vertices = cmds.ls(
            vertices,
            long=True,
            flatten=True,
        ) or []

        vertices = list(dict.fromkeys(vertices))

        positions.extend(
            get_vertex_positions(
                vertices=vertices,
                world_space=True,
            )
        )

    # NURBS CVs, lattice points, etc.
    for point in dict.fromkeys(points):
        position = cmds.pointPosition(
            point,
            world=True,
        )

        positions.append(
            (position[0], position[1], position[2])
        )

    # Object transforms
    for transform in dict.fromkeys(transforms):
        position = cmds.xform(
            transform,
            query=True,
            worldSpace=True,
            rotatePivot=True,
        )

        positions.append(
            (position[0], position[1], position[2])
        )

    return positions


def get_selection_average_position(
    components: str | list[str] | None = None,
) -> Position:
    """
    Get the average world-space position of a selection.

    Args:
        components: Components or objects to sample.
            Uses the current selection if None.

    Returns:
        Average world-space XYZ position.
    """

    positions = get_selection_positions(
        components=components,
    )

    if not positions:
        raise RuntimeError(
            "No valid selection points provided."
        )

    count = len(positions)

    return (
        sum(position[0] for position in positions) / count,
        sum(position[1] for position in positions) / count,
        sum(position[2] for position in positions) / count,
    )