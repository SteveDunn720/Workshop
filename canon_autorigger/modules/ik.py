from dataclasses import dataclass
import maya.cmds as cmds
from Workshop.transform.utils import create_transform, match_location, get_distance_between, get_plane_normal, get_position, convert_to_matrix
from Workshop.control.core import Control, create_control
from Workshop.maya_api.node import MultiplyDivideNode, RemapValueNode, SumNode
from Workshop.transform.constraint import constraint, Constraint

from Workshop.transform.matrix import matrix_constraint
from .module_shared import module_space
from maya.api.OpenMaya import MVector


@dataclass
class SplineCVData:
    cv: str
    cluster: str
    handle: str
    control: Control


@dataclass
class SplineControlData:
    curve: str
    controls: list[Control]
    clusters: list[SplineCVData]
    cluster_grp: str
    control_grp: str


@dataclass
class IK_data:
    start_joint:str
    end_joint:str
    handle:str
    effector:str
    spline_curve:str
    type:str
    pole_vector:str

@dataclass
class AutoPvData:
    top:str
    offset:str
    driver:str
    space_constraint:Constraint
    twist_attr:str


def create_IK_rotate_plane(
    name: str,
    start_joint: str,
    end_joint: str,
    mid_joint: str,
    pole_vector_guide: str,
    auto_pv: bool = False,
    mirror_pv: bool = False,
) -> IK_data:

    # --------------------------------------------------
    # Generate the PV BEFORE creating the IK solver.
    # --------------------------------------------------

    if auto_pv:
        pv = generate_autoPV(
            [start_joint, mid_joint, end_joint],
            f"{name}_PV",
            mirror=mirror_pv,
        )
    else:
        pv = pole_vector_guide

    pv_loc = cmds.spaceLocator(
        name=f"{name}_pv_loc"
    )[0]

    match_location(pv_loc, pv)

    if mirror_pv:
        cmds.setAttr(f"{pv_loc}.scaleX", -1)

    if auto_pv:
        cmds.delete(pv)

    # --------------------------------------------------
    # Create the IK solver.
    # --------------------------------------------------

    ik_handle, effector = cmds.ikHandle(
        name=f"{name}_IK_handle",
        startJoint=start_joint,
        endEffector=end_joint,
        solver="ikRPsolver",
    )

    # --------------------------------------------------
    # Restore the intended bending plane.
    # --------------------------------------------------

    cmds.poleVectorConstraint(
        pv_loc,
        ik_handle,
    )

    return IK_data(
        start_joint=start_joint,
        end_joint=end_joint,
        handle=ik_handle,
        effector=effector,
        spline_curve="",
        type="rotate_plane",
        pole_vector=pv_loc,
    )               

    

def generate_autoPV(
    joints: list[str],
    name: str = "pv_name",
    mirror: bool = False,
    fallback_axis: str = "z",
    distance_multiplier: float = 1.0,
    tolerance: float = .001,
    force_fallback:bool=False,
) -> str:

    p0 = get_position(joints[0])
    p1 = get_position(joints[1])
    p2 = get_position(joints[2])

    upper_dir = p1 - p0
    lower_dir = p2 - p1
    limb_dir = p2 - p0

    first_dist = upper_dir.length()
    second_dist = lower_dir.length()

    if min(first_dist, second_dist, limb_dir.length()) < 1e-8:
        raise ValueError("Cannot calculate PV for a degenerate limb.")

    upper_dir.normalize()
    lower_dir.normalize()
    limb_dir.normalize()

    normal = upper_dir ^ lower_dir

    print(normal.length(), tolerance)

    if normal.length() < tolerance or force_fallback:

        # Straight limb: use the middle joint's local axis.
        axis = fallback_axis.lower().lstrip("-")
        sign = -1.0 if fallback_axis.startswith("-") else 1.0

        axis_indices = {"x": 0, "y": 4, "z": 8}

        if axis not in axis_indices:
            raise ValueError(f"Invalid fallback axis: {fallback_axis}")

        matrix = cmds.xform(
            joints[1],
            query=True,
            worldSpace=True,
            matrix=True,
        )

        index = axis_indices[axis]

        fallback_dir = MVector(
            matrix[index],
            matrix[index + 1],
            matrix[index + 2],
        ) * sign

        fallback_dir.normalize()

        # Project the fallback axis perpendicular to the limb.
        pv_dir = fallback_dir - limb_dir * (
            fallback_dir * limb_dir
        )

        if pv_dir.length() < 1e-8:
            raise ValueError(
                f"Fallback axis {fallback_axis} is parallel "
                "to the limb direction."
            )

        pv_dir.normalize()

    else:

        # Bent limb: use the original geometric calculation.
        normal.normalize()

        pv_dir = limb_dir ^ normal
        pv_dir.normalize()

    # Distance from the middle joint.
    distance = (first_dist + second_dist) * distance_multiplier

    pv_pos = p1 + (pv_dir * distance)

    pv_matrix = convert_to_matrix(
        pos=(pv_pos.x, pv_pos.y, pv_pos.z)
    )

    pv_object = create_transform(
        name=name,
        parent=None,
        transform=pv_matrix,
    )

    if mirror:
        cmds.setAttr(f"{pv_object}.scaleX", -1)

    return pv_object

