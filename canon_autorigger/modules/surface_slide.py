from Workshop.maya_api.attribute_utils import create_attribute
from Workshop.skin.split import tag_for_weight_split
from Workshop.transform.attachment import create_flexible_attachment, FlexibleAttachment
from dataclasses import dataclass

import maya.cmds as cmds
import maya.api.OpenMaya as om

from Workshop.control.core import Control
from Workshop.transform.constraint import constraint
from Workshop.control import create_control
from Workshop.joint import create_joint
from Workshop.guide.core import read_guide

from .module_shared import module_prep, module_space

from Workshop.canon_autorigger.module_schema import (
    ModuleSetting,
    ModuleRelationship,
    ModuleGuide,
)


@dataclass
class module_info:
    controls:list[Control]
    joints:list[str]
    attach:FlexibleAttachment

class SurfaceSlide:
    def __init__(
        self,
        front_driver:str,
        end_driver:str,
        default_flex:float=.2,
        part: str = "arbit",
        side: str = "M",
        parent: str = "rig",
        control_parent: str | None = None,
        rig_size: float = 1.0,
        control_size:float = 1/30,
        joint_parent:str = 'skel',
        control_color:str = 'MISC',
        control_shape:str = 'sphere'

    ):
        self.part: str = part
        self.side: str = side
        self.parent: str = parent
        self.control_parent: str | None = control_parent
        self.rig_size: float = rig_size
        self.joint_parent = joint_parent
        self.control_color = control_color
        self.control_shape = control_shape
        self.front_driver = front_driver
        self.end_driver = end_driver
        self.default_flex = default_flex
        self.control_size = control_size


    # -------------------
    # Build steps
    # -------------------


    def build(self)->module_info:

        #modeule prep work
        prep = module_prep(part=self.part, parent=self.parent, side=self.side, fkik=False, gut=True, bendy=False)
        self.main_grp = prep.main_grp
        self.control_grp = prep.control_grp
        self.guts = prep.guts

        flex = create_flexible_attachment(front=self.front_driver, rear=self.end_driver, name=self.part, flexibility=self.default_flex, parent=self.guts, weight_split=False)
        
        joints = []
        controls = []


        for joint in flex.joints:
            name = joint.removeprefix("switch_").removesuffix("_jnt")
            ctrl = create_control(
                name=name,
                parent=self.control_grp,
                transform=joint,
                size=self.rig_size * self.control_size,
                control_shape=self.control_shape,
                direction="y",
                color_type=self.control_color
            )

            module_space(control=ctrl, space_list=[joint])

            #joints

            bind_joint = create_joint(name=f'def_{name}', transform=ctrl.ctrl, connect=True, parent=self.joint_parent)
            joints.append(bind_joint)
            controls.append(ctrl)
        
        tag_for_weight_split(
            influence=joints[0],
            split_influences=joints,
            degree=2,
            periodic=False,
        )

        flex_attr = create_attribute(primary_object=self.main_grp, attr_name='flexibility', default=self.default_flex, proxy_objects=[control.ctrl for control in controls],)

        flex.flexibility.connect_from(flex_attr)

        bias_attr = create_attribute(primary_object=self.main_grp, attr_name='bias', default=.5, proxy_objects=[control.ctrl for control in controls], min=0, max=1)

        flex.position_bias.connect_from(bias_attr)
        
        info = module_info(controls=controls, joints=joints, attach=flex)

        return info



