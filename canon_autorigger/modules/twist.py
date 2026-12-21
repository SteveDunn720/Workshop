from dataclasses import dataclass

import maya.cmds as cmds
from maya.api.OpenMaya import MPoint, MMatrix

from Workshop.control import create_control
from Workshop.joint import create_joint
from Workshop.skin.split.tag import tag_for_weight_split
from Workshop.transform.constraint import constraint
from Workshop.guide.core import create_guide_from_position
from Workshop.name import get_side
from Workshop.transform.quat import twist_extract_quat
from Workshop.maya_api.node import QuatToEulerNode
from maya.api.OpenMaya import MPoint, MMatrix, MVector


@dataclass
class TwistData:
    start_driver: str
    end_driver: str

    start_joint: str
    end_joint: str

    twist_joints: list[str]
    switch_twist_joints: list[str]

    control: object | None = None


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------


def _get_twist_axis_sign(
    source: str,
    target: str,
    primary_axis: str,
) -> float:
    """
    Determine whether the target's axial rotation
    matches the source's axial rotation direction.

    Evaluate at build time in the rest pose.
    """

    primary_axis = _validate_axis(primary_axis)

    axis = {
        "X": MVector(1, 0, 0),
        "Y": MVector(0, 1, 0),
        "Z": MVector(0, 0, 1),
    }[primary_axis]

    source_matrix = MMatrix(
        cmds.getAttr(f"{source}.worldMatrix[0]")
    )

    target_matrix = MMatrix(
        cmds.getAttr(f"{target}.worldMatrix[0]")
    )

    relative_matrix = (
        source_matrix * target_matrix.inverse()
    )

    source_axis = axis * relative_matrix
    source_axis.normalize()

    # Rotation axes are axial vectors. Reflected spaces
    # require an additional handedness correction.
    handedness = (
        -1.0 if relative_matrix.det3x3() < 0 else 1.0
    )

    alignment = (source_axis * axis) * handedness

    if abs(alignment) < 0.99:
        cmds.warning(
            f"{source} and {target} have misaligned "
            f"twist axes: {alignment:.3f}"
        )

    return -1.0 if alignment < 0 else 1.0

def _extract_segment_twist(
    start_driver: str,
    end_driver: str,
    primary_axis: str,
) -> str:

    primary_axis = _validate_axis(primary_axis)

    descriptor = start_driver.removesuffix("_jnt")

    twist_quat = twist_extract_quat(
        transform=end_driver,
        reference_space=start_driver,
        axis=primary_axis.lower(),
    )

    euler = QuatToEulerNode.create(
        name=f"{descriptor}_segment_twist_euler"
    )

    euler.input_quat.connect_from(twist_quat)

    # Keep the primary twist axis first in the Euler order.
    rotate_order = {
        "X": 0,  # XYZ
        "Y": 1,  # YZX
        "Z": 2,  # ZXY
    }[primary_axis]

    cmds.setAttr(
        f"{euler.name}.inputRotateOrder",
        rotate_order,
    )

    return f"{euler.name}.outputRotate{primary_axis}"

def _extract_root_twist(
    start_driver: str,
    primary_axis: str,
) -> str:
    """
    Extract axial root twist relative to the driver's
    parent and build-time rest orientation.

    Parent movement is removed before twist extraction.
    """

    primary_axis = _validate_axis(primary_axis)

    descriptor = start_driver.removesuffix("_jnt")

    parents = cmds.listRelatives(
        start_driver,
        parent=True,
        fullPath=True,
    ) or []

    # --------------------------------------------------
    # Current root matrix in its parent's space
    # --------------------------------------------------

    local = cmds.createNode(
        "multMatrix",
        name=f"{descriptor}_root_twist_local_MM",
    )

    cmds.connectAttr(
        f"{start_driver}.worldMatrix[0]",
        f"{local}.matrixIn[0]",
        force=True,
    )

    if parents:
        cmds.connectAttr(
            f"{parents[0]}.worldInverseMatrix[0]",
            f"{local}.matrixIn[1]",
            force=True,
        )

    # --------------------------------------------------
    # Capture the rest matrix
    # --------------------------------------------------

    rest_matrix = MMatrix(
        cmds.getAttr(f"{local}.matrixSum")
    )

    rest_inverse = rest_matrix.inverse()

    # --------------------------------------------------
    # Remove the rest orientation
    # --------------------------------------------------

    delta = cmds.createNode(
        "multMatrix",
        name=f"{descriptor}_root_twist_delta_MM",
    )

    cmds.connectAttr(
        f"{local}.matrixSum",
        f"{delta}.matrixIn[0]",
        force=True,
    )

    cmds.setAttr(
        f"{delta}.matrixIn[1]",
        *list(rest_inverse),
        type="matrix",
    )

    # --------------------------------------------------
    # Extract quaternion rotation
    # --------------------------------------------------

    decompose = cmds.createNode(
        "decomposeMatrix",
        name=f"{descriptor}_root_twist_DCM",
    )

    cmds.connectAttr(
        f"{delta}.matrixSum",
        f"{decompose}.inputMatrix",
        force=True,
    )

    # --------------------------------------------------
    # Isolate the axial quaternion
    #
    # Preserve only the primary component and W.
    # This removes the swing contribution.
    # --------------------------------------------------

    normalize = cmds.createNode(
        "quatNormalize",
        name=f"{descriptor}_root_twist_QN",
    )

    for axis in "XYZ":
        if axis == primary_axis:
            cmds.connectAttr(
                f"{decompose}.outputQuat{axis}",
                f"{normalize}.inputQuat{axis}",
                force=True,
            )
        else:
            cmds.setAttr(
                f"{normalize}.inputQuat{axis}",
                0.0,
            )

    cmds.connectAttr(
        f"{decompose}.outputQuatW",
        f"{normalize}.inputQuatW",
        force=True,
    )

    # --------------------------------------------------
    # Convert isolated twist to a signed angle
    # --------------------------------------------------

    euler = QuatToEulerNode.create(
        name=f"{descriptor}_root_twist_QTE"
    )

    euler.input_quat.connect_from(
        f"{normalize}.outputQuat"
    )

    cmds.setAttr(
        f"{euler.name}.inputRotateOrder",
        {"X": 0, "Y": 1, "Z": 2}[primary_axis],
    )

    return f"{euler.name}.outputRotate{primary_axis}"

def _validate_axis(primary_axis: str) -> str:
    """
    Validate and normalize a primary axis.
    """

    primary_axis = primary_axis.upper()

    if primary_axis not in {"X", "Y", "Z"}:
        raise ValueError(
            f"Invalid primary_axis: {primary_axis}. "
            "Expected X, Y, or Z."
        )

    return primary_axis


def _get_other_axes(primary_axis: str) -> tuple[str, str]:
    """
    Return the two non-primary axes.
    """

    axes = ["X", "Y", "Z"]
    axes.remove(primary_axis)

    return axes[0], axes[1]


def _get_twist_weight(
    index: int,
    count: int,
    start_at_root: bool = False,
    root_offset: float = 0.1,
) -> float:
    """
    Return the normalized position of a twist joint along the segment.

    Example with two twist joints:

        start     twist01     twist02      end
         0.0       0.333       0.666       1.0
    """

    default_weight = (index + 1) / (count + 1)

    if not start_at_root:
        return default_weight

    # Move the first joint close to the root, keeping the final joint
    # at its original position and spreading the remaining joints evenly.
    if not 0.0 <= root_offset < 1.0:
        raise ValueError("root_offset must be between 0 (inclusive) and 1 (exclusive).")

    if count == 1:
        return root_offset

    last_weight = count / (count + 1)
    if root_offset >= last_weight:
        raise ValueError("root_offset must be smaller than the last twist position.")

    return root_offset + (last_weight - root_offset) * index / (count - 1)


