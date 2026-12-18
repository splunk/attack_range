from pathlib import Path
from typing import Optional

from dependency_injector import containers, providers

from attack_range.use_cases.build import Build
from attack_range.use_cases.fail_stale_builds import FailStaleBuilds
from attack_range.use_cases.destroy import Destroy
from attack_range.use_cases.stop import Stop
from attack_range.use_cases.get_range import GetRange
from attack_range.use_cases.list_ranges import ListRanges
from attack_range.use_cases.prune_ranges import PruneRanges
from attack_range.use_cases.reprovision import Reprovision
from attack_range.use_cases.share import Share
from attack_range.use_cases.update import Update
from attack_range.use_cases.delete_image import DeleteUploadedImage
from attack_range.use_cases.list_images import ListUploadedImages
from attack_range.use_cases.upload_image import UploadImage
from attack_range_infrastructure.azure_images import AzureCliImageDeleter, AzureCliImageUploader
from attack_range_infrastructure.guests import AnsibleGuestProvisioner
from attack_range_infrastructure.logs import FileLog
from attack_range_infrastructure.processes import DirectoryCommandStopper
from attack_range_infrastructure.services import ContentServiceDeployer
from attack_range_infrastructure.simulations import AtomicSimulations
from attack_range_infrastructure.storage import (
    AttackRangeHome,
    FileCyberRangeRepository,
    FileImageCatalog,
    FileRangeDocuments,
    FileTemplateCatalog,
    YamlRangeStore,
)
from attack_range_infrastructure.terraform import TerraformProvisioner
from cli.operator import CliOperator
from cli.presenter import (
    CliDeleteImagePresenter,
    CliGetPresenter,
    CliImageListPresenter,
    CliListPresenter,
    CliProvisionLog,
    CliProvisionPresenter,
    CliFailStaleBuildsPresenter,
    CliPrunePresenter,
    CliUploadPresenter,
)


def _home(root: Optional[Path]) -> AttackRangeHome:
    """The home folder, created on first use."""
    return AttackRangeHome(root).ensure()


class Container(containers.DeclarativeContainer):
    """Wire the use cases to the home folder, Terraform, and the CLI presenters."""

    config = providers.Configuration()

    home = providers.Singleton(_home, root=config.home)
    repository = providers.Factory(FileCyberRangeRepository, home=home)
    range_store = providers.Singleton(YamlRangeStore, home=home)
    range_documents = providers.Factory(FileRangeDocuments, home=home, repository=repository)
    templates = providers.Factory(FileTemplateCatalog, home=home)
    console_log = providers.Singleton(CliProvisionLog)
    log = providers.Singleton(FileLog, inner=console_log)
    provisioner = providers.Factory(
        TerraformProvisioner,
        home=home,
        terraform_bin=config.terraform_bin,
        log=log,
    )
    operator = providers.Singleton(CliOperator)
    guests = providers.Factory(AnsibleGuestProvisioner, home=home, log=log, operator=operator)
    services = providers.Factory(ContentServiceDeployer, home=home, log=log)
    simulations = providers.Singleton(AtomicSimulations, home=home, log=log)
    output_boundary = providers.Singleton(CliProvisionPresenter)
    list_output_boundary = providers.Singleton(CliListPresenter)

    build_factory = providers.Factory(
        Build,
        output_boundary=output_boundary,
        repository=repository,
        documents=range_documents,
        store=range_store,
        provisioner=provisioner,
        templates=templates,
        guests=guests,
        operator=operator,
        services=services,
    )
    update_factory = providers.Factory(
        Update,
        output_boundary=output_boundary,
        repository=repository,
        documents=range_documents,
        store=range_store,
        provisioner=provisioner,
        guests=guests,
        operator=operator,
        services=services,
    )
    reprovision_factory = providers.Factory(
        Reprovision,
        output_boundary=output_boundary,
        documents=range_documents,
        store=range_store,
        guests=guests,
        operator=operator,
        services=services,
    )
    share_factory = providers.Factory(
        Share,
        output_boundary=output_boundary,
        repository=repository,
        documents=range_documents,
        store=range_store,
        provisioner=provisioner,
        guests=guests,
        operator=operator,
    )
    range_commands = providers.Singleton(DirectoryCommandStopper, home=home)
    destroy_factory = providers.Factory(
        Destroy,
        output_boundary=output_boundary,
        documents=range_documents,
        store=range_store,
        provisioner=provisioner,
        commands=range_commands,
    )
    stop_factory = providers.Factory(
        Stop,
        output_boundary=output_boundary,
        store=range_store,
        commands=range_commands,
    )
    list_factory = providers.Factory(
        ListRanges,
        output_boundary=list_output_boundary,
        store=range_store,
    )
    get_output_boundary = providers.Singleton(CliGetPresenter)
    get_factory = providers.Factory(
        GetRange,
        output_boundary=get_output_boundary,
        documents=range_documents,
        store=range_store,
        guests=guests,
    )
    upload_output_boundary = providers.Singleton(CliUploadPresenter)
    image_catalog = providers.Singleton(FileImageCatalog, home=home)
    image_uploader = providers.Factory(AzureCliImageUploader, log=log)
    upload_factory = providers.Factory(
        UploadImage,
        output_boundary=upload_output_boundary,
        uploader=image_uploader,
        catalog=image_catalog,
    )
    list_images_output_boundary = providers.Singleton(CliImageListPresenter)
    list_images_factory = providers.Factory(
        ListUploadedImages,
        output_boundary=list_images_output_boundary,
        catalog=image_catalog,
    )
    delete_image_output_boundary = providers.Singleton(CliDeleteImagePresenter)
    image_deleter = providers.Factory(AzureCliImageDeleter, log=log)
    delete_image_factory = providers.Factory(
        DeleteUploadedImage,
        output_boundary=delete_image_output_boundary,
        catalog=image_catalog,
        deleter=image_deleter,
    )
    prune_output_boundary = providers.Singleton(CliPrunePresenter)
    prune_factory = providers.Factory(
        PruneRanges,
        output_boundary=prune_output_boundary,
        store=range_store,
        documents=range_documents,
    )
    stale_builds_output_boundary = providers.Singleton(CliFailStaleBuildsPresenter)
    fail_stale_builds_factory = providers.Factory(
        FailStaleBuilds,
        output_boundary=stale_builds_output_boundary,
        store=range_store,
    )
