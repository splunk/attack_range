import argparse
import sys
from pathlib import Path
from typing import get_args
from uuid import UUID

from attack_range.application.overrides import DeployOverrides, FieldOverride, OverrideError, parse_field_override
from attack_range.domain.entities.common import Provider
from attack_range.use_cases.share import ShareError, parse_source
from cli.actions.get import get_action
from cli.actions.init import init_action
from cli.actions.list import list_action
from attack_range.application.images import PublishedImage
from cli.actions.upload import upload_azure_action, upload_delete_action, upload_list_action
from cli.actions.provision import (
    build_action,
    destroy_action,
    provision_action,
    share_action,
    stop_action,
    unshare_action,
    update_action,
    update_change_action,
    update_remove_action,
)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="attack-range",
        description="Build cyber ranges from YAML templates. Ranges are kept in ~/.attack_range "
        "(or $ATTACK_RANGE_HOME).",
    )
    actions = parser.add_subparsers(dest="action", required=True)

    build = actions.add_parser("build", help="Register a template as a new cyber range and create it")
    _template_arguments(build)
    _override_arguments(build)
    build.add_argument(
        "--name",
        help="Name stored for this range. Optional. Without it, the template network name is used. "
        "Cloud resources keep the network name",
    )
    build.add_argument(
        "--local-state",
        action="store_true",
        help="Keep Terraform state in the range folder instead of S3, Azure Blob Storage, or Cloud Storage",
    )

    update = actions.add_parser("update", help="Add, change, or remove config in a cyber range")
    update_commands = update.add_subparsers(dest="update_action", required=True)
    add = update_commands.add_parser("add", help="Merge new or changed documents and apply them")
    add.add_argument("range_id", type=UUID, metavar="RANGE_ID", help="Id of the range, as shown by list")
    add.add_argument(
        "location",
        type=Path,
        metavar="PATH",
        help="A .yaml file, or a directory of them, to merge into the range",
    )
    _override_arguments(add)
    _terraform_argument(add)
    change = update_commands.add_parser(
        "change", help="Apply a modified file or folder of existing documents, or --set fields in place"
    )
    change.add_argument("range_id", type=UUID, metavar="RANGE_ID", help="Id of the range, as shown by list")
    change.add_argument(
        "location",
        type=Path,
        nargs="?",
        metavar="PATH",
        help="A modified .yaml file, or a directory of them, already in the range. "
        "Optional with --set, which then edits the documents stored for the range",
    )
    _override_arguments(change)
    _terraform_argument(change)
    remove = update_commands.add_parser("remove", help="Remove config files and apply the result")
    remove.add_argument("range_id", type=UUID, metavar="RANGE_ID", help="Id of the range, as shown by list")
    remove.add_argument(
        "files",
        type=_config_files,
        metavar="FILES",
        help="Comma-separated config file names, as shown by get",
    )
    _terraform_argument(remove)

    share = actions.add_parser(
        "share",
        help="Give someone their own WireGuard configuration for a built range, "
        "and open the perimeter to their address when it does not admit it yet",
    )
    share.add_argument("range_id", type=UUID, metavar="RANGE_ID", help="Id of the range, as shown by list")
    share.add_argument(
        "name", metavar="NAME", help="Who the range is shared with, such as alice. Lowercase letters, digits, and hyphens"
    )
    share_source = share.add_mutually_exclusive_group(required=True)
    share_source.add_argument(
        "--source",
        type=_source,
        metavar="IP",
        help="Public address or prefix they connect from, such as 198.51.100.4 or 198.51.100.0/24. "
        "0.0.0.0 means anywhere",
    )
    share_source.add_argument(
        "--anywhere",
        action="store_const",
        const=parse_source("0.0.0.0/0"),
        dest="source",
        help="Open the perimeter to every address (0.0.0.0/0)",
    )
    _terraform_argument(share)

    unshare = actions.add_parser("unshare", help="Revoke a share and delete its WireGuard keys on the gateway")
    unshare.add_argument("range_id", type=UUID, metavar="RANGE_ID", help="Id of the range, as shown by list")
    unshare.add_argument("name", metavar="NAME", help="Share to revoke, as shown by get")
    unshare.add_argument(
        "--keep-source",
        action="store_true",
        help="Leave the perimeter as it is, even when the share opened it for this address",
    )
    _terraform_argument(unshare)

    provision = actions.add_parser(
        "provision",
        help="Run the Ansible roles of chosen servers again, without changing the infrastructure",
    )
    provision.add_argument("range_id", type=UUID, metavar="RANGE_ID", help="Id of the range, as shown by list")
    provision.add_argument(
        "servers", nargs="+", metavar="SERVER", help="Servers to provision, as shown by get"
    )

    stop = actions.add_parser(
        "stop",
        help="Stop a running build, update, share, or destroy and keep the infrastructure it created so far",
    )
    stop.add_argument("range_id", type=UUID, metavar="RANGE_ID", help="Id of the range, as shown by list")

    destroy = actions.add_parser("destroy", help="Remove all infrastructure of a cyber range")
    destroy.add_argument("range_id", type=UUID, metavar="RANGE_ID", help="Id of the range, as shown by list")
    destroy.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="Destroy without asking for confirmation",
    )
    destroy.add_argument(
        "--force",
        action="store_true",
        help="Destroy a range that is still building or destroying, and stop its terraform, ansible, and ssh processes",
    )
    _terraform_argument(destroy)

    list_parser = actions.add_parser("list", help="Show the cyber ranges and their state")
    list_parser.add_argument("--all", action="store_true", help="Include destroyed ranges")

    get = actions.add_parser("get", help="Show one cyber range")
    get.add_argument("range_id", type=UUID, metavar="RANGE_ID", help="Id of the range, as shown by list")

    actions.add_parser(
        "init",
        help="Set or replace the stored user name and password, and print a new API key. Refused while a range is built",
    )

    upload = actions.add_parser("upload", help="Publish a local disk image to a cloud provider")
    upload_commands = upload.add_subparsers(dest="upload_action", required=True)
    upload_commands.add_parser("list", help="Show images uploaded from this machine")
    delete = upload_commands.add_parser("delete", help="Delete an uploaded image and its Azure resource group")
    delete.add_argument("image", metavar="IMAGE", help="Image name or id, as shown by upload list")
    delete.add_argument("--yes", action="store_true", help="Delete without asking")
    azure = upload_commands.add_parser("azure", help="Upload a VHD and create a managed image")
    azure.add_argument("vhd", type=Path, metavar="VHD", help="Path to a .vhd or .vhd.bz2 file")
    azure.add_argument("--region", required=True, help="Azure region for the image, for example westeurope")
    azure.add_argument("--os-type", choices=("Linux", "Windows"), default="Linux", help="Operating system of the VHD")
    azure.add_argument(
        "--generation",
        choices=("V1", "V2"),
        default="V1",
        help="Hyper-V generation of the VHD",
    )

    args = parser.parse_args(argv)
    if args.action == "build":
        sys.exit(build_action(args.location, args.provider, args.local_state, _overrides(args), args.name))
    if args.action == "update" and args.update_action == "add":
        sys.exit(update_action(args.range_id, args.location, args.terraform, _overrides(args)))
    if args.action == "update" and args.update_action == "change":
        if args.location is None and not args.set:
            parser.error("update change needs PATH or --set")
        sys.exit(update_change_action(args.range_id, args.location, args.terraform, _overrides(args)))
    if args.action == "update":
        sys.exit(update_remove_action(args.range_id, args.files, args.terraform))
    if args.action == "share":
        sys.exit(share_action(args.range_id, args.name, args.source, args.terraform))
    if args.action == "unshare":
        sys.exit(unshare_action(args.range_id, args.name, args.keep_source, args.terraform))
    if args.action == "provision":
        sys.exit(provision_action(args.range_id, tuple(dict.fromkeys(args.servers))))
    if args.action == "stop":
        sys.exit(stop_action(args.range_id))
    if args.action == "destroy":
        if not args.yes and not sys.stdin.isatty():
            parser.error("destroy needs --yes when it does not run in a terminal")
        sys.exit(destroy_action(
            args.range_id, args.terraform, None if args.yes else _confirm_destroy, args.force
        ))
    if args.action == "get":
        sys.exit(get_action(args.range_id))
    if args.action == "init":
        sys.exit(init_action())
    if args.action == "upload" and args.upload_action == "list":
        sys.exit(upload_list_action())
    if args.action == "upload" and args.upload_action == "delete":
        if not args.yes and not sys.stdin.isatty():
            parser.error("upload delete needs --yes when it does not run in a terminal")
        sys.exit(upload_delete_action(args.image, None if args.yes else _confirm_delete))
    if args.action == "upload":
        sys.exit(upload_azure_action(args.vhd, args.region, args.os_type, args.generation))
    sys.exit(list_action(args.all))