def _get_control_weight(
    twist_weight: float,
) -> float:
    """
    Return the influence of the midpoint control.

    The influence peaks at the middle of the segment and falls to
    zero at either endpoint.

        position:
            0.0     0.25     0.5     0.75     1.0

        influence:
            0.0      0.5     1.0      0.5     0.0
    """

    return 1.0 - abs((twist_weight - 0.5) * 2.0)


def _get_control_transform(control) -> str | None:
    """
    Resolve either a Workshop Control object or a Maya transform name
    into the actual control transform.
    """

    if control is None:
        return None

    if isinstance(control, str):
        return control

    if hasattr(control, "ctrl"):
        return control.ctrl

    return None


# ----------------------------------------------------------------------
# Joint Creation
# ----------------------------------------------------------------------

def create_twist_joints(
    start_joint: str,
    end_joint: str,
    twist_count: int = 2,
    primary_axis: str = "Y",
    invert: bool = False,
    start_at_root: bool = False,
    root_offset: float = 0.1,
) -> list[str]:
    """
    Create twist joints between two existing deformation joints.

    Twist joints are parented beneath the start deformation joint and
    distributed evenly along the segment.

    The end joint itself represents 100% of the segment, so generated
    twist joints do not occupy the endpoint.
    """

    if twist_count < 1:
        raise ValueError(
            "twist_count must be at least 1."
        )

    primary_axis = _validate_axis(primary_axis)

    bone_length = cmds.getAttr(
        f"{end_joint}.translate{primary_axis}"
    )

    # Keeping this matching your existing setup.
    mod = 1

    descriptor = start_joint.removesuffix("_jnt")

    twist_joints = []

    for i in range(twist_count):

        position = _get_twist_weight(
            index=i,
            count=twist_count,
            start_at_root=start_at_root,
            root_offset=root_offset,
        )

        twist_joint = create_joint(
            name=f"{descriptor}_twist_{i + 1:02d}",
            transform=start_joint,
            parent=start_joint,
            connect=False,
            bind_set=True,
            ue_set=True,
            dont_mirror=True,
        )

        cmds.setAttr(
            f"{twist_joint}.translate{primary_axis}",
            bone_length * position * mod,
        )

        twist_joints.append(
            twist_joint
        )

    return twist_joints


def create_twist_switch_joints(
    start_driver: str,
    twist_joints: list[str],
) -> list[str]:
    """Create an unskinned driver counterpart for each bind twist joint.

    Parenting them under the switch root means their inherited rotation
    comes directly from the switch skeleton, not from the constrained
    deformation skeleton.  The twist/bend network drives these joints;
    parent constraints make the deformation joints follow.
    """
    switch_twists = []

    for i, bind_twist in enumerate(twist_joints, start=1):
        name = bind_twist.removesuffix("_jnt")
        if name.startswith("def_"):
            name = name[4:]

        switch_twist = create_joint(
            name=f"switch_{name}",
            transform=bind_twist,
            parent=start_driver,
            connect=False,
            bind_set=False,
            ue_set=False,
            dont_mirror=True,
        )
        switch_twists.append(switch_twist)

    return switch_twists


# ----------------------------------------------------------------------
# Weight Split
# ----------------------------------------------------------------------

def setup_twist_tag(
    start_joint: str,
    twist_joints: list[str],
):
    if not twist_joints:
        return

    split_influences = list(twist_joints)

    while len(split_influences) < 3:
        split_influences.append(split_influences[-1])

    tag_for_weight_split(
        influence=start_joint,
        split_influences=split_influences,
    )


# ----------------------------------------------------------------------
# Optional Mid Control
# ----------------------------------------------------------------------

def create_twist_control(
    start_driver: str,
    end_driver: str,
    primary_axis: str,
    control_parent: str | None = None,
    rig_size: float = 1.0,
    control_shape: str = "round_square",
    reference_start_driver: str | None = None,
    reference_end_driver: str | None = None,
):
    """
    Create a bend/twist control between two drivers.

    Behavior:
        Position:
            50/50 between start_driver and end_driver.

        Orientation:
            Follows start_driver only.

        This means:
            upper control -> between upper and mid
            lower control -> between mid and lower

        The orientation always comes from the segment's start/parent
        driver rather than being blended between the two drivers.

        Using an orientConstraint for rotation also preserves behavior
        correctly on mirrored joint chains.
    """

    primary_axis = _validate_axis(primary_axis)

    # The original switch joint preserves the control's behavior-mirrored
    # creation space and naming. The offset driver is for live motion only.
    placement_start = reference_start_driver or start_driver
    placement_end = reference_end_driver or end_driver
    descriptor = placement_start.rsplit("|", 1)[-1].removesuffix("_jnt")

    # ---------------------------------------------------------
    # Temporary placement transform
    # ---------------------------------------------------------

    midpoint = create_guide_from_position(guide_name=f"{descriptor}_twist_mid", pos=placement_start)


    # Get the end driver's world position.
    end_position = cmds.xform(
        placement_end,
        query=True,
        worldSpace=True,
        translation=True,
    )

    # Convert the end position into the start driver's local space.

    start_inverse = MMatrix(
        cmds.getAttr(f"{placement_start}.worldInverseMatrix[0]")
    )

    local_end = MPoint(*end_position) * start_inverse

    # Move halfway toward the end in local space.
    cmds.move(
        local_end.x * 0.5,
        local_end.y * 0.5,
        local_end.z * 0.5,
        midpoint.name,
        relative=True,
        objectSpace=True,
    )

    # ---------------------------------------------------------
    # Create control
    # ---------------------------------------------------------

    control = create_control(
        name=f"{descriptor}_twist",
        transform=midpoint.name,
        parent=control_parent,
        size=rig_size,
        control_shape=control_shape,
        direction=primary_axis.lower(),
    )

    cmds.delete(midpoint.name)

    # 0 = existing inherited root rotation; 1 = distributed root twist.
    cmds.addAttr(
        control.ctrl,
        longName="twist_distribution",
        attributeType="double",
        minValue=0.0,
        maxValue=1.0,
        defaultValue=0,
        keyable=False,
    )

    # ---------------------------------------------------------
    # POSITION
    #
    # 50/50 blend between start and end.
    # Rotation is explicitly disabled on this blend.
    # ---------------------------------------------------------

    position_blend = cmds.createNode(
        "blendMatrix",
        name=f"{descriptor}_twist_mid_position_blendMatrix",
    )

    # Start driver is the base matrix.
    cmds.connectAttr(
        f"{start_driver}.worldMatrix[0]",
        f"{position_blend}.inputMatrix",
        force=True,
    )

    # End driver is the target.
    cmds.connectAttr(
        f"{end_driver}.worldMatrix[0]",
        f"{position_blend}.target[0].targetMatrix",
        force=True,
    )

    cmds.setAttr(
        f"{position_blend}.target[0].weight",
        0.5,
    )

    # Translation only.
    cmds.setAttr(
        f"{position_blend}.target[0].translateWeight",
        1.0,
    )

    cmds.setAttr(
        f"{position_blend}.target[0].rotateWeight",
        0.0,
    )

    cmds.setAttr(
        f"{position_blend}.target[0].scaleWeight",
        0.0,
    )

    cmds.setAttr(
        f"{position_blend}.target[0].shearWeight",
        0.0,
    )

    # ---------------------------------------------------------
    # Convert blended WORLD position into control.top's
    # parent space.
    # ---------------------------------------------------------

    position_local = cmds.createNode(
        "multMatrix",
        name=f"{descriptor}_twist_mid_position_local_multMatrix",
    )

    cmds.connectAttr(
        f"{position_blend}.outputMatrix",
        f"{position_local}.matrixIn[0]",
        force=True,
    )

    cmds.connectAttr(
        f"{control.top}.parentInverseMatrix[0]",
        f"{position_local}.matrixIn[1]",
        force=True,
    )

    position_decompose = cmds.createNode(
        "decomposeMatrix",
        name=f"{descriptor}_twist_mid_position_decomposeMatrix",
    )

    cmds.connectAttr(
        f"{position_local}.matrixSum",
        f"{position_decompose}.inputMatrix",
        force=True,
    )

    # We ONLY take translation from this matrix.
    cmds.connectAttr(
        f"{position_decompose}.outputTranslate",
        f"{control.top}.translate",
        force=True,
    )

    # ---------------------------------------------------------
    # ORIENTATION
    #
    # Follow the start driver only.
    #
    # maintainOffset=True is important here because the control
    # has already been created with its correct initial
    # orientation. This preserves that relationship on both
    # normal and behavior-mirrored chains.
    # ---------------------------------------------------------

    cmds.orientConstraint(
        start_driver,
        control.top,
        maintainOffset=True,
    )

    # ---------------------------------------------------------
    # Lock / hide scale
    # ---------------------------------------------------------

    for axis in "XYZ":

        attr = f"{control.ctrl}.scale{axis}"

        cmds.setAttr(
            attr,
            lock=True,
            keyable=False,
            channelBox=False,
        )

    # ---------------------------------------------------------
    # Lock / hide non-twist rotations
    # ---------------------------------------------------------

    for axis in "XYZ":

        if axis == primary_axis:
            continue

        attr = f"{control.ctrl}.rotate{axis}"

        cmds.setAttr(
            attr,
            lock=True,
            keyable=False,
            channelBox=False,
        )

    return control




