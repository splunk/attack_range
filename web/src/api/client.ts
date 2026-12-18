import { clearSession, readSession } from "@/auth/storage";
import type { FileFingerprint } from "@/lib/fingerprint";
import type {
  BuildAccepted,
  StagedUpload,
  BuildBody,
  DeleteImageAccepted,
  DestroyAccepted,
  ImageListResponse,
  InitResponse,
  ListRangesResponse,
  LogChunk,
  LogListResponse,
  LoginResponse,
  ProvisionResult,
  RangeDetail,
  AtomicIndexView,
  AtomicTechniqueView,
  SimulationBody,
  SimulationListResponse,
  SimulationView,
  SplunkExportBody,
  SplunkExportResult,
  UpdateAccepted,
  TemplateDetail,
  TemplateListResponse,
  UploadAccepted,
  UploadBody,
} from "@/api/types";

const API_BASE = (import.meta.env.VITE_API_BASE || "/api").replace(/\/$/, "");

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

let onUnauthorized = () => {};

export function setUnauthorizedHandler(handler: () => void) {
  onUnauthorized = handler;
}

type Result<T> = {
  ok: boolean;
  status: number;
  data: T | null;
  message: string;
};

async function request<T>(path: string, init?: RequestInit): Promise<Result<T>> {
  const headers = new Headers(init?.headers);
  const key = readSession().apiKey;
  if (key) headers.set("X-API-Key", key);
  if (init?.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, { ...init, headers });
  } catch {
    return { ok: false, status: 0, data: null, message: "Cannot reach the Attack Range API." };
  }

  const text = await response.text();
  let data: T | null = null;
  let message = response.statusText || "Request failed.";
  if (text) {
    try {
      const parsed = JSON.parse(text) as T;
      data = parsed;
      if (isRecord(parsed) && typeof parsed.error === "string" && parsed.error) {
        message = parsed.error;
      }
    } catch {
      message = readableError(response.status, text, path);
    }
  }

  if (response.status === 401 && !path.startsWith("/user/login")) {
    clearSession();
    onUnauthorized();
  }

  return { ok: response.ok, status: response.status, data, message };
}

async function ok<T>(path: string, init?: RequestInit): Promise<T> {
  const result = await request<T>(path, init);
  if (!result.ok || result.data === null) {
    throw new ApiError(result.message, result.status);
  }
  return result.data;
}

function query(params: Record<string, string | boolean | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === "") continue;
    search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

