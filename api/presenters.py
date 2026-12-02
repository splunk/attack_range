"""Presenters that keep a use case result instead of printing it."""

from typing import Any

from attack_range.application.provisioner import ProvisionLog


class Captured:
    """The last value presented to an output boundary."""

    def __init__(self) -> None:
        self.value: Any = None

    def present(self, dto: Any) -> None:
        self.value = dto

    def get_presented_value(self) -> Any:
        return self.value


class CapturingLog(ProvisionLog):
    """Lines a provisioner would have printed."""

    def __init__(self) -> None:
        self.lines: list[str] = []

    def line(self, text: str) -> None:
        self.lines.append(text)
