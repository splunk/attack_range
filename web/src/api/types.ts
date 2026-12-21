export type ProviderName = "aws" | "azure" | "gcp";

export type BuildBody = {
  template: string;
  sets: string[];
  local_state: boolean;
  name?: string;
};

export type RangeSummary = {
  id: string;
  name: string;
  user_name: string;
  provider: string;
  location: string;
  source: string;
  local_state: boolean;
  state: string;
  error: string | null;
  created_at: string;
  updated_at: string;
};

export type ListRangesResponse = {
  ranges: RangeSummary[];
  hidden: number;
};

export type SegmentView = {
  name: string;
  zone: string;
  cidr: string;
};

export type NetworkView = {
  name: string;
  cidr: string;
  /** Outside prefixes that may reach the internet-exposed segments. null means not restricted. */
  perimeter: string[] | null;
  segments: SegmentView[];
};

export type ServiceView = {
  name: string;
  scheme: "http" | "https" | "ssh" | "rdp";
  port: number;
  host: string | null;
  url: string | null;
  username: string | null;
  password: string | null;
};

export type ServerView = {
  name: string;
  username: string;
  private_ip: string | null;
  public_ip: string | null;
  /** windows when Ansible reaches the server over WinRM. Missing from older APIs. */
  platform?: "windows" | "linux";
  interfaces: string[];
  services: ServiceView[];
};

/** A cloud or SaaS service of the range, such as an AWS Amplify website. */
export type ManagedServiceView = {
  name: string;
  /** Service type, for example static-site. */
  type: string;
  provider: string;
  /** What realizes it at the provider, for example amplify-app. */
  realize: string;
  location: string;
  /** Public URL once the build has created the service. */
  url: string | null;
};

export type HistoryEntry = {
  state: string;
  at: string;
  message: string | null;
};

export type RangeDetail = RangeSummary & {
  outputs: Record<string, unknown>;
  history: HistoryEntry[];
  network: NetworkView | null;
  servers: ServerView[];
  /** Cloud or SaaS services. Missing from older APIs. */
  managed_services?: ManagedServiceView[];
  files: string[];
  /** Text of each config file in `files`, keyed by its name. */
  file_contents: Record<string, string>;
  /** The YAML documents in the config files; files that do not parse are left out. Missing from older APIs. */
  documents?: Record<string, unknown>[];
  documents_error: string | null;
  wireguard_config: string | null;
  /** People the range is shared with. Missing from older APIs. */
  shares?: ShareView[];
  /** Servers with Ansible roles and how their last provisioning ended. Missing from older APIs. */
  provisioning?: ServerProvisioningView[];
  /** Set when the stored provisioning results cannot be read. */
  provisioning_error?: string | null;
};

export type RoleStatus = "succeeded" | "failed" | "not_run";

/** One Ansible role of a server in its last provisioning run. */
export type RoleResultView = {
  role: string;
  status: RoleStatus;
  ok?: number;
  changed?: number;
  failed?: number;
  skipped?: number;
  error?: string | null;
  failed_task?: string | null;
};

export type ServerProvisioningStatus =
  | "never"
  | "pending"
  | "running"
  | "succeeded"
  | "failed"
  | "not_started"
  | "interrupted";

/** The last provisioning run of a server that declares Ansible roles. */
export type ServerProvisioningView = {
  server: string;
  status: ServerProvisioningStatus;
  started_at: string | null;
  finished_at: string | null;
  /** Times the play ran. */
  attempts: number;
  error: string | null;
  roles: RoleResultView[];
  /** The server has an address, so its roles can run again. */
  can_provision: boolean;
};

/** Someone a range is shared with, with their own WireGuard peer on the gateway. */
export type ShareView = {
  name: string;
  /** Their address inside the WireGuard tunnel. */
  address: string;
  /** Perimeter prefix they connect from. */
  source: string;
  /** The share added `source` to the perimeter, so revoking it removes it again. */
  added_source: boolean;
  created_at: string;
  /** Their client configuration, holding their private key. */
  config: string | null;
};

