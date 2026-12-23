from dataclasses import dataclass

import maya.cmds as cmds

from Workshop.joint import create_joint
from Workshop.transform.utils import create_transform
from Workshop.maya_api.node import (
    DecomposeMatrixNode,
    MultMatrixNode,
    NearestPointOnCurveNode,
    PointOnCurveNode,
)
from Workshop.skin.split.tag import tag_for_weight_split


@dataclass
class InterpolatedJointData:
    joints: list[str]
    pins: list[str]
    curve: str
    pin_grp: str
    drivers: list[str]
    joint_map: dict[str, str]
    split_lead: str | None


def create_interpolated_joints(
    name: str,
    joints: list[str],
    guide_curve: str,
    joint_parent: str,
    pin_parent: str,
    blend_rotation: bool = True,
    skin_split: bool = False,
    split_lead: str | None = None,
) -> InterpolatedJointData:
    """
    Create joints interpolated halfway between source joints
    and their corresponding closest-point curve pins.

    Args:
        name:
            Name prefix for the interpolation system.

        joints:
            Original source joints, in skin splitting order.

        guide_curve:
            Guide curve to duplicate and pin transforms to.

        joint_parent:
            Parent for the interpolated joints.

        pin_parent:
            Parent for the interpolation setup group.

        blend_rotation:
            True: Blend rotation between the source and pin.
            False: Follow the source joint's rotation entirely.

        skin_split:
            Whether to tag the interpolated joints for weight splitting.

        split_lead:
            Original joint whose interpolated joint should become
            the lead influence. Defaults to the first source joint.
    """

    if not joints:
        raise ValueError("At least one source joint is required.")

    if split_lead is not None and split_lead not in joints:
        raise ValueError("split_lead must be a source joint.")

    # --------------------------------------------------
    # Setup hierarchy
    # --------------------------------------------------

    pin_grp = create_transform(
        name=f"{name}_interpolation_grp",
        parent=pin_parent,
    )

    curve = cmds.duplicate(
        guide_curve,
        name=f"{name}_interpolation_curve",
        returnRootsOnly=True,
    )[0]

    curve = cmds.parent(curve, pin_grp)[0]

    curve_shape = cmds.listRelatives(
        curve,
        shapes=True,
        noIntermediate=True,
        type="nurbsCurve",
        fullPath=True,
    )[0]

    interpolated_joints = []
    pins = []
    drivers = []
    joint_map = {}

    # --------------------------------------------------
    # Build interpolation systems
    # --------------------------------------------------

    for index, source_joint in enumerate(joints):

        descriptor = f"{name}_{index:02d}"

        # --------------------------------------------------
        # Get the closest curve parameter
        # --------------------------------------------------

        near = NearestPointOnCurveNode.create(
            name=f"{descriptor}_NPOC",
        )

        source_dec = DecomposeMatrixNode.create(
            name=f"{descriptor}_source_DCM",
        )

        source_dec.input_matrix.connect_from(
            f"{source_joint}.worldMatrix[0]"
        )

        near.in_position.connect_from(
            source_dec.output_translate
        )

        near.input_curve.connect_from(
            f"{curve_shape}.worldSpace[0]"
        )

        parameter = near.result.parameter.get()

        # We only need the closest parameter at build time.
        cmds.delete(near.name, source_dec.name)

        # --------------------------------------------------
        # Create curve pin
        # --------------------------------------------------

        pin = create_transform(
            name=f"{descriptor}_pin",
            parent=pin_grp,
            transform=source_joint,
        )

        poc = PointOnCurveNode.create(
            name=f"{descriptor}_POC",
        )

        poc.input_curve.connect_from(
            f"{curve_shape}.worldSpace[0]"
        )

        cmds.setAttr(
            f"{poc.name}.turnOnPercentage",
            False,
        )

        poc.parameter.set(parameter)

        # --------------------------------------------------
        # Convert world-space curve position into local space
        # --------------------------------------------------

        pmm = cmds.createNode(
            "pointMatrixMultDL",
            name=f"{descriptor}_pin_PMM",
        )

        poc.position.connect_to(
            f"{pmm}.inPoint"
        )

        cmds.connectAttr(
            f"{pin_grp}.worldInverseMatrix[0]",
            f"{pmm}.inMatrix",
        )

        cmds.connectAttr(
            f"{pmm}.output",
            f"{pin}.translate",
            force=True,
        )

        # --------------------------------------------------
        # Orient pin along curve tangent
        # --------------------------------------------------

        cmds.tangentConstraint(
            curve,
            pin,
            aimVector=(1, 0, 0),
            upVector=(0, 1, 0),
            worldUpType="vector",
            worldUpVector=(0, 1, 0),
            #maintainOffset=False,
        )

        pins.append(pin)

        # --------------------------------------------------
        # Create interpolated joint
        # --------------------------------------------------

        joint = create_joint(
            name=f"def_{descriptor}_interpolate",
            transform=source_joint,
            parent=joint_parent,
            connect=False,
        )

        interpolated_joints.append(joint)
        joint_map[source_joint] = joint

        # --------------------------------------------------
        # Create intermediate driver
        # --------------------------------------------------

        driver = create_transform(
            name=f"{descriptor}_driver",
            transform=source_joint,
            parent=pin_grp,
        )

        drivers.append(driver)

        # --------------------------------------------------
        # Blend source joint and curve pin
        # --------------------------------------------------

        blend = cmds.createNode(
            "blendMatrix",
            name=f"{descriptor}_BM",
        )

        cmds.connectAttr(
            f"{source_joint}.worldMatrix[0]",
            f"{blend}.inputMatrix",
        )

        cmds.connectAttr(
            f"{pin}.worldMatrix[0]",
            f"{blend}.target[0].targetMatrix",
        )

        cmds.setAttr(
            f"{blend}.target[0].weight",
            0.5,
        )

        cmds.setAttr(
            f"{blend}.target[0].translateWeight",
            1.0,
        )

        cmds.setAttr(
            f"{blend}.target[0].rotateWeight",
            float(blend_rotation),
        )

        # Do not blend scale or shear.
        cmds.setAttr(
            f"{blend}.target[0].scaleWeight",
            0.0,
        )

        cmds.setAttr(
            f"{blend}.target[0].shearWeight",
            0.0,
        )

        # --------------------------------------------------
        # Convert blended world matrix into local space
        # --------------------------------------------------

        mult = MultMatrixNode.create(
            name=f"{descriptor}_local_MM",
        )

        mult.matrix_in[0].connect_from(
            f"{blend}.outputMatrix"
        )

        mult.matrix_in[1].connect_from(
            f"{pin_grp}.worldInverseMatrix[0]"
        )

        dec = DecomposeMatrixNode.create(
            name=f"{descriptor}_local_DCM",
        )

        dec.input_matrix.connect_from(
            mult.matrix_sum
        )

        cmds.connectAttr(
            f"{driver}.rotateOrder",
            f"{dec.name}.inputRotateOrder",
        )

        dec.output_translate.connect_to(
            f"{driver}.translate"
        )

        dec.output_rotate.connect_to(
            f"{driver}.rotate"
        )

        # --------------------------------------------------
        # Drive interpolated joint
        # --------------------------------------------------

        # Using an intermediate driver allows Maya to handle
        # the jointOrient when applying the blended rotation.

        cmds.parentConstraint(
            driver,
            joint,
            maintainOffset=False,
        )

    # --------------------------------------------------
    # Skin weight splitting
    # --------------------------------------------------

    lead_joint = None

    if skin_split:

        source_lead = (
            split_lead
            if split_lead is not None
            else joints[0]
        )

        lead_joint = joint_map[source_lead]

        tag_for_weight_split(
            influence=lead_joint,
            split_influences=interpolated_joints,
        )

    return InterpolatedJointData(
        joints=interpolated_joints,
        pins=pins,
        curve=curve,
        pin_grp=pin_grp,
        drivers=drivers,
        joint_map=joint_map,
        split_lead=lead_joint,
    )