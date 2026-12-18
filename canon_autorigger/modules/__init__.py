
from . import root 
from . import biped_limb 
from . import hip 
from . import foot 
from . import spine 
from . import clav 
from . import hand 
from . import chain 
from . import metacarpal 
from . import neck 
from . import head 
from . import face
from . import jaw
from . import mouth
from . import nose
from . import arch
from . import tongue
from . import nl_fold
from . import brow
from . import cheek
from . import ear
from . import arbit 
from . import hip_cor 
from . import knee_cor 
from . import ankle_cor
from . import elbow_cor
from . import wrist_cor
from . import chest_cor
from . import matrix_spline
from . import eye
from . import look
from . import quadruped_leg
from . import creature_mouth
from . import surface_slide
from . import spline

from .root import Root
from .biped_limb import Biped_Limb
from .hip import Hip
from .foot import Foot
from .spine import Spine
from .clav import Clav
from .hand import Hand
from .chain import Chain
from .metacarpal import Metacarpal
from .neck import Neck
from .head import Head
from .face import Face
from .jaw import Jaw
from .mouth import Mouth
from .nose import Nose
from .arch import Arch
from .tongue import Tongue
from .nl_fold import NL_Fold
from .brow import Brow
from .cheek import Cheek
from .ear import Ear
from .arbit import Arbit
from .hip_cor import Hip_Cor
from .knee_cor import Knee_Cor
from .ankle_cor import Ankle_Cor
from .elbow_cor import Elbow_Cor
from .wrist_cor import Wrist_Cor
from .chest_cor import Chest_Cor
from .matrix_spline import MatrixSpline
from .eye import Eye
from .look import Look
from .quadruped_leg import Quadruped_Leg
from . creature_mouth import CreatureMouth
from . surface_slide import SurfaceSlide
from . spline import Spline




__all__ = [
"root", #rig_root
"Root", #rig_root class
"biped_limb",
"Biped_Limb",
"hip",
"Hip",
"foot",
"Foot",
"spine",
"Spine",
"clav",
"Clav",
"hand",
"Hand",
"chain",
"Chain",
"metacarpal",
"Metacarpal",
"neck",
"Neck",
"head",
"Head",
"face",
"Face",
"jaw",
"Jaw",
"mouth",
"Mouth",
"nose",
"Nose",
"arch",
"Arch",
"tongue",
"Tongue",
"nl_fold",
"NL_Fold",
"brow",
"Brow",
"cheek",
"Cheek",
"ear",
"Ear",
"arbit",
"Arbit",
"hip_cor",
"Hip_Cor",
"knee_cor",
"Knee_Cor",
"ankle_cor",
"Ankle_Cor",
"elbow_cor",
"Elbow_Cor",
"wrist_cor",
"Wrist_Cor",
"chest_cor",
"Chest_Cor",
"matrix_spline",
"MatrixSpline",
"eye",
"Eye",
"look",
"Look",
"quadruped_leg",
"Quadruped_Leg",
"creature_mouth",
"CreatureMouth",
"surface_slide",
"SurfaceSlide",
"spline",
"Spline",
]

MODULE_CLASSES = [
    Root,
    Biped_Limb,
    Hip,
    Foot,
    Spine,
    Clav,
    Hand,
    Chain,
    Metacarpal,
    Neck,
    Head,
    Face,
    Jaw,
    Mouth,
    Nose,
    Arch,
    Tongue,
    NL_Fold,
    Brow,
    Cheek,
    Ear,
    Eye,
    Arbit,
    MatrixSpline,
    Look,
]


MODULE_REGISTRY = {
    cls.MODULE_NAME: cls
    for cls in MODULE_CLASSES
    if hasattr(cls, "MODULE_NAME")
}


def get_module_class(module: str):
    try:
        return MODULE_REGISTRY[module]
    except KeyError:
        raise ValueError(
            f"Unknown rig module: {module}"
        )