/** The `template.yaml` of a template folder. */
export type TemplateInfo = {
  id: string;
  /** Display name. */
  name: string;
  description: string;
  /** Links to reports or articles the template is based on. Missing from older APIs. */
  references?: string[];
  /** ISO date, YYYY-MM-DD. */
  date: string;
};

export type TemplateSummary = {
  name: string;
  provider: string;
  network: string;
  /** Null when the template has no template.yaml. Missing from older APIs. */
  info?: TemplateInfo | null;
};

export type TemplateDetail = TemplateSummary & {
  documents: Record<string, unknown>[];
  /** The config files as written in the template folder. Missing from older APIs. */
  document_files?: Record<string, string>;
  files: Record<string, string>;
};

export type TemplateListResponse = {
  templates: TemplateSummary[];
};

export type ConfigChange = {
  kind: string;
  name: string;
  action: string;
  parameters: string[];
};

export type ProvisionResult = {
  action: string;
  success: boolean;
  location: string | null;
  range_id: string | null;
  name: string | null;
  provider: string | null;
  state: string | null;
  output: string;
  outputs: Record<string, unknown>;
  error: string | null;
  changes: ConfigChange[];
  log: string[];
};

export type BuildAccepted = {
  action: "build" | "continue";
  range_id: string;
  name: string;
  provider: string;
  state: string;
  log_id: string;
};

export type DestroyAccepted = {
  action: "destroy";
  range_id: string;
  name: string;
  provider: string;
  state: string;
  log_id: string;
};

export type UpdateAccepted = {
  action: "update" | "share" | "unshare" | "provision";
  range_id: string;
  name: string;
  provider: string;
  state: string;
  log_id: string;
};

export type ImageView = {
  provider: string;
  name: string;
  image_id: string;
  resource_group: string;
  region: string;
  os_type: string;
  generation: string;
  source: string;
  uploaded_at: string;
};

export type ImageListResponse = {
  images: ImageView[];
  error: string | null;
};

export type UploadBody = {
  vhd: string;
  region: string;
  os_type: "Linux" | "Windows";
  generation: "V1" | "V2";
};

export type UploadAccepted = {
  action: "upload";
  path: string;
  region: string;
  log_id: string;
};

export type DeleteImageAccepted = {
  action: "delete";
  name: string;
  log_id: string;
};

export type LogInfo = {
  id: string;
  action: string;
  subject: string;
  started_at: string | null;
  finished: boolean;
  status: string | null;
  error: string | null;
  size: number;
};

export type LogListResponse = {
  logs: LogInfo[];
};

export type LogChunk = {
  id: string;
  text: string;
  offset: number;
  size: number;
  finished: boolean;
  status: string | null;
  error: string | null;
};

export type InitResponse = {
  user_name: string;
  api_key: string;
};

export type LoginResponse = {
  api_key: string;
};

export type StagedUpload = {
  upload_id: string;
  name: string;
  size: number;
  received: number;
  complete: boolean;
  /** Where the received file is stored on the API server. */
  path: string;
};

export type SimulationStatus = "running" | "succeeded" | "failed" | "interrupted";

/** What POST /ranges/{id}/simulations accepts. Without guids every atomic test of the technique runs. */
export type SimulationBody = {
  server: string;
  technique: string;
  guids?: string[];
  /** GitHub atomic-red-team repository. Defaults to redcanaryco/atomic-red-team. */
  repository?: string;
  /** Defaults to master. */
  branch?: string;
  /** Passed to Invoke-AtomicTest -InputArgs. */
  input_args?: Record<string, string>;
};

/** Output of the prerequisite or cleanup step of one atomic. */
export type SimulationPhaseView = {
  return_code: number;
  stdout: string;
  stderr: string;
  skipped: boolean;
};

/**
 * succeeded: exit code 0 and no error in the output. errors: exit code 0, but the test or its
 * prerequisites printed errors. failed: non-zero exit code. not_run: Invoke-AtomicTest ran no test.
 */
export type SimulationOutcome = "succeeded" | "errors" | "failed" | "timed_out" | "not_run";

