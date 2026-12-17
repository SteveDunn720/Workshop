from __future__ import annotations

from dataclasses import dataclass

import maya.cmds as cmds
from maya.api.OpenMaya import MMatrix

from Workshop.joint import create_joint
from Workshop.maya_api.attribute import (
    MatrixAttribute,
    ScalarAttribute,
)
from Workshop.maya_api.node import (
    BlendMatrixNode,
    MultMatrixNode,
    PickMatrixNode,
)
from Workshop.skin.split.tag import (
    WeightSplitTag,
    tag_for_weight_split,
)
from Workshop.transform.utils import create_transform


@dataclass
class FlexibleAttachment:
    """Semi-rigid attachment driven by two transforms."""

    driver: str
    offset: str

    front: str
    center: str
    rear: str

    flexibility: ScalarAttribute
    position_bias: ScalarAttribute

    main_blend: BlendMatrixNode
    front_blend: BlendMatrixNode
    rear_blend: BlendMatrixNode

    weight_split_tag: WeightSplitTag | None = None

    @property
    def joints(self) -> list[str]:
        """Bind joints ordered from front to rear."""
        return [
            self.front,
            self.center,
            self.rear,
        ]


def _get_rigid_matrix(
    name: str,
    transform: str,
) -> MatrixAttribute:
    """Return a world matrix without scale or shear."""

    pick = PickMatrixNode.create(name=f"{name}_PM")

    pick.input_matrix.connect_from(
        f"{transform}.worldMatrix[0]"
    )

    pick.use_scale.set(False)
    pick.use_shear.set(False)

    return pick.output_matrix


def _create_flexible_joint(
    name: str,
    source_matrix: MatrixAttribute,
    driver: str,
    parent: str,
    rest_matrix: MMatrix,
    flexibility: ScalarAttribute,
    radius: float,
    bind_set: bool,
    ue_set: bool,
) -> tuple[str, BlendMatrixNode]:
    """Create a joint blending rigid and flexible attachment."""

    source_rest = source_matrix.get()

    # Match the driver's orientation while retaining
    # the source transform's position.
    values = list(rest_matrix)
    values[12:15] = list(source_rest)[12:15]

    joint_rest = MMatrix(values)

    # Original rigid position relative to the driver.
    rigid_local = joint_rest * rest_matrix.inverse()

    # Maintain the joint's offset from its source.
    source_offset = joint_rest * source_rest.inverse()

    # Calculate the fully flexible attachment matrix
    # relative to the main driver.
    local = MultMatrixNode.create(
        name=f"{name}_flex_MM"
    )

    local.matrix_in[0].set(source_offset)

    local.matrix_in[1].connect_from(source_matrix)

    local.matrix_in[2].connect_from(
        f"{driver}.worldInverseMatrix[0]"
    )

    # Blend between rigid and flexible behavior.
    blend = BlendMatrixNode.create(
        name=f"{name}_flex_BM"
    )

    blend.input_matrix.set(rigid_local)

    target = blend.target[0]

    target.target_matrix.connect_from(
        local.matrix_sum
    )

    target.weight.connect_from(flexibility)

    # Create the bind joint through Workshop so it
    # participates in the existing joint collection.
    joint = create_joint(
        name=f"switch_{name}",
        parent=parent,
        radius=radius,
        bind_set=False,
        ue_set=False,
        connect=False
        
    )

    blend.output_matrix.connect_to(
        f"{joint}.offsetParentMatrix"
    )

    return joint, blend


