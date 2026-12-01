from pathlib import Path
from uuid import UUID

import pytest

from attack_range.application.images import ImageCatalogError, ImageUpload, ImageUploadError, PublishedImage
from attack_range.use_cases.upload_image import UploadImage, UploadImageInputDto, storage_account_name
from attack_range_infrastructure.storage import AttackRangeHome, FileImageCatalog
from attack_range.use_cases.delete_image import DeleteUploadedImage, DeleteUploadedImageInputDto
from attack_range_infrastructure.azure_images import (
    AzureCliImageDeleter,
    AzureCliImageUploader,
    _prepare_script,
    _public_ip,
)
from cli.main import main

IDENTITY = UUID("e6fffcb8-0000-4000-8000-000000000001")
IMAGE_ID = (
    "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/"
    "images-e6fffcb8-tester/providers/Microsoft.Compute/images/"
    "cisco-secure-firewall-threat-defense-virtual-7-6-6-115-e6fffcb8-tester"
)


class Presenter:
    def __init__(self) -> None:
        self.presented = None

    def present(self, output_dto) -> None:
        self.presented = output_dto


def vhd(tmp_path: Path, name: str = "Cisco_Secure_Firewall_Threat_Defense_Virtual-7.6.6-115.vhd") -> Path:
    path = tmp_path / name
    path.write_bytes(b"\0" * 512)
    return path