/** A short message for a response that is not JSON, such as a server's HTML error page. */
function readableError(status: number, text: string, path: string): string {
  if (/^\s*</.test(text)) {
    const endpoint = path.split("?")[0];
    if (status === 404) {
      return `The API has no ${endpoint} endpoint. It may be running older code: restart attack-range-api.`;
    }
    const title = /<title>([^<]*)<\/title>/i.exec(text)?.[1]?.trim();
    return title ? `The API answered ${status}: ${title}.` : `The API answered ${status}.`;
  }
  return text.slice(0, 300);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isProvision(value: unknown): value is ProvisionResult {
  return isRecord(value) && typeof value.success === "boolean";
}

export function login(user: string, password: string): Promise<LoginResponse> {
  return ok<LoginResponse>("/user/login", {
    method: "POST",
    body: JSON.stringify({ user, password }),
  });
}

export function initialize(userName: string, password: string): Promise<InitResponse> {
  return ok<InitResponse>("/init", {
    method: "POST",
    body: JSON.stringify({ user_name: userName, password }),
  });
}

export function listTemplates(): Promise<TemplateListResponse> {
  return ok<TemplateListResponse>("/templates");
}

export function getTemplate(name: string): Promise<TemplateDetail> {
  const path = name.split("/").map(encodeURIComponent).join("/");
  return ok<TemplateDetail>(`/templates/${path}`);
}

/** Save a template from config file text (YAML or JSON) and startup scripts. */
export function createTemplate(
  name: string,
  documentFiles: Record<string, string>,
  files: Record<string, string>,
  about: { title?: string; description?: string; references?: string[] } = {},
): Promise<TemplateListResponse["templates"][number]> {
  return ok("/templates", {
    method: "POST",
    body: JSON.stringify({
      name,
      document_files: documentFiles,
      files,
      title: about.title || undefined,
      description: about.description || undefined,
      references: about.references?.length ? about.references : undefined,
    }),
  });
}

export function listRanges(includeDestroyed: boolean): Promise<ListRangesResponse> {
  return ok<ListRangesResponse>(`/ranges${query({ all: includeDestroyed ? true : undefined })}`);
}

export function getRange(rangeId: string): Promise<RangeDetail> {
  return ok<RangeDetail>(`/ranges/${rangeId}`);
}

export async function buildRange(body: BuildBody): Promise<BuildAccepted | ProvisionResult> {
  const result = await request<BuildAccepted | ProvisionResult>("/ranges", {
    method: "POST",
    body: JSON.stringify(body),
  });
  if (isProvision(result.data) || isAccepted(result.data)) return result.data;
  throw new ApiError(result.message, result.status);
}

export async function continueRange(rangeId: string, terraform: string): Promise<BuildAccepted> {
  const result = await request<BuildAccepted>(
    `/ranges/${rangeId}/continue${query({ terraform })}`,
    { method: "POST" },
  );
  if (result.ok && isAccepted(result.data)) return result.data;
  throw new ApiError(result.message, result.status);
}

export async function destroyRange(
  rangeId: string,
  terraform: string,
  force: boolean,
): Promise<DestroyAccepted> {
  const result = await request<DestroyAccepted>(
    `/ranges/${rangeId}/destroy${query({ terraform, force })}`,
    { method: "POST" },
  );
  if (result.ok && isAccepted(result.data)) return result.data;
  throw new ApiError(result.message, result.status);
}

/** Stop the build, update, share, or destroy running for a range. The infrastructure is kept. */
export async function stopRange(rangeId: string): Promise<ProvisionResult> {
  const result = await request<ProvisionResult>(`/ranges/${rangeId}/stop`, { method: "POST" });
  if (result.ok && isProvision(result.data)) return result.data;
  throw new ApiError(
    isProvision(result.data) && result.data.error ? result.data.error : result.message,
    result.status,
  );
}

export async function updateAdd(
  rangeId: string,
  location: string,
  terraform: string,
  sets: string[],
): Promise<UpdateAccepted | ProvisionResult> {
  return update(`/ranges/${rangeId}/add`, { location, terraform, sets });
}

/** Add config files sent as text, keyed by file name (.yaml, .yml, or .json). */
export async function updateAddDocuments(
  rangeId: string,
  documents: Record<string, string>,
  terraform: string,
): Promise<UpdateAccepted | ProvisionResult> {
  return update(`/ranges/${rangeId}/add`, { documents, terraform, sets: [] });
}

export async function updateChange(
  rangeId: string,
  location: string | null,
  terraform: string,
  sets: string[] = [],
): Promise<UpdateAccepted | ProvisionResult> {
  const body: { location?: string; terraform: string; sets: string[] } = { terraform, sets };
  if (location) body.location = location;
  return update(`/ranges/${rangeId}/change`, body);
}

/** Replace config files already in the range with edited text, keyed by file name. */
export async function updateChangeDocuments(
  rangeId: string,
  documents: Record<string, string>,
  terraform: string,
): Promise<UpdateAccepted | ProvisionResult> {
  return update(`/ranges/${rangeId}/change`, { documents, terraform, sets: [] });
}

/** Give `name` their own WireGuard configuration. `source` is opened in the perimeter when it is not yet. */
export async function shareRange(
  rangeId: string,
  name: string,
  source: string,
  terraform: string,
): Promise<UpdateAccepted | ProvisionResult> {
  return update(`/ranges/${rangeId}/share`, { name, source, terraform });
}

/** Revoke a share. Without `keepSource`, a perimeter source only this share needed is closed again. */
export async function unshareRange(
  rangeId: string,
  name: string,
  keepSource: boolean,
  terraform: string,
): Promise<UpdateAccepted | ProvisionResult> {
  return update(`/ranges/${rangeId}/unshare`, { name, keep_source: keepSource, terraform });
}

export async function updateRemove(
  rangeId: string,
  files: string[],
  terraform: string,
): Promise<UpdateAccepted | ProvisionResult> {
  return update(`/ranges/${rangeId}/remove`, { files, terraform });
}

/** Run the Ansible roles of `servers` again. Documents and infrastructure stay as they are. */
export async function provisionServers(rangeId: string, servers: string[]): Promise<UpdateAccepted | ProvisionResult> {
  return update(`/ranges/${rangeId}/provision`, { servers });
}

/** Start an Atomic Red Team run on one server. The answer is the simulation, still running. */
export function startSimulation(rangeId: string, body: SimulationBody): Promise<SimulationView> {
  return ok<SimulationView>(`/ranges/${rangeId}/simulations`, { method: "POST", body: JSON.stringify(body) });
}

/** Every technique with atomic tests, with its tactics and tests, from the chosen atomic-red-team repository. */
export function listAtomics(repository?: string, branch?: string): Promise<AtomicIndexView> {
  return ok<AtomicIndexView>(`/atomics${query({ repository, branch })}`);
}

/** A technique's ATT&CK description and atomic tests, from the chosen atomic-red-team repository. */
export function getAtomicTechnique(technique: string, repository?: string, branch?: string): Promise<AtomicTechniqueView> {
  return ok<AtomicTechniqueView>(`/atomics/${encodeURIComponent(technique)}${query({ repository, branch })}`);
}

/** Run a search on the range's Splunk server and get the raw text of each event. */
export function exportSplunkEvents(rangeId: string, body: SplunkExportBody): Promise<SplunkExportResult> {
  return ok<SplunkExportResult>(`/ranges/${rangeId}/splunk/export`, { method: "POST", body: JSON.stringify(body) });
}

export function listSimulations(rangeId: string): Promise<SimulationListResponse> {
  return ok<SimulationListResponse>(`/ranges/${rangeId}/simulations`);
}

export function getSimulation(rangeId: string, simulationId: string): Promise<SimulationView> {
  return ok<SimulationView>(`/ranges/${rangeId}/simulations/${simulationId}`);
}

export async function listImages(): Promise<ImageListResponse> {
  const result = await request<ImageListResponse>("/images");
  if (result.data && Array.isArray(result.data.images)) return result.data;
  throw new ApiError(result.message, result.status);
}

export function uploadImage(body: UploadBody): Promise<UploadAccepted> {
  return ok<UploadAccepted>("/images", { method: "POST", body: JSON.stringify(body) });
}

/** Reserve space on the API server for a file, or resume an unfinished upload of it. */
export function startStagedUpload(file: FileFingerprint): Promise<StagedUpload> {
  return ok<StagedUpload>("/images/uploads", { method: "POST", body: JSON.stringify(file) });
}

export function stagedUploadStatus(uploadId: string): Promise<StagedUpload> {
  return ok<StagedUpload>(`/images/uploads/${uploadId}`);
}

/** Send one chunk of a file. `offset` must be the bytes the API has received so far. */
export function sendChunk(uploadId: string, offset: number, chunk: Blob, signal?: AbortSignal): Promise<StagedUpload> {
  return ok<StagedUpload>(`/images/uploads/${uploadId}${query({ offset: String(offset) })}`, {
    method: "PUT",
    body: chunk,
    headers: { "Content-Type": "application/octet-stream" },
    signal,
  });
}

export async function discardStagedUpload(uploadId: string): Promise<void> {
  const result = await request<unknown>(`/images/uploads/${uploadId}`, { method: "DELETE" });
  if (!result.ok && result.status !== 404) throw new ApiError(result.message, result.status);
}

export function deleteImage(image: string): Promise<DeleteImageAccepted> {
  return ok<DeleteImageAccepted>(`/images${query({ image })}`, { method: "DELETE" });
}

export function listRangeLogs(rangeId: string): Promise<LogListResponse> {
  return ok<LogListResponse>(`/ranges/${rangeId}/logs`);
}

export function readRangeLog(rangeId: string, logId: string, offset: number): Promise<LogChunk> {
  return ok<LogChunk>(`/ranges/${rangeId}/logs/${encodeURIComponent(logId)}${query({ offset: String(offset) })}`);
}

export function listImageLogs(): Promise<LogListResponse> {
  return ok<LogListResponse>("/images/logs");
}

export function readImageLog(logId: string, offset: number): Promise<LogChunk> {
  return ok<LogChunk>(`/images/logs/${encodeURIComponent(logId)}${query({ offset: String(offset) })}`);
}

async function update(path: string, body: unknown): Promise<UpdateAccepted | ProvisionResult> {
  const result = await request<UpdateAccepted | ProvisionResult>(path, {
    method: "POST",
    body: JSON.stringify(body),
  });
  if (isProvision(result.data) || isUpdateAccepted(result.data)) return result.data;
  throw new ApiError(result.message, result.status);
}

function isUpdateAccepted(value: unknown): value is UpdateAccepted {
  const actions: unknown[] = ["update", "share", "unshare", "provision"];
  return isRecord(value) && actions.includes(value.action) && typeof value.state === "string" && !("success" in value);
}

function isAccepted(value: unknown): value is BuildAccepted {
  return isRecord(value) && typeof value.range_id === "string" && typeof value.state === "string" && !("success" in value);
}
