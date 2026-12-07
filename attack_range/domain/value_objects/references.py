"""References between range resources, written as `${<kind>.<name>.<attribute>}` in document values.

- `${server.<name>.publicIp}` and `${server.<name>.privateIp}` are addresses known after the
  infrastructure is built.
- `${service.<name>.<attribute>}` reads an attribute of a managed service, e.g. its `url`.
- `${output.<server>.<key>}` reads a value a server's provisioning published.

Any other `${...}` text is left as written.
"""

import re
from dataclasses import dataclass
from typing import Any, Callable, Literal

ReferenceKind = Literal["server", "service", "output"]

_PATTERN = re.compile(
    r"\$\{(server|service|output)\.([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)\.([A-Za-z_][A-Za-z0-9_]*)\}"
)


@dataclass(frozen=True)
class Reference:
    kind: ReferenceKind
    name: str
    attribute: str

    def __str__(self) -> str:
        return f"${{{self.kind}.{self.name}.{self.attribute}}}"


class UnresolvedReference(ValueError):
    """Raised when a reference has no value yet."""


def find_references(value: Any) -> list[Reference]:
    """Every reference in a string, or in the strings nested in lists and dicts, in order."""
    found: list[Reference] = []
    if isinstance(value, str):
        found.extend(Reference(match[1], match[2], match[3]) for match in _PATTERN.finditer(value))  # type: ignore[arg-type]
    elif isinstance(value, dict):
        for item in value.values():
            found.extend(find_references(item))
    elif isinstance(value, (list, tuple)):
        for item in value:
            found.extend(find_references(item))
    return found


def resolve(value: Any, lookup: Callable[[Reference], Any]) -> Any:
    """Replace every reference with `lookup(reference)`.

    A string that is exactly one reference takes the looked-up value as is, so a number stays
    a number. References inside longer text are replaced with their text form.
    """
    if isinstance(value, str):
        whole = _PATTERN.fullmatch(value)
        if whole is not None:
            return lookup(Reference(whole[1], whole[2], whole[3]))  # type: ignore[arg-type]
        return _PATTERN.sub(lambda match: str(lookup(Reference(match[1], match[2], match[3]))), value)  # type: ignore[arg-type]
    if isinstance(value, dict):
        return {key: resolve(item, lookup) for key, item in value.items()}
    if isinstance(value, list):
        return [resolve(item, lookup) for item in value]
    if isinstance(value, tuple):
        return tuple(resolve(item, lookup) for item in value)
    return value
