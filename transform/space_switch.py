"""Editable parent-constraint space switches for Workshop."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import maya.cmds as cmds

from Workshop.control.core import Control
from Workshop.maya_api.node import ConditionNode
from Workshop.transform.constraint import ParentConstraint, constraint


def _transform(node: str) -> str:
    matches = cmds.ls(node, long=True, type="transform") or []
    if len(matches) != 1:
        raise ValueError(f"Expected one transform for {node!r}; found {matches}.")
    return matches[0]

def _constraint_driver_name(node: str) -> str:
    """Return the shortest unique Maya name for a constraint driver."""
    node = _transform(node)
    return cmds.ls(node, long=False)[0]


def _label(parent: str, label: str | None) -> str:
    value = label if label is not None else parent.rsplit("|", 1)[-1].replace(":", "_")
    if not value.strip() or any(char in value for char in ":="):
        raise ValueError(f"Invalid enum label: {value!r}")
    return value


@dataclass
class SpaceOption:
    parent: str
    label: str
    condition: str


@dataclass
class SpaceSwitch:
    target_transform: str
    target_control: str
    attribute_name: str
    constraint: ParentConstraint
    _options: list[SpaceOption] = field(default_factory=list, repr=False)

    @property
    def attribute(self) -> str:
        return f"{self.target_control}.{self.attribute_name}"

    @property
    def parents(self) -> list[str]:
        return [option.parent for option in self._options]

    @property
    def labels(self) -> list[str]:
        return [option.label for option in self._options]

    @property
    def active_space(self) -> str:
        return self.parents[cmds.getAttr(self.attribute)]

    def _index(self, parent: str) -> int:
        return self.parents.index(_transform(parent))

    def _weight(self, parent: str) -> str:
        """Resolve the constraint weight regardless of DAG path spelling."""

        parent = _transform(parent)

        for driver, plug in self.constraint.weights.items():
            if _transform(driver) == parent:
                return plug

        raise ValueError(
            f"No constraint weight for {parent!r}"
        )

    def _create_option(self, parent: str, label: str, index: int) -> SpaceOption:
        name = self.target_transform.rsplit("|", 1)[-1]
        condition = ConditionNode.create(name=f"{name}_space_{index:02d}_COND")
        condition.operation.set(0)
        condition.first_term.connect_from(self.attribute)
        condition.second_term.set(index)
        condition.color_if_true.r.set(1)
        condition.color_if_false.r.set(0)
        condition.out_color.r.connect_to(self._weight(parent))
        return SpaceOption(parent, label, condition.name)

    def _sync_enum(self) -> None:
        cmds.addAttr(self.attribute, edit=True, enumName=":".join(self.labels))

    def set_space(self, parent: str) -> None:
        """Select a space; does not compensate for a pose change."""
        cmds.setAttr(self.attribute, self._index(parent))

    def add_parent(
        self,
        parent: str,
        label: str | None = None,
        maintain_offset: bool = True,
    ) -> None:
        """Append an option without changing existing enum indices."""

        parent = _transform(parent)
        label = _label(parent, label)

        if parent in self.parents or label in self.labels:
            raise ValueError(
                f"Duplicate parent or label: {parent!r}, {label!r}"
            )

        _validate_parent(self.target_transform, parent)

        cmds.parentConstraint(
            parent,
            self.target_transform,
            maintainOffset=maintain_offset,
            weight=0.0,
        )

        self.constraint.refresh()

        self._options.append(
            self._create_option(
                parent,
                label,
                len(self._options),
            )
        )

        self._sync_enum()

    def remove_parent(self, parent: str, fallback: str | None = None) -> None:
        """Remove an option from an unanimated, undriven enum."""
        index = self._index(parent)
        if len(self._options) == 1:
            raise ValueError("Cannot remove the last space.")
        if cmds.listConnections(self.attribute, source=True, destination=False) or cmds.keyframe(self.attribute, query=True, keyframeCount=True):
            raise RuntimeError("Cannot reindex an animated or driven space enum.")
        if not cmds.getAttr(self.attribute, settable=True):
            raise RuntimeError("Space enum is not editable.")
        active = self.active_space
        removed = self._options[index]
        remaining = [p for p in self.parents if p != removed.parent]
        if fallback is not None:
            fallback = _transform(fallback)
            if fallback not in remaining:
                raise ValueError("Fallback must be a remaining space.")
        if active == removed.parent:
            active = fallback or remaining[0]
            self.set_space(active)
        cmds.delete(removed.condition)
        # The existing wrapper expects Maya's queried target spelling.
        driver = next(d for d in self.constraint.weights if _transform(d) == removed.parent)
        self.constraint.remove_driver(driver)
        self._options.pop(index)
        self._sync_enum()
        for i, option in enumerate(self._options):
            cmds.setAttr(f"{option.condition}.secondTerm", i)
        self.set_space(active)


def _validate_parent(target: str, parent: str) -> None:
    if parent == target or parent.startswith(target + "|"):
        raise ValueError("A space cannot be the driven transform or its descendant.")


def create_space_switch(
    target_transform: str,
    parents: Sequence[str],
    target_control: Control | str,
    attribute_name: str = "space",
    *,
    labels: Sequence[str] | None = None,
    default_space: int = 0,
    maintain_offset: bool = True,
) -> SpaceSwitch:
    """Create an editable, one-hot parent space switch."""
    target = _transform(target_transform)
    control = _transform(target_control if isinstance(target_control, str) else target_control.ctrl)
    if isinstance(parents, str) or not parents:
        raise ValueError("Provide a nonempty sequence of parent transforms.")
    parents = [_transform(parent) for parent in parents]
    if len(set(parents)) != len(parents):
        raise ValueError("Duplicate parent transforms.")
    for parent in parents:
        _validate_parent(target, parent)
    if labels is not None and (isinstance(labels, str) or len(labels) != len(parents)):
        raise ValueError("Provide one label per parent.")
    names = [_label(parent, labels[i] if labels is not None else None) for i, parent in enumerate(parents)]
    if len(set(names)) != len(names):
        raise ValueError("Space labels must be unique.")
    if not 0 <= default_space < len(parents):
        raise ValueError("Default space index is out of range.")
    if cmds.attributeQuery(attribute_name, node=control, exists=True):
        raise ValueError(f"Attribute already exists: {control}.{attribute_name}")
    cmds.addAttr(control, longName=attribute_name, attributeType="enum", enumName=":".join(names), defaultValue=default_space, keyable=True)
    result = constraint(
        drivers=parents,
        driven=target,
        constraint_type="parent",
        name=f"{target.rsplit('|', 1)[-1]}_spaceSwitch_PC",
        maintain_offset=maintain_offset,
    )
    if not isinstance(result, ParentConstraint):
        raise TypeError("Expected a ParentConstraint wrapper.")
    switch = SpaceSwitch(target, control, attribute_name, result)
    for i, (parent, label) in enumerate(zip(parents, names, strict=True)):
        switch._options.append(switch._create_option(parent, label, i))
    return switch