def _template_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "location",
        type=Path,
        metavar="PATH",
        help="A cyber range .yaml file, or a directory of them",
    )
    parser.add_argument(
        "--provider",
        choices=get_args(Provider),
        help="Provider whose bindings to use. Required when the documents bind more than one",
    )


def _override_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--set",
        action="append",
        type=_set,
        metavar="NAME.PATH=VALUE",
        help="Replace a document field. NAME is the document name, or * for every document of this "
        "provider that has the field. PATH is the field, such as spec.location or spec.azure.imageId. "
        "VALUE is YAML, so a list is written [198.51.100.4/32, 203.0.113.8/32]",
    )


def _overrides(args: argparse.Namespace) -> DeployOverrides:
    return DeployOverrides(sets=tuple(args.set or ()))


def _set(value: str) -> FieldOverride:
    try:
        return parse_field_override(value)
    except OverrideError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def _source(value: str):
    try:
        return parse_source(value)
    except ShareError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def _config_files(value: str) -> tuple[str, ...]:
    names = tuple(part.strip() for part in value.split(","))
    if not names or any(not name for name in names):
        raise argparse.ArgumentTypeError("expected a comma-separated list of config file names")
    return names


def _terraform_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--terraform",
        default="terraform",
        help="Terraform binary (default: terraform)",
    )


def _confirm_delete(image: PublishedImage) -> bool:
    answer = input(
        f"Delete {image.name} and resource group {image.resource_group}? Type 'yes' to continue: "
    )
    return answer.strip() == "yes"


def _confirm_destroy(description: str) -> bool:
    answer = input(f"Destroy all infrastructure of {description}? Type 'yes' to continue: ")
    if answer.strip() == "yes":
        return True
    print("Destroy cancelled.", file=sys.stderr)
    return False