/** An error found in the output of an atomic test, its prerequisites, or its cleanup. */
export type SimulationIssueView = {
  source: "execution" | "prerequisites" | "cleanup";
  /** TECHNIQUE-NUMBER of the test, when the output says. */
  test: string | null;
  message: string;
  /** PowerShell FullyQualifiedErrorId. */
  error_id: string | null;
  category: string | null;
  count: number;
};

/** One atomic test as Invoke-AtomicTest logged it. */
export type SimulationTestView = {
  technique: string | null;
  test_number: string | null;
  test_name: string | null;
  guid: string | null;
  exit_code: string | null;
  executed_at: string | null;
  outcome?: SimulationOutcome | null;
};

/** How one technique or atomic test ran. */
export type SimulationResultView = {
  technique: string;
  guid: string;
  input_args: Record<string, unknown>;
  success: boolean;
  outcome?: SimulationOutcome | null;
  issues?: SimulationIssueView[];
  failed: boolean;
  timed_out: boolean;
  return_code: number;
  started_at: string;
  finished_at: string;
  duration: string;
  error: string;
  tests: SimulationTestView[];
  /** Output fields are only in GET /ranges/{id}/simulations/{simulation_id}, not in the list. */
  stdout?: string;
  stderr?: string;
  prereqs?: SimulationPhaseView | null;
  cleanup?: SimulationPhaseView | null;
};

/** Outcomes per atomic test where Invoke-AtomicTest logged the tests, otherwise per run. */
export type SimulationSummaryView = {
  total: number;
  tests: number;
  succeeded: number;
  errors: number;
  failed: number;
  timed_out: number;
  not_run: number;
};

/** An Atomic Red Team run and, once it ended, its results. */
export type SimulationView = {
  id: string;
  range_id: string;
  server: string;
  technique: string;
  /** Atomic tests chosen. Empty runs every test of the technique. */
  guids: string[];
  repository: string;
  repository_owner: string;
  branch: string;
  input_args: Record<string, string>;
  timeout_seconds: number;
  status: SimulationStatus;
  error: string | null;
  created_at: string;
  finished_at: string | null;
  log_id: string;
  summary: SimulationSummaryView | null;
  results: SimulationResultView[];
};

export type SimulationListResponse = {
  simulations: SimulationView[];
};

export type AtomicArgumentView = {
  name: string;
  description: string;
  type: string;
  default: string;
};

/** One atomic test of a technique, as its YAML declares it. */
export type AtomicTestView = {
  number: number;
  guid: string;
  name: string;
  description: string;
  platforms: string[];
  executor: string;
  elevation_required: boolean;
  input_arguments: AtomicArgumentView[];
};

/** A technique with its ATT&CK description and its atomic tests. */
export type AtomicTechniqueView = {
  technique: string;
  display_name: string;
  description: string | null;
  url: string;
  source: string;
  tests: AtomicTestView[];
};

export type AtomicIndexTestView = {
  number: number;
  name: string;
  guid: string;
  executor: string;
  /** windows, linux, macos. Empty when the test runs elsewhere, for example in a cloud. */
  platforms: string[];
};

export type AtomicIndexTechniqueView = {
  technique: string;
  name: string;
  tactics: string[];
  tests: AtomicIndexTestView[];
};

/** Every technique with atomic tests in a repository. */
export type AtomicIndexView = {
  source: string;
  /** MITRE ATT&CK tactics in kill-chain order. */
  tactics: string[];
  techniques: AtomicIndexTechniqueView[];
};

/** A Splunk search whose events are exported raw. */
export type SplunkExportBody = {
  search: string;
  earliest_time?: string;
  latest_time?: string;
  max_results?: number;
  /** Splunk server to search. Defaults to the range's first Splunk server. */
  server?: string;
};

export type SplunkExportResult = {
  server: string;
  splunk_host: string;
  search: string;
  earliest_time: string;
  latest_time: string;
  max_results: number;
  event_count: number;
  /** True when the export stopped at max_results. */
  truncated: boolean;
  /** The _raw value of each event. */
  events: string[];
};