# ----------------------------------------------------------------------
# Rotation Driving
# ----------------------------------------------------------------------

def _drive_twist_rotation(
    end_driver: str,
    twist_joint: str,
    primary_axis: str,
    weight: float,
    control=None,
    twist_source: str | None = None,
    root_twist_source: str | None = None,
    root_rest_twist: float = 0.0,
    distribution_weight: float = 1.0,
    segment_sign: float = 1.0,
    root_sign: float = 1.0,
    control_sign: float = 1.0,
):
    """Drive the existing automatic/control twist, optionally redistributing
    the axial rotation inherited from the start deformation joint.

    twist_distribution = 0: exact previous rotation behavior.
    twist_distribution = 1: cancel root twist on the first twist joint,
                            restore it progressively toward the last.

    Only the primary rotation axis is modified. All translation/stretch
    networks remain unchanged.
    """
    if twist_source is None:
        twist_source = f"{end_driver}.rotate{primary_axis}"

    twist_mult = cmds.createNode(
        "multiplyDivide", name=f"{twist_joint}_twist_mult",
    )
    cmds.setAttr(f"{twist_mult}.operation", 1)
    cmds.connectAttr(twist_source, f"{twist_mult}.input1X", force=True)
    cmds.setAttr(
        f"{twist_mult}.input2X",
        weight * segment_sign,
    )
    result = f"{twist_mult}.outputX"

    control_transform = _get_control_transform(control)
    if control_transform:
        control_weight = _get_control_weight(weight)
        control_mult = cmds.createNode(
            "multiplyDivide", name=f"{twist_joint}_control_twist_mult",
        )
        cmds.setAttr(f"{control_mult}.operation", 1)
        cmds.connectAttr(
            f"{control_transform}.rotate{primary_axis}",
            f"{control_mult}.input1X", force=True,
        )
        cmds.setAttr(
            f"{control_mult}.input2X",
            control_weight * control_sign,
        )

        twist_add = cmds.createNode(
            "plusMinusAverage", name=f"{twist_joint}_twist_add",
        )
        cmds.setAttr(f"{twist_add}.operation", 1)
        cmds.connectAttr(result, f"{twist_add}.input1D[0]", force=True)
        cmds.connectAttr(
            f"{control_mult}.outputX", f"{twist_add}.input1D[1]", force=True,
        )
        result = f"{twist_add}.output1D"

    distribution_attr = (
        f"{control_transform}.twist_distribution"
        if control_transform and cmds.attributeQuery(
            "twist_distribution", node=control_transform, exists=True,
        )
        else None
    )
    if distribution_attr and root_twist_source is not None:
        # Remove only the root rotation added since the bind pose.
        # This prevents an offset when the distribution attribute is enabled.
        root_delta = cmds.createNode(
            "plusMinusAverage", name=f"{twist_joint}_root_twist_delta",
        )
        cmds.setAttr(f"{root_delta}.operation", 2)  # subtract
        cmds.connectAttr(
            root_twist_source, f"{root_delta}.input1D[0]", force=True,
        )
        cmds.setAttr(f"{root_delta}.input1D[1]", root_rest_twist)

        # Negative fraction of inherited root twist to subtract:
        # first twist = -1.0, last twist = 0.0.
        root_cancel = cmds.createNode(
            "multiplyDivide", name=f"{twist_joint}_root_twist_cancel",
        )
        cmds.connectAttr(
            f"{root_delta}.output1D", f"{root_cancel}.input1X", force=True,
        )
        cmds.setAttr(
            f"{root_cancel}.input2X",
            -(1.0 - distribution_weight) * root_sign,
        )

        distribution_mult = cmds.createNode(
            "multiplyDivide", name=f"{twist_joint}_distribution_mult",
        )
        cmds.connectAttr(
            f"{root_cancel}.outputX", f"{distribution_mult}.input1X",
            force=True,
        )
        cmds.connectAttr(
            distribution_attr, f"{distribution_mult}.input2X", force=True,
        )

        distribution_add = cmds.createNode(
            "plusMinusAverage", name=f"{twist_joint}_distribution_add",
        )
        cmds.connectAttr(result, f"{distribution_add}.input1D[0]", force=True)
        cmds.connectAttr(
            f"{distribution_mult}.outputX",
            f"{distribution_add}.input1D[1]", force=True,
        )
        result = f"{distribution_add}.output1D"

    cmds.connectAttr(
        result, f"{twist_joint}.rotate{primary_axis}", force=True,
    )


# ----------------------------------------------------------------------
# Translation Driving
# ----------------------------------------------------------------------

