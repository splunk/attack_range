"""Pydantic models for the v0.1 lab documents: Network, NetworkBinding, Server, ServerBinding,
ManagedService, and ManagedServiceBinding."""

from typing import Annotated, Any, Union

from pydantic import Field, TypeAdapter

from .managed_service import ManagedService
from .managed_service_binding import ManagedServiceBinding
from .network import Network
from .network_binding import NetworkBinding
from .server import Server
from .server_binding import ServerBinding

DocumentModel = Union[Network, NetworkBinding, Server, ServerBinding, ManagedService, ManagedServiceBinding]

AnyDocument = Annotated[DocumentModel, Field(discriminator="kind")]

_document_adapter: TypeAdapter[AnyDocument] = TypeAdapter(AnyDocument)


def parse_document(data: Any) -> DocumentModel:
    """Validate one parsed YAML document and return the model for its `kind`."""
    return _document_adapter.validate_python(data)


__all__ = [
    "AnyDocument",
    "DocumentModel",
    "ManagedService",
    "ManagedServiceBinding",
    "Network",
    "NetworkBinding",
    "Server",
    "ServerBinding",
    "parse_document",
]