def create_flexible_attachment(
    name: str,
    front: str,
    rear: str,
    parent: str | None = None,
    flexibility: float = 0.15,
    position_bias: float = 0.5,
    radius: float = 1.0,
    bind_set: bool = True,
    ue_set: bool = True,
    weight_split: bool = True,
) -> FlexibleAttachment:
    """Create a semi-rigid attachment between two transforms.

    The attachment's central transform follows a blended
    matrix between the front and rear sources.

    The outer bind joints blend between fixed positions
    relative to the center and flexible positions driven
    by their corresponding source transforms.

    Args:
        name: Base name for the attachment.
        front: Front source transform.
        rear: Rear source transform.
        parent: Optional parent for the driver.
        flexibility: Initial deformation blend, from 0 to 1.
        position_bias: Driver position and rotation blend.
        radius: Bind joint display radius.
        bind_set: Register joints in the bind joint set.
        ue_set: Register joints in the Unreal joint set.
        weight_split: Create automatic skin splitting metadata.

    Returns:
        FlexibleAttachment containing the transforms, joints,
        animator attributes, and blend nodes.

    Note:
        Build in the neutral pose. Source scale and shear
        are intentionally excluded from the attachment.
    """

    # -----------------------------------------
    # Validate inputs
    # -----------------------------------------

    sources = []

    for source in (front, rear):

        matches = cmds.ls(source, long=True) or []

        if len(matches) != 1:
            raise ValueError(
                f"Expected one source transform: {source}"
            )

        source = matches[0]

        if not cmds.objectType(
            source,
            isAType="transform",
        ):
            raise ValueError(
                f"Invalid attachment transform: {source}"
            )

        sources.append(source)

    front, rear = sources

    if front == rear:
        raise ValueError(
            "Front and rear must be different transforms."
        )

    if not 0.0 <= flexibility <= 1.0:
        raise ValueError(
            "Flexibility must be between 0 and 1."
        )

    if not 0.0 <= position_bias <= 1.0:
        raise ValueError(
            "Position bias must be between 0 and 1."
        )

    if radius <= 0.0:
        raise ValueError("Radius must be positive.")

    # -----------------------------------------
    # Main hierarchy
    # -----------------------------------------

    driver = create_transform(
        name=f"{name}_driver",
        parent=parent,
    )

    offset = create_transform(
        name=f"{name}_offset",
        parent=driver,
    )

    # -----------------------------------------
    # Animator attributes
    # -----------------------------------------

    flexibility_attr = ScalarAttribute.create(
        node=offset,
        name="flexibility",
        default=flexibility,
        min=0.0,
        max=1.0,
        keyable=True,
    )

    position_bias_attr = ScalarAttribute.create(
        node=offset,
        name="positionBias",
        default=position_bias,
        min=0.0,
        max=1.0,
        keyable=True,
    )

    # -----------------------------------------
    # Source matrices
    # -----------------------------------------

    front_matrix = _get_rigid_matrix(
        name=f"{name}_front",
        transform=front,
    )

    rear_matrix = _get_rigid_matrix(
        name=f"{name}_rear",
        transform=rear,
    )

    # -----------------------------------------
    # Main driver
    # -----------------------------------------

    main_blend = BlendMatrixNode.create(
        name=f"{name}_main_BM"
    )

    main_blend.input_matrix.connect_from(
        front_matrix
    )

    main_blend.target[0].target_matrix.connect_from(
        rear_matrix
    )

    main_blend.target[0].weight.connect_from(
        position_bias_attr
    )

    # Convert the world matrix to parent space.
    if parent is not None:

        driver_local = MultMatrixNode.create(
            name=f"{name}_driver_local_MM"
        )

        driver_local.matrix_in[0].connect_from(
            main_blend.output_matrix
        )

        driver_local.matrix_in[1].connect_from(
            f"{parent}.worldInverseMatrix[0]"
        )

        driver_output = driver_local.matrix_sum

    else:
        driver_output = main_blend.output_matrix

    driver_output.connect_to(
        f"{driver}.offsetParentMatrix"
    )

    rest_matrix = MatrixAttribute(
        f"{driver}.worldMatrix[0]"
    ).get()

    # -----------------------------------------
    # Center bind joint
    # -----------------------------------------

    center_joint = create_joint(
        name=f"switch_{name}_center",
        parent=offset,
        radius=radius,
        bind_set=False,
        ue_set=False,
        connect=False
    )

    # -----------------------------------------
    # Flexible outer joints
    # -----------------------------------------

    front_joint, front_blend = _create_flexible_joint(
        name=f"{name}_front",
        source_matrix=front_matrix,
        driver=driver,
        parent=offset,
        rest_matrix=rest_matrix,
        flexibility=flexibility_attr,
        radius=radius,
        bind_set=bind_set,
        ue_set=ue_set,
    )

    rear_joint, rear_blend = _create_flexible_joint(
        name=f"{name}_rear",
        source_matrix=rear_matrix,
        driver=driver,
        parent=offset,
        rest_matrix=rest_matrix,
        flexibility=flexibility_attr,
        radius=radius,
        bind_set=bind_set,
        ue_set=ue_set,
    )

    # -----------------------------------------
    # Return attachment data
    # -----------------------------------------

    attachment = FlexibleAttachment(
        driver=driver,
        offset=offset,
        front=front_joint,
        center=center_joint,
        rear=rear_joint,
        flexibility=flexibility_attr,
        position_bias=position_bias_attr,
        main_blend=main_blend,
        front_blend=front_blend,
        rear_blend=rear_blend,
    )

    # -----------------------------------------
    # Skin weight splitting
    # -----------------------------------------

    if weight_split:

        attachment.weight_split_tag = tag_for_weight_split(
            influence=attachment.center,
            split_influences=attachment.joints,
            degree=2,
            periodic=False,
        )

    return attachment