def auto_pv_space(end_control:Control, pv_control:Control, parent:str, parent_space:str, ignore_end_orient:bool=True, swing_range: tuple[tuple[float, float], tuple[float, float]] = ((-90, 90),(-10, 10),),) -> AutoPvData:
    top = create_transform(name=f'{pv_control.name}_auto_pv_top', parent=parent, transform=end_control.ctrl)
    if ignore_end_orient:
        for axis in ['X', 'Y', 'Z']:
            cmds.setAttr(f'{top}.rotate{axis}')
    cmds.addAttr(pv_control.ctrl, longName='auto_pv_twist_mult', maxValue=1, minValue=0, defaultValue=.5, keyable=True)
    twist_attr=f'{pv_control.ctrl}.auto_pv_twist_mult'

    space_constraint = constraint(drivers=[parent_space], driven=top, parent=parent)

    offset = create_transform(name=f'{pv_control.name}_auto_pv_offset', parent=top, transform=top)
    driver = create_transform(name=f'{pv_control.name}_auto_pv_driver', parent=offset, transform=top)

    for attr in ['translate', ]:
        for axis in ['X', 'Y', 'Z']:
            cmds.connectAttr(f'{end_control.ctrl}.{attr}{axis}', f'{offset}.{attr}{axis}') # probably need a more fool proof set up here, but this works for now
    

    mult = MultiplyDivideNode.create(name=f'{pv_control.name}_auto_pv_mult')
    sum = SumNode.create(name=f'{pv_control.name}_auto_pv_sumY')
    swing_remap = RemapValueNode.create(name=f'{pv_control.name}_auto_pv_swingX')

    swing_remap.input_max.set(swing_range[0][1])
    swing_remap.input_min.set(swing_range[0][0])
    swing_remap.output_max.set(swing_range[1][1])
    swing_remap.output_min.set(swing_range[1][0])
    swing_remap.input_value.connect_from(f'{end_control.ctrl}.rotateX')


    sum.output.connect_to(f"{driver}.translateY")

    mult.input1.x.connect_from(f'{end_control.ctrl}.translateZ')
    mult.input2.x.set(-1)
    mult.output.x.connect_to(sum.input[0])

    #sum.input[1].connect_from(f'{end_control.ctrl}.rotateX')
    sum.input[1].connect_from(swing_remap.output)

    mult.input1.y.connect_from(f'{end_control.ctrl}.translateZ')
    mult.input2.y.set(-.75)
    mult.output.y.connect_to(f"{driver}.translateZ")

    mult.input1.z.connect_from(f'{end_control.ctrl}.rotateY')
    mult.input2.z.connect_from(twist_attr)
    mult.output.z.connect_to(f"{driver}.rotateY")


    info = AutoPvData(top=top, offset=offset, driver=driver, space_constraint=space_constraint, twist_attr=twist_attr)

    return info
    

def create_IK_single_chain(name:str, start_joint:str, end_joint:str,)->IK_data:
    ik_handle, effector = cmds.ikHandle(                                                 #type:ignore
            name=f'{name}_IK_handle',
            startJoint=start_joint,
            endEffector=end_joint,
            solver="ikSCsolver"
        )                            
    
    handle = IK_data(start_joint=start_joint, end_joint=end_joint, handle=ik_handle, effector=effector, spline_curve='', type='single_chain', pole_vector='')       
    
    return handle  


