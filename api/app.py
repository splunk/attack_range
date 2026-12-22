"""Attack Range HTTP API. The OpenAPI document and Elements UI are under `/openapi`."""

import os
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from flask_openapi3 import APIBlueprint, Info, OpenAPI, Tag

from api.auth import authenticate
from api.cors import apply_cors
from api.models import (
    BuildAccepted,
    BuildBody,
    ChunkQuery,
    DestroyAccepted,
    DeleteImageAccepted,
    DeleteImageQuery,
    DestroyQuery,
    ErrorResponse,
    FileFingerprintBody,
    ImageListResponse,
    ImageLogPath,
    InitBody,
    InitResponse,
    LoginBody,
    LoginResponse,
    ListRangesQuery,
    ListRangesResponse,
    LogChunkResponse,
    LogListResponse,
    LogQuery,
    ProvisionResponse,
    RangeDetail,
    RangeLogPath,
    RangePath,
    ShareBody,
    AtomicIndexView,
    AtomicsPath,
    AtomicsQuery,
    AtomicTechniqueView,
    SimulationBody,
    SimulationListResponse,
    SimulationPath,
    SimulationView,
    SplunkExportBody,
    SplunkExportResponse,
    StagedUploadPath,
    StagedUploadResponse,
    TemplateBody,
    TemplateDetail,
    TemplateListResponse,
    TemplatePath,
    TemplateSummary,
    TerraformQuery,
    ProvisionBody,
    UpdateAccepted,
    UpdateAddBody,
    UpdateChangeBody,
    UnshareBody,
    UpdateRemoveBody,
    UploadAccepted,
    UploadBody,
)
from api.service import (
    ApiError,
    build,
    continue_range,
    delete_image,
    destroy,
    discard_staged,
    stop,
    get_range,
    initialize,
    list_image_logs,
    list_images,
    list_range_logs,
    login,
    read_image_log,
    read_range_log,
    list_ranges,
    create_template,
    get_template,
    list_templates,
    share,
    simulate,
    export_splunk_events,
    atomic_technique,
    atomic_index,
    list_simulations,
    get_simulation,
    staged_chunk,
    staged_status,
    start_staged,
    unshare,
    reprovision,
    update_add,
    update_change,
    update_remove,
    upload_image,
)

SECURITY = [{"apiKey": []}]

_RANGES = Tag(name="ranges", description="Create, inspect, change, and remove ranges")
_TEMPLATES = Tag(name="templates", description="Named range configurations that a build can use")
_IMAGES = Tag(name="images", description="Azure managed images uploaded from this machine")
_CONFIG = Tag(name="config", description="The user name, password, and API key stored for this machine")
_USER = Tag(name="user", description="Sign in with the stored user name and password")


def create_app() -> OpenAPI:
    """Build the API. Every command requires the `X-API-Key` header. The OpenAPI document does not."""
    info = Info(
        title="Attack Range API",
        version=_version(),
        description=(
            "The attack-range commands over HTTP. "
            "Send the API key from `attack-range init` in the `X-API-Key` header. "
            "A path in a request is a file on the machine running this API. "
            "The Elements UI is at `/openapi/elements`."
        ),
    )
    app = OpenAPI(
        __name__,
        info=info,
        security_schemes={
            "apiKey": {
                "type": "apiKey",
                "in": "header",
                "name": "X-API-Key",
                "description": "API key stored in ~/.attack_range/config.yaml by attack-range init.",
            }
        },
    )
    app.before_request(authenticate)
    app.after_request(apply_cors)
    app.register_error_handler(ApiError, _api_error)
    app.register_api(_routes())
    app.register_api(_user_routes())
    return app


def main() -> None:
    """Serve the API. `ATTACK_RANGE_API_HOST` defaults to 127.0.0.1 and `ATTACK_RANGE_API_PORT` to 8000."""
    host = os.environ.get("ATTACK_RANGE_API_HOST", "127.0.0.1")
    port = int(os.environ.get("ATTACK_RANGE_API_PORT", "8000"))
    create_app().run(host=host, port=port)


def _user_routes() -> APIBlueprint:
    """Login stays off the API key. The caller does not have the key yet."""
    api = APIBlueprint("user", __name__)

    @api.post("/user/login", summary="Log in", tags=[_USER],
              responses={"200": LoginResponse, "401": ErrorResponse})
    def login_user(body: LoginBody):
        """Check the stored user name and password and return the API key.

        This call does not use the `X-API-Key` header. Send the returned key on later requests.
        """
        return login(body.user, body.password)

    return api


