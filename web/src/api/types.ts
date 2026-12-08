export type ProviderName = "aws" | "azure" | "vmware";

export type BuildBody = {
  location?: string;
  template?: string;
  provider?: ProviderName;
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
  documents_error: string | null;
  wireguard_config: string | null;
  /** People the range is shared with. Missing from older APIs. */
  shares?: ShareView[];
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

export type TemplateSummary = {
  name: string;
  provider: string;
  network: string;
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
  action: "update" | "share" | "unshare";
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