def create_IK_spline(
    name: str,
    start_joint: str,
    end_joint: str,
    curve: str | None = None,
    duplicate_curve: bool = False,
    num_spans: int = 1,
    simplify_curve: bool = False,
    root_on_curve: bool = True,
    curve_parent: str | None = None,
    cv_count: int | None = None,
) -> IK_data:

    # --------------------------------------------------
    # Use an existing curve.
    # --------------------------------------------------

    if curve:
        if not cmds.objExists(curve):
            raise ValueError(f"Curve does not exist: {curve}")

        # Resolve the transform if a curve shape was supplied.
        if cmds.nodeType(curve) == "nurbsCurve":
            curve = cmds.listRelatives(
                curve,
                parent=True,
                fullPath=True,
            )[0]

        if duplicate_curve:
            curve = cmds.duplicate(
                curve,
                name=f"{name}_IK_curve",
                returnRootsOnly=True,
            )[0]

        if cv_count is not None:
            if cv_count < 2:
                raise ValueError("Spline must have at least 2 CVs.")

            degree = min(3, cv_count - 1)
            spans = cv_count - degree

            cmds.rebuildCurve(
                curve,
                constructionHistory=False,
                replaceOriginal=True,
                rebuildType=0,
                endKnots=1,
                keepRange=0,
                keepControlPoints=False,
                keepEndPoints=True,
                keepTangents=False,
                spans=spans,
                degree=degree,
            )
        

        ik_handle, effector = cmds.ikHandle(
            name=f"{name}_IK_handle",
            startJoint=start_joint,
            endEffector=end_joint,
            solver="ikSplineSolver",
            curve=curve,
            createCurve=False,
            parentCurve=False,
            snapCurve=False,
            rootOnCurve=root_on_curve,
        )

        owns_curve = duplicate_curve

    # --------------------------------------------------
    # Generate a curve from the joint chain.
    # --------------------------------------------------

    else:
        ik_handle, effector, curve = cmds.ikHandle(
            name=f"{name}_IK_handle",
            startJoint=start_joint,
            endEffector=end_joint,
            solver="ikSplineSolver",
            createCurve=True,
            parentCurve=False,
            simplifyCurve=simplify_curve,
            numSpans=num_spans,
            rootOnCurve=root_on_curve,
        )

        curve = cmds.rename(
            curve,
            f"{name}_IK_curve",
        )

        owns_curve = True

    # --------------------------------------------------
    # Organize generated nodes.
    # --------------------------------------------------

    if curve_parent and owns_curve:
        curve = cmds.parent(curve, curve_parent)[0]

    # --------------------------------------------------
    # Return IK data.
    # --------------------------------------------------

    return IK_data(
        start_joint=start_joint,
        end_joint=end_joint,
        handle=ik_handle,
        effector=effector,
        spline_curve=curve,
        type="spline",
        pole_vector="",
    )


def build_spline_controls(
    name: str,
    ik: IK_data,
    parent: str,
    guts: str,
    control_space: list,
    control_size: float = 1.0,
    control_shape: str = "sphere",
) -> SplineControlData:

    curve = ik.spline_curve

    if not curve or not cmds.objExists(curve):
        raise ValueError("IK spline curve does not exist.")

    # --------------------------------------------------
    # Create groups.
    # --------------------------------------------------

    cluster_grp = create_transform(
        name=f"{name}_cluster_grp",
        parent=guts,
    )

    control_grp = create_transform(
        name=f"{name}_control_grp",
        parent=parent,
    )

    # --------------------------------------------------
    # Collect curve CVs.
    # --------------------------------------------------

    cvs = cmds.ls(
        f"{curve}.cv[*]",
        flatten=True,
    ) or []

    controls = []
    clusters = []

    # --------------------------------------------------
    # Create a cluster and control for each CV.
    # --------------------------------------------------

    for i, cv in enumerate(cvs):

        cv_name = f"{name}_{i:02d}"

        # Get the actual CV position in world space.
        position = cmds.pointPosition(cv, world=True)

        cluster, handle = cmds.cluster(
            cv,
            name=f"{cv_name}_cluster",
        )

        handle = cmds.parent(
            handle,
            cluster_grp,
        )[0]

        # Create a temporary transform at the CV position.
        temp = create_transform(
            name=f"{cv_name}_temp",
            parent=None,
        )

        cmds.xform(
            temp,
            worldSpace=True,
            translation=position,
        )

        control = create_control(
            name=cv_name,
            parent=control_grp,
            transform=temp,
            size=control_size,
            control_shape=control_shape,
        )

        cmds.delete(temp)

        if control_space:
            module_space(
                control=control,
                space_list=control_space,
            )

        # Preserve the difference between the control
        # matrix and cluster handle matrix.
        constraint(
            drivers=[control.ctrl],
            driven=handle,
            constraint_type="parent",
            maintain_offset=True,
            parent=guts,
        )

        controls.append(control)

        clusters.append(
            SplineCVData(
                cv=cv,
                cluster=cluster,
                handle=handle,
                control=control,
            )
        )

    cmds.setAttr(f"{cluster_grp}.visibility", 0)

    return SplineControlData(
        curve=curve,
        controls=controls,
        clusters=clusters,
        cluster_grp=cluster_grp,
        control_grp=control_grp,
    )