def _create_translation_result(
    end_driver: str,
    twist_joint: str,
    axis: str,
    weight: float,
    rest_end: float,
    rest_twist: float,
    control=None,
) -> str:
    """
    Create the translation calculation for one axis.

    Automatic translation:

        restTwist
            +
        ((currentEnd - restEnd) * twistWeight)

    Optional control:

        +
        (controlTranslate * midpointFalloff)

    Returns the output plug containing the final unclamped value.
    """

    end_attr = (
        f"{end_driver}.translate{axis}"
    )

    # ---------------------------------------------------------
    # End-driver delta
    #
    # current - rest
    # ---------------------------------------------------------

    delta = cmds.createNode(
        "plusMinusAverage",
        name=f"{twist_joint}_translate{axis}_delta",
    )

    cmds.setAttr(
        f"{delta}.operation",
        2,
    )

    cmds.connectAttr(
        end_attr,
        f"{delta}.input1D[0]",
        force=True,
    )

    cmds.setAttr(
        f"{delta}.input1D[1]",
        rest_end,
    )

    # ---------------------------------------------------------
    # Percentage of delta
    # ---------------------------------------------------------

    translate_mult = cmds.createNode(
        "multiplyDivide",
        name=f"{twist_joint}_translate{axis}_mult",
    )
    cmds.setAttr(f"{translate_mult}.operation", 1)

    cmds.connectAttr(
        f"{delta}.output1D",
        f"{translate_mult}.input1X",
        force=True,
    )

    cmds.setAttr(
        f"{translate_mult}.input2X",
        weight,
    )

    # ---------------------------------------------------------
    # Add original twist position
    # ---------------------------------------------------------

    result = cmds.createNode(
        "plusMinusAverage",
        name=f"{twist_joint}_translate{axis}_add",
    )
    cmds.setAttr(f"{result}.operation", 1)

    cmds.setAttr(
        f"{result}.input1D[0]",
        rest_twist,
    )

    cmds.connectAttr(
        f"{translate_mult}.outputX",
        f"{result}.input1D[1]",
        force=True,
    )

    automatic_output = (
        f"{result}.output1D"
    )

    # ---------------------------------------------------------
    # Optional midpoint control
    # ---------------------------------------------------------

    control_transform = _get_control_transform(
        control
    )

    if not control_transform:
        return automatic_output

    control_weight = _get_control_weight(
        weight
    )

    control_mult = cmds.createNode(
        "multiplyDivide",
        name=f"{twist_joint}_control_translate{axis}_mult",
    )
    cmds.setAttr(f"{control_mult}.operation", 1)

    cmds.connectAttr(
        f"{control_transform}.translate{axis}",
        f"{control_mult}.input1X",
        force=True,
    )

    cmds.setAttr(
        f"{control_mult}.input2X",
        control_weight,
    )

    control_add = cmds.createNode(
        "plusMinusAverage",
        name=f"{twist_joint}_control_translate{axis}_add",
    )
    cmds.setAttr(f"{control_add}.operation", 1)

    cmds.connectAttr(
        automatic_output,
        f"{control_add}.input1D[0]",
        force=True,
    )

    cmds.connectAttr(
        f"{control_mult}.outputX",
        f"{control_add}.input1D[1]",
        force=True,
    )

    return f"{control_add}.output1D"


def _connect_primary_translation_clamp(
    source: str,
    end_driver: str,
    twist_joint: str,
    primary_axis: str,
    weight: float,
    negative: bool,
):
    """
    Clamp a twist joint so it cannot pass either end of its segment.

    Works for both positive and negative / mirrored bone directions.

    Instead of assuming:

        positive bone -> min is root, max is end
        negative bone -> max is root, min is end

    we calculate both boundaries from the current segment length and
    then determine which is numerically the minimum / maximum.

    `negative` is retained in the signature for compatibility, but the
    clamp no longer needs to branch based on it.
    """

    twist_attr = f"{twist_joint}.translate{primary_axis}"
    end_attr = f"{end_driver}.translate{primary_axis}"

    # ---------------------------------------------------------
    # Boundary at the START side
    #
    # Keep the twist joint `weight` units away from zero.
    #
    # Positive segment:
    #     +weight
    #
    # Negative segment:
    #     -weight
    # ---------------------------------------------------------

    start_boundary = cmds.createNode(
        "condition",
        name=f"{twist_joint}_translate{primary_axis}_startBoundary",
    )

    # Is the current segment length >= 0?
    cmds.setAttr(
        f"{start_boundary}.operation",
        3,  # Greater Than or Equal
    )

    cmds.connectAttr(
        end_attr,
        f"{start_boundary}.firstTerm",
        force=True,
    )

    cmds.setAttr(
        f"{start_boundary}.secondTerm",
        0.0,
    )

    # Positive segment.
    cmds.setAttr(
        f"{start_boundary}.colorIfTrueR",
        weight,
    )

    # Negative / mirrored segment.
    cmds.setAttr(
        f"{start_boundary}.colorIfFalseR",
        -weight,
    )

    # ---------------------------------------------------------
    # Boundary at the END side
    #
    # Keep the twist joint (1-weight) units away from the end.
    #
    # Positive:
    #     end - remaining
    #
    # Negative:
    #     end + remaining
    # ---------------------------------------------------------

    remaining_weight = 1.0 - weight

    end_positive = cmds.createNode(
        "plusMinusAverage",
        name=f"{twist_joint}_translate{primary_axis}_endPositive",
    )
    cmds.setAttr(f"{end_positive}.operation", 1)

    cmds.connectAttr(
        end_attr,
        f"{end_positive}.input1D[0]",
        force=True,
    )

    cmds.setAttr(
        f"{end_positive}.input1D[1]",
        -remaining_weight,
    )

    end_negative = cmds.createNode(
        "plusMinusAverage",
        name=f"{twist_joint}_translate{primary_axis}_endNegative",
    )
    cmds.setAttr(f"{end_negative}.operation", 1)

    cmds.connectAttr(
        end_attr,
        f"{end_negative}.input1D[0]",
        force=True,
    )

    cmds.setAttr(
        f"{end_negative}.input1D[1]",
        remaining_weight,
    )

    end_boundary = cmds.createNode(
        "condition",
        name=f"{twist_joint}_translate{primary_axis}_endBoundary",
    )

    cmds.setAttr(
        f"{end_boundary}.operation",
        3,  # Greater Than or Equal
    )

    cmds.connectAttr(
        end_attr,
        f"{end_boundary}.firstTerm",
        force=True,
    )

    cmds.setAttr(
        f"{end_boundary}.secondTerm",
        0.0,
    )

    cmds.connectAttr(
        f"{end_positive}.output1D",
        f"{end_boundary}.colorIfTrueR",
        force=True,
    )

    cmds.connectAttr(
        f"{end_negative}.output1D",
        f"{end_boundary}.colorIfFalseR",
        force=True,
    )

    # ---------------------------------------------------------
    # Determine actual MIN boundary
    # ---------------------------------------------------------

    minimum = cmds.createNode(
        "condition",
        name=f"{twist_joint}_translate{primary_axis}_minimum",
    )

    # start < end
    cmds.setAttr(
        f"{minimum}.operation",
        4,  # Less Than
    )

    cmds.connectAttr(
        f"{start_boundary}.outColorR",
        f"{minimum}.firstTerm",
        force=True,
    )

    cmds.connectAttr(
        f"{end_boundary}.outColorR",
        f"{minimum}.secondTerm",
        force=True,
    )

    cmds.connectAttr(
        f"{start_boundary}.outColorR",
        f"{minimum}.colorIfTrueR",
        force=True,
    )

    cmds.connectAttr(
        f"{end_boundary}.outColorR",
        f"{minimum}.colorIfFalseR",
        force=True,
    )

    # ---------------------------------------------------------
    # Determine actual MAX boundary
    # ---------------------------------------------------------

    maximum = cmds.createNode(
        "condition",
        name=f"{twist_joint}_translate{primary_axis}_maximum",
    )

    # start > end
    cmds.setAttr(
        f"{maximum}.operation",
        2,  # Greater Than
    )

    cmds.connectAttr(
        f"{start_boundary}.outColorR",
        f"{maximum}.firstTerm",
        force=True,
    )

    cmds.connectAttr(
        f"{end_boundary}.outColorR",
        f"{maximum}.secondTerm",
        force=True,
    )

    cmds.connectAttr(
        f"{start_boundary}.outColorR",
        f"{maximum}.colorIfTrueR",
        force=True,
    )

    cmds.connectAttr(
        f"{end_boundary}.outColorR",
        f"{maximum}.colorIfFalseR",
        force=True,
    )

    # ---------------------------------------------------------
    # Clamp
    # ---------------------------------------------------------

    clamp = cmds.createNode(
        "clamp",
        name=f"{twist_joint}_translate{primary_axis}_clamp",
    )

    cmds.connectAttr(
        f"{minimum}.outColorR",
        f"{clamp}.minR",
        force=True,
    )

    cmds.connectAttr(
        f"{maximum}.outColorR",
        f"{clamp}.maxR",
        force=True,
    )

    cmds.connectAttr(
        source,
        f"{clamp}.inputR",
        force=True,
    )

    cmds.connectAttr(
        f"{clamp}.outputR",
        twist_attr,
        force=True,
    )



