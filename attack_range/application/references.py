"""Resolve `${server...}`, `${service...}`, and `${output...}` references from the range outputs.

Terraform publishes `servers.<name>.private_ip|public_ip` and `services.<name>.<attribute>`.
Guest provisioning publishes `provisioning.<server>.<key>`.
"""

import dataclasses
from typing import Any, Callable

from pydantic.alias_generators import to_snake

from attack_range.domain.entities import ManagedService
from attack_range.domain.entities.server import AnsibleStep
from attack_range.domain.value_objects.references import Reference, UnresolvedReference, find_references, resolve

from .cyber_range import CyberRange
from .provisioner import ProvisionerError

PROVISIONING_OUTPUTS = "provisioning"
"""Key of the range outputs that holds each server's published `ar_outputs`."""


def reference_lookup(outputs: dict[str, Any]) -> Callable[[Reference], Any]:
    """Look up references in the outputs of a range. Raises UnresolvedReference when a value is missing."""
    sections = {"server": "servers", "service": "services", "output": PROVISIONING_OUTPUTS}

    def lookup(reference: Reference) -> Any:
        section = outputs.get(sections[reference.kind])
        entry = section.get(reference.name) if isinstance(section, dict) else None
        if not isinstance(entry, dict):
            raise UnresolvedReference(f"{reference} has no value: {reference.kind} '{reference.name}' published nothing")
        key = reference.attribute if reference.kind == "output" else to_snake(reference.attribute)
        value = entry.get(key)
        if value is None or value == "":
            raise UnresolvedReference(f"{reference} has no value")
        return value

    return lookup


def resolve_server_references(cyber_range: CyberRange, outputs: dict[str, Any]) -> CyberRange:
    """Return the range with references in provisioning vars and environment replaced."""
    if not any(
        find_references([step.vars, step.environment])
        for server in cyber_range.servers
        for step in server.spec.provisioning
        if isinstance(step, AnsibleStep)
    ):
        return cyber_range
    lookup = reference_lookup(outputs)
    servers = []
    for server in cyber_range.servers:
        steps = []
        for step in server.spec.provisioning:
            if isinstance(step, AnsibleStep):
                try:
                    step = step.model_copy(update={
                        "vars": resolve(step.vars, lookup),
                        "environment": {key: str(value) for key, value in resolve(step.environment, lookup).items()},
                    })
                except UnresolvedReference as error:
                    raise ProvisionerError(f"server '{server.metadata.name}': {error}") from error
            steps.append(step)
        servers.append(server.model_copy(update={"spec": server.spec.model_copy(update={"provisioning": steps})}))
    return dataclasses.replace(cyber_range, servers=servers)


def render_variables(service: ManagedService, outputs: dict[str, Any]) -> dict[str, Any]:
    """The service's render vars with every reference replaced."""
    if service.spec.render is None:
        return {}
    try:
        return resolve(dict(service.spec.render.vars), reference_lookup(outputs))
    except UnresolvedReference as error:
        raise ProvisionerError(f"managed service '{service.metadata.name}': {error}") from error