def _routes() -> APIBlueprint:
    api = APIBlueprint("commands", __name__, abp_security=SECURITY, abp_responses={"401": ErrorResponse})

    @api.post("/init", summary="Replace credentials", tags=[_CONFIG],
              responses={"200": InitResponse, "400": ErrorResponse, "409": ErrorResponse})
    def init_config(body: InitBody):
        """Replace the stored user name, password, and API key.

        Refused while any range is built. The response contains the new key, and the previous key stops working.
        """
        return initialize(body.user_name, body.password)

    @api.post("/templates", summary="Create a template", tags=[_TEMPLATES],
              responses={"200": TemplateSummary, "400": ErrorResponse, "409": ErrorResponse})
    def store_template(body: TemplateBody):
        """Save a named range template.

        The name must be new. Documents use the same fields as the YAML range config. Send them parsed
        as `documents`, or as file text in `document_files`.
        Pass the name as `template` when building a range.
        """
        return create_template(
            body.name,
            body.documents,
            body.files,
            body.document_files,
            body.title,
            body.description,
            body.references,
        )

    @api.get("/templates", summary="List templates", tags=[_TEMPLATES],
             responses={"200": TemplateListResponse})
    def list_stored_templates():
        """List the templates shipped with attack-range and the templates saved on this machine."""
        return list_templates()

    @api.get("/templates/<path:name>", summary="Get a template", tags=[_TEMPLATES],
             responses={"200": TemplateDetail, "404": ErrorResponse})
    def get_stored_template(path: TemplatePath):
        """Return one template, including its documents.

        A shipped template can be requested as `provider/name`, for example `aws/ar_aws_splunk_minimal`.
        A unique template name is enough on its own.
        """
        return get_template(path.name)

    @api.post("/ranges", summary="Build a range", tags=[_RANGES],
              responses={"202": BuildAccepted, "400": ProvisionResponse, "404": ErrorResponse})
    def build_range(body: BuildBody):
        """Register a new range and start creating its infrastructure.

        A range is always built from a template: a shipped one, or one saved with `POST /templates`.
        The response is returned when the range is `building`.
        Poll `GET /ranges/{range_id}` for `wait_for_vpn`, `built`, or `build_failed`.
        """
        return build(body.template, body.local_state, body.sets, body.name)

    @api.post("/ranges/<range_id>/continue", summary="Continue a build",
              tags=[_RANGES],
              responses={"202": BuildAccepted, "400": ErrorResponse, "404": ErrorResponse, "409": ErrorResponse})
    def continue_registered_range(path: RangePath, query: TerraformQuery):
        """Resume a range that is waiting for its WireGuard tunnel.

        Enable the client configuration from `GET /ranges/{range_id}` first.
        The range returns to `building`. Poll that same GET for `built` or `build_failed`.
        """
        return continue_range(path.range_id, query.terraform)

    @api.get("/ranges", summary="List ranges", tags=[_RANGES],
             responses={"200": ListRangesResponse})
    def list_registered_ranges(query: ListRangesQuery):
        """List the ranges on this machine and the state of each one.

        Destroyed ranges are left out unless `all` is true.
        """
        return list_ranges(query.all)

    @api.get("/ranges/<range_id>", summary="Get a range", tags=[_RANGES],
             responses={"200": RangeDetail, "404": ErrorResponse})
    def get_registered_range(path: RangePath):
        """Return one range, including its network, servers, and state history.

        While the range is `wait_for_vpn`, the response includes the WireGuard client configuration.
        """
        return get_range(path.range_id)

    @api.get("/ranges/<range_id>/logs", summary="List range logs", tags=[_RANGES],
             responses={"200": LogListResponse, "404": ErrorResponse})
    def list_logs_of_range(path: RangePath):
        """List the logs of build, continue, update, and destroy for one range, newest first.

        The files are in `~/.attack_range/ranges/{range_id}/logs/`. A range removed after destroy has no logs.
        """
        return list_range_logs(path.range_id)

    @api.get("/ranges/<range_id>/logs/<log_id>", summary="Read a range log", tags=[_RANGES],
             responses={"200": LogChunkResponse, "404": ErrorResponse})
    def read_log_of_range(path: RangeLogPath, query: LogQuery):
        """Return log text from `offset`.

        To follow a running command, request again with the returned `offset` until `finished` is true.
        """
        return read_range_log(path.range_id, path.log_id, query.offset)

    @api.post("/ranges/<range_id>/add", summary="Add documents", tags=[_RANGES],
              responses={"202": UpdateAccepted, "200": ProvisionResponse, "400": ProvisionResponse, "404": ProvisionResponse})
    def add_documents(path: RangePath, body: UpdateAddBody):
        """Add range documents, or replace documents that are already in the range, and start applying them.

        The response is `202` when the range is `building`.
        Poll `GET /ranges/{range_id}` for `built` or `build_failed`.
        A range whose documents did not change returns `200` immediately.
        """
        location = Path(body.location) if body.location is not None else None
        return update_add(path.range_id, location, body.terraform, body.sets, body.documents)

    @api.post("/ranges/<range_id>/change", summary="Change documents",
              tags=[_RANGES],
              responses={"202": UpdateAccepted, "200": ProvisionResponse, "400": ProvisionResponse, "404": ProvisionResponse})
    def change_documents(path: RangePath, body: UpdateChangeBody):
        """Start applying edits to documents that already belong to the range.

        Every document in the file or directory must already be part of the range.
        `sets` replace fields on those documents. With `sets` and no `location`, they edit the
        documents stored for the range, for example `ar.spec.perimeter={sources: [198.51.100.4/32]}`.
        The response is `202` when the range is `building`.
        Poll `GET /ranges/{range_id}` for `built` or `build_failed`.
        """
        location = Path(body.location) if body.location is not None else None
        return update_change(path.range_id, location, body.terraform, body.sets, body.documents)

    @api.post("/ranges/<range_id>/remove", summary="Remove documents", tags=[_RANGES],
              responses={"202": UpdateAccepted, "200": ProvisionResponse, "400": ProvisionResponse, "404": ProvisionResponse})
    def remove_documents(path: RangePath, body: UpdateRemoveBody):
        """Delete the named config files from the range and start applying the result.

        The response is `202` when the range is `building`.
        Poll `GET /ranges/{range_id}` for `built` or `build_failed`.
        """
        return update_remove(path.range_id, body.files, body.terraform)

    @api.post("/ranges/<range_id>/share", summary="Share a range", tags=[_RANGES],
              responses={"202": UpdateAccepted, "400": ProvisionResponse, "404": ProvisionResponse})
    def share_range(path: RangePath, body: ShareBody):
        """Give someone their own WireGuard configuration for a built AWS, Azure, or GCP range.

        When the perimeter does not admit `source` yet, it is added, the same as a perimeter change.
        `0.0.0.0` opens the perimeter to every address.
        The response is `202` while the range is `building`. Poll `GET /ranges/{range_id}` for `built`.
        The configuration is then in that range's `shares`.
        """
        return share(path.range_id, body.name, body.source, body.terraform)

    @api.post("/ranges/<range_id>/unshare", summary="Revoke a share", tags=[_RANGES],
              responses={"202": UpdateAccepted, "400": ProvisionResponse, "404": ProvisionResponse})
    def unshare_range(path: RangePath, body: UnshareBody):
        """Remove someone's WireGuard peer and delete its keys on the gateway.

        When the share added its source to the perimeter and no other share uses it, the source is removed
        unless `keep_source` is true. The response is `202` while the range is `building`.
        """
        return unshare(path.range_id, body.name, body.keep_source, body.terraform)

    @api.post("/ranges/<range_id>/provision", summary="Provision servers again", tags=[_RANGES],
              responses={"202": UpdateAccepted, "400": ProvisionResponse, "404": ProvisionResponse, "409": ErrorResponse})
    def provision_servers(path: RangePath, body: ProvisionBody):
        """Run the Ansible roles of the named servers again. Documents and infrastructure stay as they are.

        The range must be `built` or `build_failed`, and on AWS, Azure, and GCP the WireGuard tunnel must be up.
        The response is `202` while the range is `building`. Poll `GET /ranges/{range_id}` for `built` or
        `build_failed`. Its `provisioning` shows how each server and role ended.
        """
        return reprovision(path.range_id, body.servers)

    @api.post("/ranges/<range_id>/simulations", summary="Run an adversary simulation", tags=[_RANGES],
              responses={"202": SimulationView, "400": ErrorResponse, "404": ErrorResponse, "409": ErrorResponse})
    def start_simulation(path: RangePath, body: SimulationBody):
        """Run Atomic Red Team on one server of a built range.

        Send a MITRE ATT&CK `technique` and the `guids` of the atomic tests to run, as `GET /atomics/{technique}`
        lists them. Without `guids` every atomic test runs. `repository` and `branch` choose where the atomics
        come from, and `input_args` are passed to `Invoke-AtomicTest -InputArgs`.
        The atomic test itself stops after 5 minutes. The range is `simulation` while any of its simulations
        runs, then returns to `built` or `build_failed`, as it was before.
        The response is `202` with the simulation `running`. Poll `GET /ranges/{range_id}/simulations/{simulation_id}`
        for `succeeded` or `failed` and the results, or follow `log_id`.
        On AWS, Azure, and GCP the WireGuard tunnel must be up.
        """
        return simulate(
            path.range_id, body.server, body.technique, body.guids, body.repository, body.branch, body.input_args
        )

    @api.post("/ranges/<range_id>/splunk/export", summary="Export raw events from Splunk", tags=[_RANGES],
              responses={"200": SplunkExportResponse, "400": ErrorResponse, "404": ErrorResponse,
                         "409": ErrorResponse, "502": ErrorResponse})
    def export_splunk(path: RangePath, body: SplunkExportBody):
        """Run a search on the Splunk server of a built range and return the `_raw` value of each event.

        The search runs on the Splunk management API (port 8089) with the credentials of the server's
        Splunk service. It runs synchronously and stops after `max_results` events.
        On AWS, Azure, and GCP the WireGuard tunnel must be up.
        """
        return export_splunk_events(
            path.range_id, body.search, body.earliest_time, body.latest_time, body.max_results, body.server
        )

    @api.get("/atomics", summary="List techniques with atomic tests", tags=[_RANGES],
             responses={"200": AtomicIndexView, "400": ErrorResponse, "404": ErrorResponse, "502": ErrorResponse})
    def list_atomic_techniques(query: AtomicsQuery):
        """Every technique that has atomic tests, grouped by tactic, with each test's name, guid, executor, and platforms.

        Read from the CSV index of `repository` and `branch` on GitHub, by default redcanaryco/atomic-red-team on master.
        """
        return atomic_index(query.repository, query.branch)

    @api.get("/atomics/<technique>", summary="Get the atomic tests of a technique", tags=[_RANGES],
             responses={"200": AtomicTechniqueView, "400": ErrorResponse, "404": ErrorResponse, "502": ErrorResponse})
    def get_atomic_technique(path: AtomicsPath, query: AtomicsQuery):
        """Return a technique's description from MITRE ATT&CK and its atomic tests.

        They are read from `repository` and `branch` on GitHub, by default redcanaryco/atomic-red-team on master.
        `404` when the repository has no atomics for the technique, `502` when GitHub cannot be reached.
        """
        return atomic_technique(path.technique, query.repository, query.branch)

    @api.get("/ranges/<range_id>/simulations", summary="List adversary simulations", tags=[_RANGES],
             responses={"200": SimulationListResponse, "404": ErrorResponse})
    def list_range_simulations(path: RangePath):
        """List the Atomic Red Team runs of a range, newest first.

        Each result leaves out its output. `GET /ranges/{range_id}/simulations/{simulation_id}` returns it.
        """
        return list_simulations(path.range_id)

    @api.get("/ranges/<range_id>/simulations/<simulation_id>", summary="Get an adversary simulation", tags=[_RANGES],
             responses={"200": SimulationView, "404": ErrorResponse})
    def get_range_simulation(path: SimulationPath):
        """Return one Atomic Red Team run with the output of each technique or atomic test."""
        return get_simulation(path.range_id, path.simulation_id)

    @api.post("/ranges/<range_id>/stop", summary="Stop a running command", tags=[_RANGES],
              responses={"200": ProvisionResponse, "400": ProvisionResponse, "404": ProvisionResponse})
    def stop_range(path: RangePath):
        """Stop the build, update, share, or destroy that is running for a range.

        A range that is `building` or `wait_for_vpn` becomes `build_failed`, and a range that is
        `destroying` becomes `destroy_failed`, with the error `stopped`. The running terraform,
        ansible, and ssh processes are stopped, and the command starts no retry or next step.
        The infrastructure created so far is kept: apply the documents again with an update, or destroy
        the range.
        """
        return stop(path.range_id)

    @api.post("/ranges/<range_id>/destroy", summary="Destroy a range", tags=[_RANGES],
              responses={"202": DestroyAccepted, "400": ProvisionResponse, "404": ProvisionResponse})
    def destroy_range(path: RangePath, query: DestroyQuery):
        """Start removing a range's infrastructure.

        The response is returned when the range is `destroying`.
        Poll `GET /ranges/{range_id}` for `destroy_failed`.
        A successful destroy deletes the range, and that GET then returns 404.
        Set `force` to true to destroy a range that is still `building`, or to restart a destroy
        of a range that is stuck in `destroying`.
        """
        return destroy(path.range_id, query.terraform, query.force)

    @api.get("/images", summary="List images", tags=[_IMAGES],
             responses={"200": ImageListResponse, "400": ImageListResponse})
    def list_uploaded_images():
        """List the Azure managed images uploaded from this machine."""
        return list_images()

    @api.post("/images", summary="Upload an image", tags=[_IMAGES],
              responses={"202": UploadAccepted, "400": ErrorResponse})
    def upload_azure_image(body: UploadBody):
        """Start uploading a VHD and creating an Azure managed image from it.

        Follow `GET /images/logs/{log_id}` until `finished` is true, then list the images.
        """
        return upload_image(Path(body.vhd), body.region, body.os_type, body.generation)

    @api.post("/images/uploads", summary="Start sending a file", tags=[_IMAGES],
              responses={"200": StagedUploadResponse, "400": ErrorResponse, "507": ErrorResponse})
    def start_staged_upload(body: FileFingerprintBody):
        """Reserve space for a VHD sent from the browser. An unfinished upload of the same file resumes.

        Send the bytes with `PUT /images/uploads/{upload_id}?offset=N` in chunks of at most 64 MiB.
        When `complete` is true, send `path` to `POST /images`.
        """
        return start_staged(body.name, body.size, body.head_sha256, body.tail_sha256)

    @api.get("/images/uploads/<upload_id>", summary="Get a file upload", tags=[_IMAGES],
             responses={"200": StagedUploadResponse, "404": ErrorResponse})
    def get_staged_upload(path: StagedUploadPath):
        """Return how many bytes of the file have been received."""
        return staged_status(path.upload_id)

    @api.put("/images/uploads/<upload_id>", summary="Send part of a file", tags=[_IMAGES],
             responses={"200": StagedUploadResponse, "400": ErrorResponse, "404": ErrorResponse, "409": ErrorResponse})
    def put_staged_chunk(path: StagedUploadPath, query: ChunkQuery):
        """Append the raw request body at `offset`, which must equal the bytes received so far."""
        return staged_chunk(path.upload_id, query.offset)

    @api.delete("/images/uploads/<upload_id>", summary="Discard a file upload", tags=[_IMAGES],
                responses={"204": None, "404": ErrorResponse})
    def delete_staged_upload(path: StagedUploadPath):
        """Delete a received file and its folder."""
        return discard_staged(path.upload_id)

    @api.delete("/images", summary="Delete an image", tags=[_IMAGES],
                responses={"202": DeleteImageAccepted, "400": ErrorResponse, "404": ErrorResponse})
    def delete_uploaded_image(query: DeleteImageQuery):
        """Start deleting an uploaded image and the Azure resource group created for it.

        Follow `GET /images/logs/{log_id}` until `finished` is true.
        """
        return delete_image(query.image)

    @api.get("/images/logs", summary="List image logs", tags=[_IMAGES],
             responses={"200": LogListResponse})
    def list_logs_of_images():
        """List the logs of image uploads and deletes, newest first. The files are in `~/.attack_range/logs/images/`."""
        return list_image_logs()

    @api.get("/images/logs/<log_id>", summary="Read an image log", tags=[_IMAGES],
             responses={"200": LogChunkResponse, "404": ErrorResponse})
    def read_log_of_images(path: ImageLogPath, query: LogQuery):
        """Return log text from `offset`. Request again with the returned `offset` until `finished` is true."""
        return read_image_log(path.log_id, query.offset)

    return api


def _api_error(error: ApiError):
    return {"error": str(error)}, error.status


def _version() -> str:
    try:
        return version("attack-range")
    except PackageNotFoundError:
        return "3.1.2"