def _drive_twist_translation(
    start_driver: str,
    end_driver: str,
    twist_joint: str,
    primary_axis: str,
    weight: float,
    end_rest_translate: dict[str, float] | None = None,
    control=None,
    world_midpoint_translation: bool = False,
):
    """
    Drive a twist joint's position between start_driver and end_driver.

    The automatic position is calculated in WORLD SPACE:

        start_driver ---- twist ---- end_driver
                         weight

    The resulting world position is then converted into the local
    space of the twist joint's parent.

    This avoids relying on local translate axis signs, so the same
    setup works on behavior-mirrored chains.

    The optional midpoint control is additive in the twist joint's
    local space with falloff toward the segment ends.
    """

    primary_axis = _validate_axis(primary_axis)

    # ---------------------------------------------------------
    # World-space position blend
    # ---------------------------------------------------------

    blend = cmds.createNode(
        "blendMatrix",
        name=f"{twist_joint}_position_blendMatrix",
    )

    cmds.connectAttr(
        f"{start_driver}.worldMatrix[0]",
        f"{blend}.inputMatrix",
        force=True,
    )

    cmds.connectAttr(
        f"{end_driver}.worldMatrix[0]",
        f"{blend}.target[0].targetMatrix",
        force=True,
    )

    cmds.setAttr(
        f"{blend}.target[0].weight",
        weight,
    )

    # Position only.
    cmds.setAttr(
        f"{blend}.target[0].translateWeight",
        1.0,
    )

    cmds.setAttr(
        f"{blend}.target[0].rotateWeight",
        0.0,
    )

    cmds.setAttr(
        f"{blend}.target[0].scaleWeight",
        0.0,
    )

    cmds.setAttr(
        f"{blend}.target[0].shearWeight",
        0.0,
    )

    # ---------------------------------------------------------
    # Convert world-space result into twist parent space
    # ---------------------------------------------------------

    parent = cmds.listRelatives(
        twist_joint,
        parent=True,
        fullPath=True,
    )

    if not parent:
        raise RuntimeError(
            f"{twist_joint} must have a parent."
        )

    parent = parent[0]

    local_mult = cmds.createNode(
        "multMatrix",
        name=f"{twist_joint}_position_local_multMatrix",
    )

    cmds.connectAttr(
        f"{blend}.outputMatrix",
        f"{local_mult}.matrixIn[0]",
        force=True,
    )

    cmds.connectAttr(
        f"{parent}.worldInverseMatrix[0]",
        f"{local_mult}.matrixIn[1]",
        force=True,
    )

    decompose = cmds.createNode(
        "decomposeMatrix",
        name=f"{twist_joint}_position_decomposeMatrix",
    )

    cmds.connectAttr(
        f"{local_mult}.matrixSum",
        f"{decompose}.inputMatrix",
        force=True,
    )

    # ---------------------------------------------------------
    # No bend control
    # ---------------------------------------------------------

    control_transform = _get_control_transform(control)

    if not control_transform:

        cmds.connectAttr(
            f"{decompose}.outputTranslate",
            f"{twist_joint}.translate",
            force=True,
        )

        return

    # ---------------------------------------------------------
    # Bend control translation
    #
    # PRIMARY AXIS:
    #     Keep the existing additive system exactly as before.
    #
    # NON-PRIMARY AXES:
    #     Use the control as a true midpoint:
    #
    #         root -> mid -> end
    # ---------------------------------------------------------

    control_weight = _get_control_weight(weight)

    for axis in "XYZ":

        # -----------------------------------------------------
        # PRIMARY AXIS
        #
        # KEEP EXISTING BEHAVIOR.
        # -----------------------------------------------------

        if axis == primary_axis and not world_midpoint_translation:

            control_mult = cmds.createNode(
                "multiplyDivide",
                name=f"{twist_joint}_control_translate{axis}_mult",
            )
            cmds.setAttr(f"{control_mult}.operation", 1)

            cmds.connectAttr(
                f"{control_transform}.translate{axis}",
                f"{control_mult}.input1X",
                force=True,
            )

            side = get_side(twist_joint)

            cmds.setAttr(
                f"{control_mult}.input2X",
                -control_weight if side == "R" else control_weight ,
            )

            add = cmds.createNode(
                "plusMinusAverage",
                name=f"{twist_joint}_control_translate{axis}_add",
            )
            cmds.setAttr(f"{add}.operation", 1)

            cmds.connectAttr(
                f"{decompose}.outputTranslate{axis}",
                f"{add}.input1D[0]",
                force=True,
            )

            cmds.connectAttr(
                f"{control_mult}.outputX",
                f"{add}.input1D[1]",
                force=True,
            )

            cmds.connectAttr(
                f"{add}.output1D",
                f"{twist_joint}.translate{axis}",
                force=True,
            )

            continue

        # -----------------------------------------------------
        # NON-PRIMARY AXES
        #
        # root -> mid -> end
        # -----------------------------------------------------

        if weight <= 0.5:

            # First half:
            #
            # root -> mid
            #
            # Convert:
            #     0.0 -> 0.5
            #
            # into:
            #     0.0 -> 1.0

            segment_start = start_driver
            segment_end = control_transform

            segment_weight = weight * 2.0

            descriptor = "root_to_mid"

        else:

            # Second half:
            #
            # mid -> end
            #
            # Convert:
            #     0.5 -> 1.0
            #
            # into:
            #     0.0 -> 1.0

            segment_start = control_transform
            segment_end = end_driver

            segment_weight = (weight - 0.5) * 2.0

            descriptor = "mid_to_end"

        # -----------------------------------------------------
        # World-space position blend
        # -----------------------------------------------------

        axis_blend = cmds.createNode(
            "blendMatrix",
            name=(
                f"{twist_joint}_translate{axis}_"
                f"{descriptor}_blendMatrix"
            ),
        )

        cmds.connectAttr(
            f"{segment_start}.worldMatrix[0]",
            f"{axis_blend}.inputMatrix",
            force=True,
        )

        cmds.connectAttr(
            f"{segment_end}.worldMatrix[0]",
            f"{axis_blend}.target[0].targetMatrix",
            force=True,
        )

        cmds.setAttr(
            f"{axis_blend}.target[0].weight",
            segment_weight,
        )

        cmds.setAttr(
            f"{axis_blend}.target[0].translateWeight",
            1.0,
        )

        cmds.setAttr(
            f"{axis_blend}.target[0].rotateWeight",
            0.0,
        )

        cmds.setAttr(
            f"{axis_blend}.target[0].scaleWeight",
            0.0,
        )

        cmds.setAttr(
            f"{axis_blend}.target[0].shearWeight",
            0.0,
        )

        # -----------------------------------------------------
        # Convert world position into twist-parent space
        # -----------------------------------------------------

        axis_local = cmds.createNode(
            "multMatrix",
            name=(
                f"{twist_joint}_translate{axis}_"
                f"{descriptor}_local_multMatrix"
            ),
        )

        cmds.connectAttr(
            f"{axis_blend}.outputMatrix",
            f"{axis_local}.matrixIn[0]",
            force=True,
        )

        cmds.connectAttr(
            f"{parent}.worldInverseMatrix[0]",
            f"{axis_local}.matrixIn[1]",
            force=True,
        )

        axis_decompose = cmds.createNode(
            "decomposeMatrix",
            name=(
                f"{twist_joint}_translate{axis}_"
                f"{descriptor}_decomposeMatrix"
            ),
        )

        cmds.connectAttr(
            f"{axis_local}.matrixSum",
            f"{axis_decompose}.inputMatrix",
            force=True,
        )

        # Only take this non-primary axis.
        cmds.connectAttr(
            f"{axis_decompose}.outputTranslate{axis}",
            f"{twist_joint}.translate{axis}",
            force=True,
        )


