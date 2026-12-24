from Workshop.skin.split import tag_for_weight_split
from Workshop.canon_autorigger.modules.ik import create_IK_spline, build_spline_controls
from dataclasses import dataclass

from Workshop.control.core import Control
from Workshop.transform.constraint import constraint
from Workshop.control import create_control
from Workshop.joint import create_joint
from Workshop.guide.core import read_guide, GuideInfo, create_guide_from_position, align_guides

import maya.cmds as cmds
from .module_shared import module_prep, module_space

from Workshop.canon_autorigger.module_schema import (
    ModuleSetting,
    ModuleRelationship,
    ModuleGuide,
)


@dataclass
class module_info:
    control:list[Control]
    bind_joint:list[str]
    switch_joint:list[str]

class Spline:
    def __init__(
        self,
        guide: GuideInfo,
        part: str = "spline",
        side: str = "M",
        parent: str = "rig",
        control_parent: str | None = None,
        rig_size: float = 1.0,
        joint_parent:str = 'skel',
        control_space:list = [],
        control_color:str = 'MISC',
        control_shape:str = 'circle',
        driver_divisons:int = 3,
        subdivisons:int = 7,
        control_size:float = 1/20

    ):
        self.part: str = part
        self.side: str = side
        self.parent: str = parent
        self.control_parent: str | None = control_parent
        self.rig_size: float = rig_size
        self.guide: GuideInfo = guide
        self.joint_parent = joint_parent
        self.control_space = control_space
        self.control_color = control_color
        self.control_shape = control_shape
        self.driver_divisons = driver_divisons
        self.subdivisons = subdivisons
        self.control_size = control_size

    # -------------------
    # Build steps
    # -------------------

    def build(self):

        #modeule prep work
        prep = module_prep(part=self.part, parent=self.parent, side=self.side, fkik=False, gut=True, split_scale_guts=True)
        self.main_grp = prep.main_grp
        self.control_grp = prep.control_grp
        self.guts = prep.guts
        self.no_scale_guts = prep.non_scale_guts

        sub_guides = []
        switch_joints = []
        bind_joints = []


        percent = 1/self.subdivisons

        for i in range(self.subdivisons):
             
            pos = cmds.pointOnCurve(
                self.guide.name,
                parameter=percent * i,
                position=True,
                turnOnPercentage=True,
            )

            guide = create_guide_from_position(
                guide_name=f'sub{self.part}_{i:02d}_{self.side}',
                pos=pos,
                parent='guides',
            )

            sub_guides.append(guide)

        for i, guide in enumerate(sub_guides):
            if guide == sub_guides[-1]:
                align_guides(guide_01=guide, guide_02=sub_guides[i-1], flip=True, primary_axis='Y')
            else:
                align_guides(guide_01=guide, guide_02=sub_guides[i+1])

        switch_par = self.guts
        bind_par = self.joint_parent

        for guide in sub_guides:
            switch_jnt = create_joint(name=f'switch_{guide.descriptor}', parent=switch_par, transform=guide.name, connect=False)
            bind_jnt = create_joint(name=f'def_{guide.descriptor}', parent=bind_par, transform=switch_jnt, connect=True)
            switch_joints.append(switch_jnt)
            bind_joints.append(bind_jnt)
            switch_par=switch_jnt
            bind_par=bind_jnt

        spline = create_IK_spline(name=f'{self.part}_{self.side}_spline', start_joint=switch_joints[0], end_joint=switch_joints[-1], cv_count=self.driver_divisons, curve_parent=self.no_scale_guts, curve=self.guide.name, duplicate_curve=True, simplify_curve=True)
        cmds.parent(spline.handle, self.guts)
        controls = build_spline_controls(name=f'{self.part}_{self.side}', ik=spline, parent=self.control_grp, guts=self.guts, control_space=self.control_space, control_size=self.rig_size * self.control_size)
        control_list = controls.controls

        tag_for_weight_split(
            influence=bind_joints[0],
            split_influences=bind_joints,
            degree=2,
            periodic=False,
        )

        info = module_info(control=control_list, switch_joint=switch_joints, bind_joint=bind_joints)
        return info
            





        
        """self.arbit_ctrl = create_control(
            name=self.guides[0].descriptor,
            parent=self.control_grp,
            transform=self.guides[0].name,
            size=self.rig_size,
            control_shape=self.control_shape,
            direction="y",
            color_type=self.control_color
        )

        module_space(control=self.arbit_ctrl, space_list=self.control_space)

        #joints

        self.arbit_joint = create_joint(name=f'def_{self.guides[0].descriptor}', transform=self.arbit_ctrl.ctrl, connect=True, parent=self.joint_parent)

        constraint(drivers=[self.arbit_ctrl.ctrl], driven=self.arbit_joint, constraint_type='parent', parent=self.guts)

        arbit_info = module_info(control =self.arbit_ctrl, joint=self.arbit_joint)
        return arbit_info"""