"""Stop the commands a range build left running."""

import abc
from uuid import UUID


class RangeCommands(abc.ABC):
    """Driven port for processes that belong to one range."""

    @abc.abstractmethod
    def stop(self, range_id: UUID) -> None:
        """Stop terraform, ansible, and ssh started for this range."""


class NullRangeCommands(RangeCommands):
    """Leaves every process running."""

    def stop(self, range_id: UUID) -> None:
        return
