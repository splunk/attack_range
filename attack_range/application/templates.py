"""Template catalog port: the named templates a new range is built from."""

from abc import ABC, abstractmethod
from pathlib import Path


class TemplateNotFound(LookupError):
    """Raised when no template is stored under a name."""


class TemplateError(ValueError):
    """Raised when a template name, file, or document set cannot be used."""


class TemplateCatalog(ABC):
    @abstractmethod
    def directory(self, name: str) -> Path:
        """The folder of the template called `name`.

        Raises TemplateNotFound when there is none, and TemplateError when `name` is not a valid template name.
        """