# ----------------------------------------------------------------------
# Post-switch hinge offsets
# ----------------------------------------------------------------------


@dataclass(frozen=True)
class SecondaryOffsetDrive:
    """Remap an original switch joint's local rotation to an SDK offset.

    Angles are specified in degrees. The first angle maps to zero; the
    second angle maps to translate_amount in current scene linear units.
    """

    swing_axis: str
    swing_range: tuple[float, float]
    translate_axis: str
    translate_amount: float


def _drive_secondary_offset(
    source: str,
    control,
    settings: SecondaryOffsetDrive,
) -> str:
    """Drive the control SDK, leaving manual control translation additive."""
    from math import radians

    swing_axis = _validate_axis(settings.swing_axis)
    translate_axis = _validate_axis(settings.translate_axis)
    angle_start, angle_end = settings.swing_range
    if angle_start == angle_end:
        raise ValueError("Secondary offset swing_range must have nonzero width.")

    # Maya's implicit unit conversion uses the current scene angle unit
    # when connecting an angular channel to a unitless utility input.
    if cmds.currentUnit(query=True, angle=True).lower().startswith("rad"):
        angle_start = radians(angle_start)
        angle_end = radians(angle_end)

    sdk = control.sdk

    if not sdk:
        ctrl_parent = cmds.listRelatives(
            control.ctrl,
            parent=True,
            fullPath=True,
        )[0]

        sdk = cmds.createNode(
            "transform",
            name=f"{_offset_name(source)}_secondary_auto_sdk",
            parent=ctrl_parent,
        )

        cmds.parent(control.ctrl, sdk, relative=True)

    target = f"{sdk}.translate{translate_axis}"
    if cmds.listConnections(target, source=True, destination=False, plugs=True):
        raise RuntimeError(f"Secondary offset SDK is already driven: {target}")

    name = _offset_name(source)
    remap = cmds.createNode("remapValue", name=f"{name}_secondary_auto_RMV")
    cmds.connectAttr(f"{source}.rotate{swing_axis}", f"{remap}.inputValue")

    # Keep inputMin < inputMax, even for negative/decreasing bend ranges.
    # Reverse the ramp itself so -120 -> 0 and -150 -> 1.
    descending = angle_start > angle_end
    cmds.setAttr(f"{remap}.inputMin", min(angle_start, angle_end))
    cmds.setAttr(f"{remap}.inputMax", max(angle_start, angle_end))
    cmds.setAttr(f"{remap}.outputMin", 0.0)
    cmds.setAttr(f"{remap}.outputMax", 1.0)

    for index, value in enumerate((1.0, 0.0) if descending else (0.0, 1.0)):
        cmds.setAttr(f"{remap}.value[{index}].value_Position", float(index))
        cmds.setAttr(f"{remap}.value[{index}].value_FloatValue", value)
        cmds.setAttr(f"{remap}.value[{index}].value_Interp", 1)

    amount = cmds.createNode("multiplyDivide", name=f"{name}_secondary_auto_MD")
    cmds.setAttr(f"{amount}.operation", 1)
    cmds.connectAttr(f"{remap}.outValue", f"{amount}.input1X")
    cmds.setAttr(f"{amount}.input2X", settings.translate_amount)
    output = f"{amount}.outputX"

    # The SDK is normally zeroed. Preserve a nonzero original SDK value.
    rest = cmds.getAttr(target)
    if abs(rest) > 1e-8:
        add = cmds.createNode("plusMinusAverage", name=f"{name}_secondary_auto_PMA")
        cmds.setAttr(f"{add}.operation", 1)
        cmds.setAttr(f"{add}.input1D[0]", rest)
        cmds.connectAttr(output, f"{add}.input1D[1]")
        output = f"{add}.output1D"

    cmds.connectAttr(output, target)
    return remap


@dataclass
class LimbOffsetSegment:
    start_driver: str
    end_driver: str
    twist_start_reference: str
    twist_end_reference: str


@dataclass
class LimbOffsetData:
    segments: list[LimbOffsetSegment]
    hinge_controls: list[object]
    secondary_controls: list[object]
    bind_drivers: list[str]


def _offset_name(driver: str) -> str:
    return driver.rsplit("|", 1)[-1].removesuffix("_jnt")


def _make_offset_control(
    name: str,
    source: str,
    parent: str,
    primary_axis: str,
    size: float,
    control_shape: str,
    follow_source: bool = True,
):
    """Create a translation-only control at the original switch joint."""
    control = create_control(
        name=name,
        transform=source,
        parent=parent,
        size=size,
        control_shape=control_shape,
        direction=primary_axis.lower(),
    )

    if follow_source:
        cmds.parentConstraint(source, control.top, maintainOffset=True)

    for attribute in ("rotate", "scale"):
        for axis in "XYZ":
            cmds.setAttr(
                f"{control.ctrl}.{attribute}{axis}",
                lock=True,
                keyable=False,
                channelBox=False,
            )

    return control


def _create_hinge_endpoint(
    name: str,
    original: str,
    position_target: str,
    parent: str,
) -> str:
    """Position follows the offset; orientation follows the original pose."""
    endpoint = cmds.createNode("transform", name=name, parent=parent)
    cmds.pointConstraint(position_target, endpoint, maintainOffset=False)
    cmds.orientConstraint(original, endpoint, maintainOffset=False)
    return endpoint


def _create_aim_frame(
    name: str,
    position: str,
    target: str,
    up_reference: str,
    parent: str,
    aim_vector: tuple[float, float, float],
    up_vector: tuple[float, float, float],
) -> str:
    frame = cmds.createNode("transform", name=name, parent=parent)
    cmds.pointConstraint(position, frame, maintainOffset=False)
    cmds.aimConstraint(
        target,
        frame,
        maintainOffset=False,
        aimVector=aim_vector,
        upVector=up_vector,
        worldUpType="objectrotation",
        worldUpObject=up_reference,
        worldUpVector=up_vector,
    )
    return frame


def _create_offset_segment_start(
    original_start: str,
    original_end: str,
    start_position: str,
    end_position: str,
    parent: str,
    primary_axis: str,
) -> str:
    """
    Carry the original switch rotation onto the adjusted segment.

    Compare an unmodified aim frame with the adjusted aim frame. Applying
    only their difference preserves the original animated orientation
    (including its axial twist) when the position offsets are zero.
    """
    name = _offset_name(original_start)
    original_end_point = MPoint(
        *cmds.xform(original_end, query=True, worldSpace=True, translation=True)
    )
    original_local_end = original_end_point * MMatrix(
        cmds.getAttr(f"{original_start}.worldInverseMatrix[0]")
    )

    axis_index = "XYZ".index(primary_axis)
    signed_length = (original_local_end.x, original_local_end.y,
                     original_local_end.z)[axis_index]
    if abs(signed_length) < 1e-8:
        raise ValueError(
            f"{original_start} -> {original_end}: "
            f"no segment length along local {primary_axis}"
        )

    sign = 1.0 if signed_length > 0.0 else -1.0
    aim_vector = tuple(
        sign if axis == primary_axis else 0.0 for axis in "XYZ"
    )
    up_axis = "Y" if primary_axis == "X" else "X"
    up_vector = tuple(1.0 if axis == up_axis else 0.0 for axis in "XYZ")

    base_aim = _create_aim_frame(
        name=f"{name}_offset_base_aim",
        position=original_start,
        target=original_end,
        up_reference=original_start,
        parent=parent,
        aim_vector=aim_vector,
        up_vector=up_vector,
    )
    offset_aim = _create_aim_frame(
        name=f"{name}_offset_adjusted_aim",
        position=start_position,
        target=end_position,
        up_reference=original_start,
        parent=parent,
        aim_vector=aim_vector,
        up_vector=up_vector,
    )

    output = cmds.createNode(
        "transform",
        name=f"{name}_offset_start_driver",
        parent=parent,
    )
    matrix = cmds.createNode("multMatrix", name=f"{name}_offset_aim_MM")

    # Maya row-vector matrix order:
    # original pose -> original aim space -> adjusted aim space -> parent
    for index, plug in enumerate((
        f"{original_start}.worldMatrix[0]",
        f"{base_aim}.worldInverseMatrix[0]",
        f"{offset_aim}.worldMatrix[0]",
        f"{parent}.worldInverseMatrix[0]",
    )):
        cmds.connectAttr(plug, f"{matrix}.matrixIn[{index}]")

    # The newly created output has identity local TRS. Do not connect its
    # own parentInverseMatrix here: use its actual parent's world inverse.
    cmds.connectAttr(f"{matrix}.matrixSum", f"{output}.offsetParentMatrix")
    return output