def test_upload_names_follow_the_cloud_schema(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("attack_range.use_cases.upload_image.uuid4", lambda: IDENTITY)
    captured: list[ImageUpload] = []

    class Uploader:
        def upload(self, image: ImageUpload) -> str:
            captured.append(image)
            return IMAGE_ID

    presenter = Presenter()
    UploadImage(presenter, Uploader()).execute(UploadImageInputDto(vhd(tmp_path), "westeurope", "tester"))

    image = captured[0]
    assert image.resource_group == "images-e6fffcb8-tester"
    assert image.storage_account == "imge6fffcb8tester"
    assert image.container == "vhds-e6fffcb8-tester"
    assert image.blob_name == "Cisco_Secure_Firewall_Threat_Defense_Virtual-7.6.6-115.vhd"
    assert image.image_name == "cisco-secure-firewall-threat-defense-virtual-7-6-6-115-e6fffcb8-tester"
    assert image.os_type == "Linux"
    assert image.hyper_v_generation == "V1"
    assert presenter.presented is not None and presenter.presented.image_id == IMAGE_ID


def test_storage_account_name_keeps_the_identity_and_only_letters_and_digits() -> None:
    name = storage_account_name("e6fffcb8", "a-very-long-user-name-that-will-not-fit")

    assert name == "imge6fffcb8averylonguser"
    assert len(name) == 24
    assert name.isalnum()


def test_upload_names_a_compressed_vhd_from_the_uncompressed_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("attack_range.use_cases.upload_image.uuid4", lambda: IDENTITY)
    captured: list[ImageUpload] = []

    class Uploader:
        def upload(self, image: ImageUpload) -> str:
            captured.append(image)
            return IMAGE_ID

    path = tmp_path / "Cisco_Secure_Firewall_Threat_Defense_Virtual-7.6.6-115.vhd.bz2"
    path.write_bytes(b"not a real archive")
    presenter = Presenter()
    UploadImage(presenter, Uploader()).execute(UploadImageInputDto(path, "westeurope", "tester"))

    image = captured[0]
    assert image.blob_name == "Cisco_Secure_Firewall_Threat_Defense_Virtual-7.6.6-115.vhd"
    assert image.image_name == "cisco-secure-firewall-threat-defense-virtual-7-6-6-115-e6fffcb8-tester"
    assert presenter.presented is not None and presenter.presented.success is True


def test_upload_rejects_a_missing_compressed_vhd(tmp_path: Path) -> None:
    presenter = Presenter()

    UploadImage(presenter, lambda image: "").execute(
        UploadImageInputDto(tmp_path / "disk.vhd.bz2", "westeurope", "tester")
    )

    assert presenter.presented is not None
    assert presenter.presented.success is False
    assert "not a file" in (presenter.presented.error or "")


def test_upload_rejects_a_vhd_whose_size_is_not_a_page(tmp_path: Path) -> None:
    path = tmp_path / "disk.vhd"
    path.write_bytes(b"\0" * 100)
    presenter = Presenter()

    UploadImage(presenter, lambda image: "").execute(UploadImageInputDto(path, "westeurope", "tester"))

    assert presenter.presented is not None
    assert presenter.presented.success is False
    assert "512" in (presenter.presented.error or "")


def test_azure_cli_uploads_a_page_blob_and_creates_the_image(tmp_path: Path) -> None:
    calls: list[tuple[list[str], bool]] = []

    def run(args: list[str], stream: bool) -> str:
        calls.append((args, stream))
        if args[1:3] == ["image", "create"]:
            return IMAGE_ID + "\n"
        return ""

    image = ImageUpload(
        vhd=vhd(tmp_path),
        region="westeurope",
        os_type="Linux",
        hyper_v_generation="V1",
        resource_group="images-e6fffcb8-tester",
        storage_account="imge6fffcb8tester",
        container="vhds-e6fffcb8-tester",
        blob_name="disk.vhd",
        image_name="disk-e6fffcb8-tester",
    )

    assert AzureCliImageUploader(run).upload(image) == IMAGE_ID
    commands = [" ".join(args[:4]) for args, _stream in calls]
    assert commands == [
        "az group create --name",
        "az storage account create",
        "az storage container create",
        "az storage blob upload",
        "az image create --resource-group",
    ]
    upload = calls[3][0]
    assert upload[upload.index("--type") + 1] == "page"
    assert upload[upload.index("--auth-mode") + 1] == "key"
    assert calls[3][1] is True
    source = calls[4][0][calls[4][0].index("--source") + 1]
    assert source == "https://imge6fffcb8tester.blob.core.windows.net/vhds-e6fffcb8-tester/disk.vhd"


def test_prepare_script_formats_the_data_disk_without_a_partition() -> None:
    script = _prepare_script()

    assert "mkfs.ext4 -F" in script
    assert "/dev/disk/azure/scsi1/lun0" in script
    assert "lun0-part1" not in script
    assert "parted" not in script
    assert "InstallAzureCLIDeb" in script
    assert "pv" not in script
    assert "azcopy" not in script


def test_vm_create_accepts_current_and_older_public_ip_fields() -> None:
    assert _public_ip('{"publicIps": "203.0.113.10"}') == "203.0.113.10"
    assert _public_ip('{"publicIpAddress": "203.0.113.10"}') == "203.0.113.10"


def test_azure_cli_extracts_a_compressed_vhd_on_a_temporary_vm(tmp_path: Path) -> None:
    calls: list[tuple[list[str], bool]] = []
    image = _compressed_image(tmp_path)

    assert AzureCliImageUploader(_archive_runner(calls), retry_seconds=0).upload(image) == IMAGE_ID

    commands = [args for args, _stream in calls]
    create = next(args for args in commands if args[1:3] == ["vm", "create"])
    assert create[create.index("--data-disk-sizes-gb") + 1] == "1024"
    assert create[create.index("--size") + 1] == "Standard_D2s_v5"
    assert "--assign-identity" not in create
    assert not any(args[1:3] == ["role", "assignment"] for args in commands)
    network = [args for args in commands if len(args) > 1 and args[1] == "network"]
    assert network and all("--yes" not in args for args in network)
    copy = next(args for args in commands if args[0] == "scp")
    assert copy[-1].endswith(":/mnt/vhd/disk.vhd.bz2")
    extract = next(args[-1] for args in commands if args[0] == "ssh" and "bunzip2" in args[-1])
    assert extract.startswith("bunzip2 --stdout ")
    upload = next(args[-1] for args in commands if args[0] == "ssh" and "storage blob upload" in args[-1])
    assert "--type" in upload and "page" in upload
    assert "--auth-mode" in upload and "key" in upload
    assert "secret-key" in upload
    assert "/mnt/vhd/disk.vhd" in upload
    created = next(index for index, args in enumerate(commands) if args[1:3] == ["image", "create"])
    deleted = next(index for index, args in enumerate(commands) if args[1:3] == ["vm", "delete"])
    assert created < deleted
    assert any(args[1:3] == ["disk", "delete"] for args in commands)
    assert any(args[1:3] == ["network", "nic"] for args in commands)
    assert any(args[1:4] == ["network", "vnet", "delete"] for args in commands)


def test_azure_cli_deletes_the_temporary_vm_when_image_create_fails(tmp_path: Path) -> None:
    calls: list[tuple[list[str], bool]] = []
    image = _compressed_image(tmp_path)

    with pytest.raises(ImageUploadError, match="did not return an image id"):
        AzureCliImageUploader(_archive_runner(calls, image_id="not-an-id"), retry_seconds=0).upload(image)

    assert any(args[1:3] == ["vm", "delete"] for args, _stream in calls)


def _compressed_image(tmp_path: Path) -> ImageUpload:
    path = tmp_path / "disk.vhd.bz2"
    path.write_bytes(b"compressed")
    return ImageUpload(
        vhd=path,
        region="westeurope",
        os_type="Linux",
        hyper_v_generation="V1",
        resource_group="images-e6fffcb8-tester",
        storage_account="imge6fffcb8tester",
        container="vhds-e6fffcb8-tester",
        blob_name="disk.vhd",
        image_name="disk-e6fffcb8-tester",
    )


def _archive_runner(calls: list[tuple[list[str], bool]], image_id: str = IMAGE_ID):
    scope = (
        "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/images-e6fffcb8-tester"
    )

    def run(args: list[str], stream: bool) -> str:
        calls.append((args, stream))
        if args[1:3] == ["group", "create"]:
            return scope + "\n"
        if args[1:4] == ["storage", "account", "keys"]:
            return "secret-key\n"
        if args[1:3] == ["vm", "create"]:
            return '{"publicIps": "203.0.113.10"}\n'
        if args[1:3] == ["vm", "show"]:
            query = args[args.index("--query") + 1]
            if "dataDisks" in query:
                return "expand-data-e6fffcb8-tester\n"
            if "networkInterfaces" in query:
                return scope + "/providers/Microsoft.Network/networkInterfaces/expand-nic\n"
        if args[1:3] == ["image", "create"]:
            return image_id + "\n"
        return ""

    return run


def test_azure_cli_reports_a_missing_image_id(tmp_path: Path) -> None:
    image = ImageUpload(
        vhd=vhd(tmp_path),
        region="westeurope",
        os_type="Linux",
        hyper_v_generation="V1",
        resource_group="images-e6fffcb8-tester",
        storage_account="imge6fffcb8tester",
        container="vhds-e6fffcb8-tester",
        blob_name="disk.vhd",
        image_name="disk-e6fffcb8-tester",
    )

    with pytest.raises(ImageUploadError, match="did not return an image id"):
        AzureCliImageUploader(lambda args, stream: "").upload(image)


def test_upload_records_a_successful_image(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, home: AttackRangeHome) -> None:
    monkeypatch.setattr("attack_range.use_cases.upload_image.uuid4", lambda: IDENTITY)

    class Uploader:
        def upload(self, image: ImageUpload) -> str:
            return IMAGE_ID

    presenter = Presenter()
    UploadImage(presenter, Uploader(), FileImageCatalog(home)).execute(
        UploadImageInputDto(vhd(tmp_path), "westeurope", "tester", os_type="Linux", hyper_v_generation="V1")
    )

    stored = FileImageCatalog(home).list()
    assert presenter.presented.success
    assert len(stored) == 1
    assert stored[0] == PublishedImage(
        provider="azure",
        name="cisco-secure-firewall-threat-defense-virtual-7-6-6-115-e6fffcb8-tester",
        image_id=IMAGE_ID,
        resource_group="images-e6fffcb8-tester",
        region="westeurope",
        os_type="Linux",
        generation="V1",
        source="Cisco_Secure_Firewall_Threat_Defense_Virtual-7.6.6-115.vhd",
        uploaded_at=stored[0].uploaded_at,
    )
    assert stored[0].uploaded_at.endswith("Z")


def test_failed_upload_is_not_recorded(tmp_path: Path, home: AttackRangeHome) -> None:
    class Uploader:
        def upload(self, image: ImageUpload) -> str:
            raise ImageUploadError("nope")

    UploadImage(Presenter(), Uploader(), FileImageCatalog(home)).execute(
        UploadImageInputDto(vhd(tmp_path), "westeurope", "tester")
    )

    assert FileImageCatalog(home).list() == []


def test_image_catalog_rejects_invalid_yaml(home: AttackRangeHome) -> None:
    home.images_file.write_text("images: [\n")

    with pytest.raises(ImageCatalogError, match="not valid YAML"):
        FileImageCatalog(home).list()


def test_cli_upload_list_prints_stored_images(home: AttackRangeHome, capsys: pytest.CaptureFixture[str]) -> None:
    FileImageCatalog(home).add(PublishedImage(
        provider="azure",
        name="disk-e6fffcb8-tester",
        image_id=IMAGE_ID,
        resource_group="images-e6fffcb8-tester",
        region="westeurope",
        os_type="Linux",
        generation="V1",
        source="disk.vhd",
        uploaded_at="2026-11-25T10:00:00Z",
    ))

    with pytest.raises(SystemExit) as raised:
        main(["upload", "list"])

    assert raised.value.code == 0
    output = capsys.readouterr().out
    assert "disk-e6fffcb8-tester" in output
    assert "westeurope" in output
    assert IMAGE_ID in output


def test_cli_upload_list_is_empty(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as raised:
        main(["upload", "list"])

    assert raised.value.code == 0
    assert "No uploaded images" in capsys.readouterr().out


def _stored_image(**overrides: str) -> PublishedImage:
    image = PublishedImage(
        provider="azure",
        name="disk-e6fffcb8-tester",
        image_id=IMAGE_ID,
        resource_group="images-e6fffcb8-tester",
        region="westeurope",
        os_type="Linux",
        generation="V1",
        source="disk.vhd",
        uploaded_at="2026-11-25T10:00:00Z",
    )
    return PublishedImage(**{**image.__dict__, **overrides})


def test_delete_removes_the_resource_group_and_the_record(home: AttackRangeHome) -> None:
    catalog = FileImageCatalog(home)
    catalog.add(_stored_image())
    catalog.add(_stored_image(name="other-e6fffcb8-tester", image_id=IMAGE_ID + "-other"))
    deleted: list[PublishedImage] = []

    class Deleter:
        def delete(self, image: PublishedImage) -> None:
            deleted.append(image)

    presenter = Presenter()
    DeleteUploadedImage(presenter, catalog, Deleter()).execute(DeleteUploadedImageInputDto("disk-e6fffcb8-tester"))

    assert presenter.presented.success
    assert deleted == [_stored_image()]
    assert [image.name for image in catalog.list()] == ["other-e6fffcb8-tester"]


def test_delete_accepts_the_image_id(home: AttackRangeHome) -> None:
    catalog = FileImageCatalog(home)
    catalog.add(_stored_image())

    class Deleter:
        def delete(self, image: PublishedImage) -> None:
            return None

    presenter = Presenter()
    DeleteUploadedImage(presenter, catalog, Deleter()).execute(DeleteUploadedImageInputDto(IMAGE_ID))

    assert presenter.presented.success
    assert catalog.list() == []


def test_delete_keeps_the_record_when_azure_fails(home: AttackRangeHome) -> None:
    catalog = FileImageCatalog(home)
    catalog.add(_stored_image())

    class Deleter:
        def delete(self, image: PublishedImage) -> None:
            raise ImageUploadError("azure refused")

    presenter = Presenter()
    DeleteUploadedImage(presenter, catalog, Deleter()).execute(DeleteUploadedImageInputDto("disk-e6fffcb8-tester"))

    assert not presenter.presented.success
    assert "azure refused" in presenter.presented.error
    assert catalog.list() == [_stored_image()]


def test_delete_of_an_unknown_image_does_not_call_azure(home: AttackRangeHome) -> None:
    class Deleter:
        def delete(self, image: PublishedImage) -> None:
            raise AssertionError("deleter should not run")

    presenter = Presenter()
    DeleteUploadedImage(presenter, FileImageCatalog(home), Deleter()).execute(DeleteUploadedImageInputDto("missing"))

    assert not presenter.presented.success
    assert "No uploaded image named missing" in presenter.presented.error


def test_delete_refuses_an_ambiguous_name(home: AttackRangeHome) -> None:
    catalog = FileImageCatalog(home)
    catalog.add(_stored_image())
    catalog.add(_stored_image(image_id=IMAGE_ID + "-other"))

    class Deleter:
        def delete(self, image: PublishedImage) -> None:
            raise AssertionError("deleter should not run")

    presenter = Presenter()
    DeleteUploadedImage(presenter, catalog, Deleter()).execute(DeleteUploadedImageInputDto("disk-e6fffcb8-tester"))

    assert not presenter.presented.success
    assert "matches 2 images" in presenter.presented.error
    assert len(catalog.list()) == 2


def test_azure_delete_removes_the_upload_resource_group() -> None:
    commands: list[list[str]] = []

    def run(args: list[str], stream: bool) -> str:
        commands.append(args)
        return ""

    AzureCliImageDeleter(run).delete(_stored_image())

    assert commands == [["az", "group", "delete", "--name", "images-e6fffcb8-tester", "--yes"]]


def test_azure_delete_treats_a_missing_group_as_gone() -> None:
    def run(args: list[str], stream: bool) -> str:
        raise ImageUploadError("(ResourceGroupNotFound) Resource group 'images-e6fffcb8-tester' could not be found.")

    AzureCliImageDeleter(run).delete(_stored_image())


def test_azure_delete_refuses_a_group_that_upload_did_not_create() -> None:
    def run(args: list[str], stream: bool) -> str:
        raise AssertionError("az should not run")

    with pytest.raises(ImageUploadError, match="not an upload resource group"):
        AzureCliImageDeleter(run).delete(_stored_image(resource_group="production"))


def test_cli_upload_delete_removes_the_stored_image(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], home: AttackRangeHome
) -> None:
    FileImageCatalog(home).add(_stored_image())
    deleted: list[str] = []

    def delete(self, image: PublishedImage) -> None:
        deleted.append(image.resource_group)

    monkeypatch.setattr("attack_range_infrastructure.azure_images.AzureCliImageDeleter.delete", delete)

    with pytest.raises(SystemExit) as raised:
        main(["upload", "delete", "disk-e6fffcb8-tester", "--yes"])

    assert raised.value.code == 0
    assert deleted == ["images-e6fffcb8-tester"]
    assert IMAGE_ID in capsys.readouterr().out
    assert FileImageCatalog(home).list() == []


def test_cli_upload_delete_needs_yes_outside_a_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)

    with pytest.raises(SystemExit) as raised:
        main(["upload", "delete", "disk-e6fffcb8-tester"])

    assert raised.value.code == 2


def test_cli_upload_azure_prints_the_image_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], home_root: Path
) -> None:
    monkeypatch.setattr("attack_range.use_cases.upload_image.uuid4", lambda: IDENTITY)

    def upload(self, image: ImageUpload) -> str:
        return IMAGE_ID

    monkeypatch.setattr("attack_range_infrastructure.azure_images.AzureCliImageUploader.upload", upload)
    path = vhd(tmp_path)

    with pytest.raises(SystemExit) as raised:
        main(["upload", "azure", str(path), "--region", "westeurope"])

    assert raised.value.code == 0
    output = capsys.readouterr().out
    assert IMAGE_ID in output
    assert "images-e6fffcb8-tester" in output
    assert IMAGE_ID in (home_root / "images.yaml").read_text()
