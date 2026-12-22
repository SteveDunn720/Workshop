from .ankle_cor import Ankle_Cor
from .arbit import Arbit
from .arch import Arch
from .biped_limb import Biped_Limb
from .brow import Brow
from .chain import Chain
from .cheek import Cheek
from .chest_cor import Chest_Cor
from .clav import Clav
from .creature_mouth import CreatureMouth
from .ear import Ear
from .elbow_cor import Elbow_Cor
from .eye import Eye
from .face import Face
from .foot import Foot
from .hand import Hand
from .head import Head
from .hip import Hip
from .hip_cor import Hip_Cor
from .jaw import Jaw
from .knee_cor import Knee_Cor
from .look import Look
from .matrix_spline import MatrixSpline
from .metacarpal import Metacarpal
from .mouth import Mouth
from .neck import Neck
from .nl_fold import NL_Fold
from .nose import Nose
from .quadruped_leg import Quadruped_Leg
from .root import Root
from .spine import Spine
from .spline import Spline
from .surface_slide import SurfaceSlide
from .tail import Tail
from .tongue import Tongue
from .wrist_cor import Wrist_Cor


__all__ = [
    "Ankle_Cor",
    "Arbit",
    "Arch",
    "Biped_Limb",
    "Brow",
    "Chain",
    "Cheek",
    "Chest_Cor",
    "Clav",
    "CreatureMouth",
    "Ear",
    "Elbow_Cor",
    "Eye",
    "Face",
    "Foot",
    "Hand",
    "Head",
    "Hip",
    "Hip_Cor",
    "Jaw",
    "Knee_Cor",
    "Look",
    "MatrixSpline",
    "Metacarpal",
    "Mouth",
    "Neck",
    "NL_Fold",
    "Nose",
    "Quadruped_Leg",
    "Root",
    "Spine",
    "Spline",
    "SurfaceSlide",
    "Tail",
    "Tongue",
    "Wrist_Cor",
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