def create_limb_offset_drivers(
    switch_joints: list[str],
    control_parent: str,
    driver_parent: str,
    rig_size: float = 1.0,
    primary_axis: str = "Y",
    hinge_controls: bool = True,
    secondary_controls: bool = True,
    secondary_visible: bool = False,
    control_shape: str = "round_square",
    secondary_control_shape: str = "round_square",
    visibility_attr: str = "secondary_hinge_offsets",
    secondary_auto_drive: SecondaryOffsetDrive | tuple[str, tuple[float, float], str, float] | None = None,
) -> LimbOffsetData:
    """
    Build post-IK/FK hinge controls for any number of segments.

    Interior joint i:
        previous segment end = primary hinge position
        next segment start   = primary + secondary hinge position

    The secondary control never moves the outgoing segment's end.
    The first and final switch joints are not given hinge controls.
    An optional secondary_auto_drive applies a rotation-to-translation
    remap to each interior secondary control independently.

    Major bind joint ownership:
        an interior bind joint follows the outgoing segment start.
        See the caller for optional separate incoming-side bind joints
        if the skin weights need a true discontinuity.
    """
    primary_axis = _validate_axis(primary_axis)
    if len(switch_joints) < 2:
        raise ValueError("At least two switch joints are required.")

    if len(switch_joints) == 2 or not (hinge_controls or secondary_controls):
        return LimbOffsetData(
            segments=[
                LimbOffsetSegment(a, b, a, b)
                for a, b in zip(switch_joints, switch_joints[1:])
            ],
            hinge_controls=[],
            secondary_controls=[],
            bind_drivers=list(switch_joints),
        )

    if isinstance(secondary_auto_drive, tuple):
        secondary_auto_drive = SecondaryOffsetDrive(*secondary_auto_drive)

    primary_targets = list(switch_joints)
    outgoing_targets = list(switch_joints)
    primary_ctrls = []
    secondary_ctrls = []

    if secondary_controls:
        if not cmds.attributeQuery(
            visibility_attr, node=control_parent, exists=True,
        ):
            cmds.addAttr(
                control_parent,
                longName=visibility_attr,
                attributeType="bool",
                defaultValue=secondary_visible,
                keyable=False,
            )
            cmds.setAttr(
                f"{control_parent}.{visibility_attr}", channelBox=True
            )
        visibility_plug = f"{control_parent}.{visibility_attr}"

    for i, source in enumerate(switch_joints[1:-1], start=1):
        name = _offset_name(source)
        primary = None
        if hinge_controls:
            primary = _make_offset_control(
                name=f"{name}_hinge_offset",
                source=source,
                parent=control_parent,
                primary_axis=primary_axis,
                size=rig_size,
                control_shape=control_shape,
            )
            primary_ctrls.append(primary)
            primary_targets[i] = primary.ctrl
            outgoing_targets[i] = primary.ctrl

        if secondary_controls:
            secondary = _make_offset_control(
                name=f"{name}_secondary_offset",
                source=source,
                parent=primary.ctrl if primary else control_parent,
                primary_axis=primary_axis,
                size=rig_size * 0.65,
                control_shape=secondary_control_shape,
                follow_source=primary is None,
            )
            cmds.connectAttr(visibility_plug, f"{secondary.top}.visibility")

            if secondary_auto_drive is not None:
                _drive_secondary_offset(source, secondary, secondary_auto_drive)

            secondary_ctrls.append(secondary)
            outgoing_targets[i] = secondary.ctrl

    incoming_drivers = list(switch_joints)
    for i, source in enumerate(switch_joints[1:-1], start=1):
        incoming_drivers[i] = _create_hinge_endpoint(
            name=f"{_offset_name(source)}_incoming_driver",
            original=source,
            position_target=primary_targets[i],
            parent=driver_parent,
        )

    segments = []
    for i, (original_start, original_end) in enumerate(
        zip(switch_joints, switch_joints[1:])
    ):
        end_driver = incoming_drivers[i + 1]
        start_driver = _create_offset_segment_start(
            original_start=original_start,
            original_end=original_end,
            start_position=outgoing_targets[i],
            end_position=end_driver,
            parent=driver_parent,
            primary_axis=primary_axis,
        )
        segments.append(LimbOffsetSegment(
            start_driver=start_driver,
            end_driver=end_driver,
            twist_start_reference=original_start,
            twist_end_reference=original_end,
        ))

    return LimbOffsetData(
        segments=segments,
        hinge_controls=primary_ctrls,
        secondary_controls=secondary_ctrls,
        bind_drivers=[segment.start_driver for segment in segments]
        + [switch_joints[-1]],
    )


# ----------------------------------------------------------------------
# Driving
# ----------------------------------------------------------------------

def drive_twist_joints(
    start_driver: str,
    end_driver: str,
    start_joint: str,
    end_joint: str,
    cst_parent: str,
    twist_joints: list[str],
    switch_twist_joints: list[str],
    primary_axis: str = "Y",
    control=None,
    start_at_root: bool = False,
    root_offset: float = 0.1,
    constrain_endpoints: bool = True,
    twist_start_reference: str | None = None,
    twist_end_reference: str | None = None,
):
    """
    Drive a deformation twist segment from a switch-joint segment.

    Automatic behavior:
        - start/end bind joints follow their switch joints
        - twist is distributed by normalized segment position
        - translation/stretch is distributed by normalized position
        - primary-axis compression is clamped

    Optional midpoint control:
        - adds twist rotation
        - adds XYZ translation
        - influence peaks at the center of the segment
        - influence fades toward the start/end
        - primary translation remains constrained inside the segment
    """

    if not twist_joints:
        return

    if len(twist_joints) != len(switch_twist_joints):
        raise ValueError("Twist bind and switch chain counts must match.")

    primary_axis = _validate_axis(
        primary_axis
    )

    # ---------------------------------------------------------
    # Start / end deformation joints
    # ---------------------------------------------------------

    if constrain_endpoints:

        constraint(
            drivers=[start_driver],
            driven=start_joint,
            maintain_offset=True,
            parent=cst_parent,
        )

        constraint(
            drivers=[end_driver],
            driven=end_joint,
            maintain_offset=True,
            parent=cst_parent,
        )

    # ---------------------------------------------------------
    # Capture driver rest translation
    # ---------------------------------------------------------

    end_rest_translate = {
        axis: cmds.getAttr(
            f"{end_driver}.translate{axis}"
        )
        for axis in "XYZ"
    }

    # ---------------------------------------------------------
    # Twist joints
    # ---------------------------------------------------------

    count = len(
        twist_joints
    )

    # Extract twist from the original switch hierarchy, not the offset
    # aim frames, so existing parent-relative root twist is preserved.
    twist_source = _extract_segment_twist(
        start_driver=twist_start_reference or start_driver,
        end_driver=twist_end_reference or end_driver,
        primary_axis=primary_axis,
    )

    root_twist_source = _extract_root_twist(
        start_driver=twist_start_reference or start_driver,
        primary_axis=primary_axis,
    )

    # The new extractor already removes the rest orientation.
    root_rest_twist = 0.0

    control_transform = _get_control_transform(control)

    for i, (twist_joint, switch_twist) in enumerate(
        zip(twist_joints, switch_twist_joints, strict=True)
    ):

        weight = _get_twist_weight(
            index=i,
            count=count,
            start_at_root=start_at_root,
            root_offset=root_offset,
        )

        # -----------------------------------------------------
        # Determine rotation direction
        # -----------------------------------------------------

        root_sign = _get_twist_axis_sign(
            source=start_driver,
            target=switch_twist,
            primary_axis=primary_axis,
        )

        # Correct mirrored end-driver twist.
        side = get_side(twist_start_reference or start_driver)

        segment_sign = -root_sign if side == "R" else root_sign

        control_sign = 1.0

        if control_transform:
            control_sign = _get_twist_axis_sign(
                source=control_transform,
                target=switch_twist,
                primary_axis=primary_axis,
            )

        # -----------------------------------------------------
        # Rotation
        # -----------------------------------------------------

        _drive_twist_rotation(
            end_driver=end_driver,
            twist_joint=switch_twist,
            primary_axis=primary_axis,
            weight=weight,
            control=control,
            twist_source=twist_source,
            root_twist_source=root_twist_source,
            root_rest_twist=root_rest_twist,
            distribution_weight=(
                i / (count - 1) if count > 1 else 0.0
            ),
            segment_sign=segment_sign,
            root_sign=root_sign,
            control_sign=control_sign,
        )
        # -----------------------------------------------------
        # Translation
        # -----------------------------------------------------

        _drive_twist_translation(
            start_driver=start_driver,
            end_driver=end_driver,
            twist_joint=switch_twist,
            primary_axis=primary_axis,
            weight=weight,
            control=control,
            world_midpoint_translation=(
                twist_start_reference is not None
                and twist_start_reference != start_driver
            ),
        )

        # Only switch joints receive procedural connections. The skinned
        # bind joints are followers, avoiding direct rotation/translation
        # networks on the deformation layer.
        cmds.parentConstraint(
            switch_twist,
            twist_joint,
            maintainOffset=False,
            name=f"{twist_joint}_switch_parentConstraint",
        )


# ----------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------

def create_twist(
    start_driver: str,
    end_driver: str,
    start_joint: str,
    end_joint: str,
    cst_parent: str,
    twist_count: int = 2,
    primary_axis: str = "Y",
    invert: bool = False,

    # Optional midpoint control
    mid_control: bool = False,
    control_parent: str | None = None,
    rig_size: float = 1.0,
    control_shape:str = "round_square",
    start_at_root: bool = False,
    root_offset: float = 0.1,
    constrain_endpoints: bool = True,
    twist_start_reference: str | None = None,
    twist_end_reference: str | None = None,

) -> TwistData:
    """
    Create a twist deformation segment.

    Args:
        start_driver:
            Start switch/driver joint.

        end_driver:
            End switch/driver joint.

        start_joint:
            Existing start deformation/bind joint.

        end_joint:
            Existing end deformation/bind joint.

        cst_parent:
            Parent for generated constraint nodes.

        twist_count:
            Number of intermediate twist joints.

        primary_axis:
            Local bone/twist axis.

        invert:
            Existing inversion option.

        mid_control:
            If True, create an additive midpoint twist control.

        control_parent:
            Parent for the optional midpoint control.

        rig_size:
            Size of the optional midpoint control.

        start_at_root:
            If True, position the first twist joint near the segment root.

        root_offset:
            Normalized distance of the first twist joint from the root
            when start_at_root is True (0.1 = 10% of segment length).

    Returns:
        TwistData
    """

    primary_axis = _validate_axis(
        primary_axis
    )

    # ---------------------------------------------------------
    # Twist joints
    # ---------------------------------------------------------

    twist_joints = create_twist_joints(
        start_joint=start_joint,
        end_joint=end_joint,
        twist_count=twist_count,
        primary_axis=primary_axis,
        invert=invert,
        start_at_root=start_at_root,
        root_offset=root_offset,
    )

    # ---------------------------------------------------------
    # Weight split
    # ---------------------------------------------------------

    setup_twist_tag(
        start_joint=start_joint,
        twist_joints=twist_joints,
    )

    # ---------------------------------------------------------
    # Unskinned switch twist chain
    # ---------------------------------------------------------

    switch_twist_joints = create_twist_switch_joints(
        start_driver=start_driver,
        twist_joints=twist_joints,
    )

    # ---------------------------------------------------------
    # Optional midpoint control
    # ---------------------------------------------------------

    control = None

    if mid_control:

        control = create_twist_control(
            start_driver=start_driver,
            end_driver=end_driver,
            primary_axis=primary_axis,
            control_parent=control_parent,
            rig_size=rig_size,
            control_shape=control_shape,
            reference_start_driver=twist_start_reference,
            reference_end_driver=twist_end_reference,
        )

    # ---------------------------------------------------------
    # Drive
    # ---------------------------------------------------------

    drive_twist_joints(
        start_driver=start_driver,
        end_driver=end_driver,
        start_joint=start_joint,
        end_joint=end_joint,
        twist_joints=twist_joints,
        switch_twist_joints=switch_twist_joints,
        primary_axis=primary_axis,
        cst_parent=cst_parent,
        control=control,
        start_at_root=start_at_root,
        root_offset=root_offset,
        constrain_endpoints=constrain_endpoints,
        twist_start_reference=twist_start_reference,
        twist_end_reference=twist_end_reference,
    )

    # ---------------------------------------------------------
    # Info
    # ---------------------------------------------------------

    return TwistData(
        start_driver=start_driver,
        end_driver=end_driver,
        start_joint=start_joint,
        end_joint=end_joint,
        twist_joints=twist_joints,
        switch_twist_joints=switch_twist_joints,
        control=control,
    )


# ----------------------------------------------------------------------
# Swing Driver
# ----------------------------------------------------------------------

def create_swing_driver(
    start_driver: str,
    end_driver: str,
    parent: str,
    primary_axis: str = "Y",
) -> str:
    """
    Create a twist-free swing driver for a joint segment.

    The swing driver:
        - follows start_driver's position
        - aims its primary axis toward end_driver
        - does not inherit axial twist from start_driver
    """

    primary_axis = _validate_axis(
        primary_axis
    )

    descriptor = start_driver.removesuffix(
        "_jnt"
    )

    swing = cmds.createNode(
        "transform",
        name=f"{descriptor}_swing",
        parent=parent,
    )

    # ---------------------------------------------------------
    # Match initial transform
    # ---------------------------------------------------------

    cmds.matchTransform(
        swing,
        start_driver,
        position=True,
        rotation=True,
    )

    # ---------------------------------------------------------
    # Follow segment start
    # ---------------------------------------------------------

    cmds.pointConstraint(
        start_driver,
        swing,
        maintainOffset=True,
    )

    # ---------------------------------------------------------
    # Aim down segment
    # ---------------------------------------------------------

    aim_vectors = {
        "X": (1, 0, 0),
        "Y": (0, 1, 0),
        "Z": (0, 0, 1),
    }

    aim_vector = aim_vectors[
        primary_axis
    ]

    cmds.aimConstraint(
        end_driver,
        swing,
        maintainOffset=True,
        aimVector=aim_vector,
        upVector=(1, 0, 0),
        worldUpType="objectrotation",
        worldUpObject=start_driver,
        worldUpVector=(1, 0, 0),
    )

    return swing