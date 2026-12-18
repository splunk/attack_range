import {
  AppWindow,
  ArrowRightLeft,
  Cloud,
  Download,
  Globe,
  Laptop,
  Lock,
  Monitor,
  Router,
  ShieldCheck,
  ShieldOff,
  Terminal,
} from "lucide-react";
import { useMemo, useRef, useState } from "react";

import { machineSize } from "@/components/templates/TemplateConfiguration";
import { Button } from "@/components/ui/Button";
import {
  machineFor,
  type GatewayView,
  type MachineView,
  type NetworkView,
  type OtherDocument,
  type ServerView,
  type TemplateModel,
} from "@/lib/templateModel";

// Layout, in SVG user units (px at 100%).
const PAD = 20;
const GUTTER = 232; // left column of each band: segment label, gateways
const COL_W = 188; // one column per server, so interface lines never cross another server
const NODE_W = 164;
const NODE_H = 78;
const BUS_Y = 34; // bus line, from the top of a band
const NODE_Y = 62; // server node, from the top of a band
const LINE_H = 15;
const GW_H = 28;
const GW_GAP = 8;
const NET_HEAD = 34;
const TOP_H = 46; // Internet, your machine, and managed services row
const TOP_GAP = 34;
const BAND_GAP = 10;

const COLORS = {
  canvas: "#0B0F19",
  card: "#161E2E",
  line: "#273244",
  ink: "#F9FAFB",
  muted: "#9CA3AF",
  primary: "#00A76F",
  accent: "#FFAB00",
  isolated: "#A78BFA",
  vpn: "#38BDF8",
  blocked: "#F87171",
};

const EXPOSURE_ORDER = ["internet", "private", "isolated"];

/** Tunnel networks Attack Range tries in order; the first that misses the address space is used. */
const OVERLAYS = ["10.255.255.0/24", "172.31.255.0/24", "192.168.255.0/24", "100.64.255.0/24"];

/** Size of the platform WireGuard gateway, from attack_range_infrastructure/config/wireguard. */
const GATEWAY_SIZE: Record<string, string> = { aws: "t3.small", azure: "Standard_B2s", gcp: "e2-small" };

const VPN_PORT = 51820;

function exposureColor(exposure: string): string {
  if (exposure === "internet") return COLORS.accent;
  if (exposure === "isolated") return COLORS.isolated;
  return COLORS.primary;
}

type Band = {
  name: string;
  cidr: string;
  exposure: string;
  notes: { text: string; tone?: "accent" }[];
  gateways: GatewayView[];
  top: number;
  height: number;
};

type Port = { iface: string; address: string; band: string; publicAddress: boolean };

/** Whether the WireGuard gateway can reach a server, and why. */
type Reach = { ok: boolean; reason: string };

type Node = {
  server: ServerView;
  machine: MachineView | undefined;
  band: string;
  x: number;
  y: number;
  ports: Port[];
  reach: Reach | null;
};

/** The WireGuard gateway Attack Range adds to every range, on the first segment with an internet gateway. */
type Vpn = {
  band: string;
  x: number;
  y: number;
  size: string;
  /** Tunnel network, e.g. 10.255.255.0/24. */
  overlay: string;
  gatewayAddress: string;
  clientAddress: string;
  allowed: string;
};

type Layout = {
  width: number;
  height: number;
  network: NetworkView | undefined;
  netTop: number;
  bands: Band[];
  nodes: Node[];
  managed: OtherDocument[];
  internetGateways: { band: string; index: number }[];
  vpn: Vpn | null;
};

/** Network diagram of a template: segments as bands, servers on their segments, gateways, the VPN, and the internet. */
export function TemplateDiagram({ model, title }: { model: TemplateModel; title: string }) {
  const layout = useMemo(() => buildLayout(model), [model]);
  const [focus, setFocus] = useState<string | null>(null);
  const svgRef = useRef<SVGSVGElement>(null);

  const bandByName = new Map(layout.bands.map((band) => [band.name, band]));
  const right = layout.width - PAD;
  const busStart = PAD + GUTTER;
  const vpn = layout.vpn;
  const vpnFocus = focus === VPN_FOCUS;

  const download = () => {
    const svg = svgRef.current;
    if (!svg) return;
    const source = new XMLSerializer().serializeToString(svg);
    const url = URL.createObjectURL(new Blob([source], { type: "image/svg+xml" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `${title.replace(/[^\w.-]+/g, "_") || "template"}-diagram.svg`;
    link.click();
    URL.revokeObjectURL(url);
  };

  // Hovering a server fades the others. Hovering the VPN keeps every server and fades nothing.
  const dim = (server: string) => (focus && !vpnFocus && focus !== server ? 0.25 : 1);
  const vpnOpacity = focus && !vpnFocus ? 0.25 : 1;

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Legend vpn={vpn !== null} />
        <Button size="sm" variant="secondary" onClick={download}>
          <Download className="h-3.5 w-3.5" />
          Download SVG
        </Button>
      </div>
      <div className="overflow-x-auto rounded-lg border border-line bg-canvas">
        <svg
          ref={svgRef}
          xmlns="http://www.w3.org/2000/svg"
          width={layout.width}
          height={layout.height}
          viewBox={`0 0 ${layout.width} ${layout.height}`}
          role="img"
          aria-label={`Network diagram of ${title}`}
          fontFamily="Inter, ui-sans-serif, system-ui, sans-serif"
          className="block"
        >
          <defs>
            <marker id="vpn-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M 0 0 L 10 5 L 0 10 z" fill={COLORS.vpn} />
            </marker>
          </defs>
          <rect width={layout.width} height={layout.height} fill={COLORS.canvas} />

          {/* Internet */}
          <g>
            <rect x={PAD} y={PAD} width={GUTTER - 24} height={TOP_H} rx={23} fill={COLORS.card} stroke={COLORS.accent} strokeOpacity={0.6} />
            <Cloud x={PAD + 16} y={PAD + 13} width={20} height={20} color={COLORS.accent} />
            <text x={PAD + 46} y={PAD + 21} fontSize={13} fontWeight={600} fill={COLORS.ink}>
              Internet
            </text>
            <text x={PAD + 46} y={PAD + 36} fontSize={10.5} fill={COLORS.muted}>
              {clip(perimeterText(layout.network), 26)}
            </text>
          </g>

          {/* Managed services sit outside the network, after the column of your machine. */}
          {layout.managed.map((service, index) => {
            const x = busStart + (index + (vpn ? 1 : 0)) * COL_W + (COL_W - NODE_W) / 2;
            const type = typeof service.spec.type === "string" ? service.spec.type : "managed service";
            return (
              <g key={service.name}>
                <title>{`${service.name}: ${type}, hosted by the provider outside the network`}</title>
                <rect x={x} y={PAD} width={NODE_W} height={TOP_H} rx={8} fill={COLORS.card} stroke={COLORS.line} strokeDasharray="4 3" />
                <AppWindow x={x + 12} y={PAD + 13} width={18} height={18} color={COLORS.muted} />
                <text x={x + 38} y={PAD + 21} fontSize={12.5} fontWeight={600} fill={COLORS.ink}>
                  {clip(service.name, 16)}
                </text>
                <text x={x + 38} y={PAD + 36} fontSize={10.5} fill={COLORS.muted}>
                  {clip(type, 20)}
                </text>
              </g>
            );
          })}

          {/* Network box */}
          {layout.network ? (
            <g>
              <rect
                x={PAD}
                y={layout.netTop}
                width={layout.width - 2 * PAD}
                height={layout.height - layout.netTop - PAD}
                rx={10}
                fill="none"
                stroke={COLORS.line}
                strokeWidth={1.5}
              />
              <text x={PAD + 28} y={layout.netTop + 22} fontSize={12.5} fontWeight={600} fill={COLORS.ink}>
                {layout.network.name}
                <tspan dx={8} fontFamily="ui-monospace, monospace" fontWeight={400} fill={COLORS.muted}>
                  {layout.network.cidr}
                </tspan>
              </text>
            </g>
          ) : null}

          {/* Internet to its gateways: a line down the left edge of the gutter. */}
          {layout.internetGateways.map(({ band, index }) => {
            const target = bandByName.get(band);
            if (!target) return null;
            const y = gatewayY(target, index) + GW_H / 2;
            const x = PAD + 14;
            return (
              <path
                key={`${band}-${index}`}
                d={`M ${x} ${PAD + TOP_H} V ${y} H ${PAD + 26}`}
                fill="none"
                stroke={COLORS.accent}
                strokeOpacity={0.7}
                strokeWidth={1.5}
              />
            );
          })}

          {/* Segment bands */}
          {layout.bands.map((band) => {
            const color = exposureColor(band.exposure);
            const gatewaysEnd = band.gateways.length ? gatewayY(band, band.gateways.length - 1) + GW_H / 2 : 0;
            return (
              <g key={band.name}>
                <rect
                  x={PAD + 10}
                  y={band.top}
                  width={layout.width - 2 * PAD - 20}
                  height={band.height}
                  rx={8}
                  fill={color}
                  fillOpacity={0.05}
                  stroke={color}
                  strokeOpacity={0.35}
                />
                <rect x={PAD + 10} y={band.top + 8} width={3} height={band.height - 16} rx={1.5} fill={color} fillOpacity={0.8} />
                <text x={PAD + 26} y={band.top + 22} fontSize={13} fontWeight={600} fill={COLORS.ink}>
                  {band.name}
                </text>
                <text x={PAD + 26} y={band.top + 22 + LINE_H} fontSize={11} fontFamily="ui-monospace, monospace" fill={COLORS.muted}>
                  {band.cidr || "address allocated"}
                </text>
                {band.notes.map((note, index) => (
                  <text
                    key={note.text}
                    x={PAD + 26}
                    y={band.top + 22 + LINE_H * (index + 2)}
                    fontSize={10.5}
                    fill={note.tone === "accent" ? COLORS.accent : COLORS.muted}
                  >
                    {clip(note.text, 34)}
                  </text>
                ))}

                {/* Bus */}
                <line x1={busStart} y1={band.top + BUS_Y} x2={right - 24} y2={band.top + BUS_Y} stroke={color} strokeOpacity={0.55} strokeWidth={2} />
                {band.gateways.length ? (
                  <line x1={busStart} y1={band.top + BUS_Y} x2={busStart} y2={gatewaysEnd} stroke={color} strokeOpacity={0.55} strokeWidth={2} />
                ) : null}

                {band.gateways.map((gateway, index) => {
                  const y = gatewayY(band, index);
                  const internet = gateway.type === "internet";
                  const Icon = internet ? Globe : gateway.type === "nat" ? ArrowRightLeft : Router;
                  const label = internet ? "internet gateway" : gateway.type === "nat" ? "NAT gateway" : `${gateway.type} gateway`;
                  const serves = gateway.serves.length ? `, serves ${gateway.serves.join(", ")}` : "";
                  return (
                    <g key={gateway.name}>
                      <title>{`${gateway.name}: ${label}${serves}`}</title>
                      <line x1={PAD + GUTTER - 40} y1={y + GW_H / 2} x2={busStart} y2={y + GW_H / 2} stroke={color} strokeOpacity={0.55} strokeWidth={2} />
                      <rect x={PAD + 26} y={y} width={GUTTER - 66} height={GW_H} rx={6} fill={COLORS.card} stroke={internet ? COLORS.accent : COLORS.line} />
                      <Icon x={PAD + 34} y={y + 7} width={14} height={14} color={internet ? COLORS.accent : COLORS.muted} />
                      <text x={PAD + 54} y={y + 18} fontSize={11} fill={COLORS.ink}>
                        {clip(gateway.name, 9)}
                        <tspan fill={COLORS.muted} dx={5}>
                          {clip(gateway.type === "nat" ? "NAT" : gateway.type, 8)}
                        </tspan>
                      </text>
                    </g>
                  );
                })}
              </g>
            );
          })}

          {vpn ? (
            <VpnPath
              vpn={vpn}
              bands={layout.bands}
              highlighted={vpnFocus}
              opacity={vpnOpacity}
              onEnter={() => setFocus(VPN_FOCUS)}
              onLeave={() => setFocus(null)}
            />
          ) : null}

          {/* Interface lines, drawn under the server nodes. */}
          {layout.nodes.map((node) =>
            node.ports.map((port, index) => {
              const band = bandByName.get(port.band);
              if (!band) return null;
              const x = node.x + ((index + 1) * NODE_W) / (node.ports.length + 1);
              const busY = band.top + BUS_Y;
              const fromY = busY < node.y ? node.y : node.y + NODE_H;
              const color = port.publicAddress ? COLORS.accent : exposureColor(band.exposure);
              const own = port.band === node.band;
              const labelY = own ? busY + 13 : busY + (busY < node.y ? 14 : -7);
              return (
                <g key={`${node.server.name}-${port.iface}-${index}`} opacity={dim(node.server.name)}>
                  <title>{`${node.server.name} ${port.iface || "interface"} on ${port.band}: ${port.address || "auto"}${port.publicAddress ? ", with a public address" : ""}`}</title>
                  <line x1={x} y1={fromY} x2={x} y2={busY} stroke={color} strokeWidth={1.75} strokeOpacity={0.9} />
                  <circle cx={x} cy={busY} r={4} fill={COLORS.canvas} stroke={color} strokeWidth={2} />
                  <text x={x + 6} y={labelY} fontSize={10} fontFamily="ui-monospace, monospace" fill={port.publicAddress ? COLORS.accent : COLORS.muted}>
                    {port.address === "auto" || !port.address ? "auto" : port.address}
                    {port.publicAddress ? " · public" : ""}
                  </text>
                </g>
              );
            }),
          )}

          {/* Server nodes */}
          {layout.nodes.map((node) => (
            <ServerNode
              key={node.server.name}
              node={node}
              opacity={dim(node.server.name)}
              vpnHighlight={vpnFocus}
              onEnter={() => setFocus(node.server.name)}
              onLeave={() => setFocus(null)}
            />
          ))}
        </svg>
      </div>
      {vpn ? <VpnAccess vpn={vpn} nodes={layout.nodes} network={layout.network} /> : null}
      <p className="text-xs text-muted">
        Hover a server to trace its interfaces, or the WireGuard gateway to see every server the tunnel reaches.
      </p>
    </div>
  );
}

const VPN_FOCUS = "\u0000wireguard";

/**
 * Your machine, the tunnel to the WireGuard gateway, the gateway on its segment, and the routes from it to every
 * other segment of the address space.
 */
function VpnPath({
  vpn,
  bands,
  highlighted,
  opacity,
  onEnter,
  onLeave,
}: {
  vpn: Vpn;
  bands: Band[];
  highlighted: boolean;
  opacity: number;
  onEnter: () => void;
  onLeave: () => void;
}) {
  const home = bands.find((band) => band.name === vpn.band);
  if (!home) return null;
  const clientY = PAD;
  const center = vpn.x + NODE_W / 2;
  const portX = vpn.x + NODE_W / 4;
  const reachX = vpn.x + (NODE_W * 3) / 4;
  const homeBus = home.top + BUS_Y;
  const others = bands.filter((band) => band.name !== vpn.band);
  const below = others.filter((band) => band.top > home.top);
  const above = others.filter((band) => band.top < home.top);
  const width = highlighted ? 3 : 2;

  return (
    <g opacity={opacity} onMouseEnter={onEnter} onMouseLeave={onLeave}>
      {/* Your machine */}
      <g>
        <title>{`Your machine, with the WireGuard client. It gets ${vpn.clientAddress} on the tunnel and routes ${vpn.allowed} through it.`}</title>
        <rect x={vpn.x} y={clientY} width={NODE_W} height={TOP_H} rx={8} fill={COLORS.card} stroke={COLORS.vpn} strokeWidth={highlighted ? 2 : 1.25} />
        <Laptop x={vpn.x + 12} y={clientY + 13} width={18} height={18} color={COLORS.vpn} />
        <text x={vpn.x + 38} y={clientY + 21} fontSize={12.5} fontWeight={600} fill={COLORS.ink}>
          Your machine
        </text>
        <text x={vpn.x + 38} y={clientY + 36} fontSize={10.5} fontFamily="ui-monospace, monospace" fill={COLORS.muted}>
          {vpn.clientAddress}
        </text>
      </g>

      {/* Tunnel over the internet to the gateway's public address. */}
      <g>
        <title>{`WireGuard tunnel ${vpn.overlay} on UDP ${VPN_PORT}, over the internet to the gateway's public address. The gateway accepts it only from the perimeter sources.`}</title>
        <line
          x1={center}
          y1={clientY + TOP_H}
          x2={center}
          y2={vpn.y}
          stroke={COLORS.vpn}
          strokeWidth={width + 1}
          strokeDasharray="7 4"
          markerEnd="url(#vpn-arrow)"
        />
        <Lock x={center + 8} y={clientY + TOP_H + 7} width={12} height={12} color={COLORS.vpn} />
        <text x={center + 24} y={clientY + TOP_H + 17} fontSize={10.5} fontWeight={600} fill={COLORS.vpn}>
          WireGuard tunnel · UDP {VPN_PORT}
        </text>
      </g>

      {/* Gateway interface on its own segment. */}
      <line x1={portX} y1={vpn.y} x2={portX} y2={homeBus} stroke={COLORS.accent} strokeWidth={1.75} />
      <circle cx={portX} cy={homeBus} r={4} fill={COLORS.canvas} stroke={COLORS.accent} strokeWidth={2} />

      {/* Routes from the gateway into the other segments. */}
      {below.length ? (
        <line
          x1={reachX}
          y1={vpn.y + NODE_H}
          x2={reachX}
          y2={below[below.length - 1].top + BUS_Y}
          stroke={COLORS.vpn}
          strokeWidth={width}
          strokeOpacity={0.9}
        />
      ) : null}
      {above.length ? (
        <line x1={reachX} y1={vpn.y} x2={reachX} y2={above[0].top + BUS_Y} stroke={COLORS.vpn} strokeWidth={width} strokeOpacity={0.9} />
      ) : null}
      {others.map((band, index) => {
        const busY = band.top + BUS_Y;
        const down = band.top > home.top;
        return (
          <g key={band.name}>
            <title>{`The gateway routes tunnel traffic to ${band.name}`}</title>
            <path
              d={`M ${reachX} ${busY + (down ? -14 : 14)} V ${busY + (down ? -5 : 5)}`}
              stroke={COLORS.vpn}
              strokeWidth={width}
              markerEnd="url(#vpn-arrow)"
            />
            <circle cx={reachX} cy={busY} r={3.5} fill={COLORS.vpn} />
            {index === 0 || highlighted ? (
              <text x={reachX + 7} y={busY + (down ? -8 : 16)} fontSize={10} fontWeight={600} fill={COLORS.vpn}>
                via VPN
              </text>
            ) : null}
          </g>
        );
      })}

      {/* Gateway */}
      <g style={{ cursor: "default" }}>
        <title>
          {[
            "WireGuard gateway, added by Attack Range at build time",
            `Segment: ${vpn.band}, automatic private address and a public address`,
            vpn.size ? `Size: ${vpn.size}` : "",
            `Tunnel address: ${vpn.gatewayAddress}`,
            `Routes ${vpn.allowed} for the tunnel`,
          ]
            .filter(Boolean)
            .join("\n")}
        </title>
        <rect
          x={vpn.x}
          y={vpn.y}
          width={NODE_W}
          height={NODE_H}
          rx={8}
          fill={COLORS.card}
          stroke={COLORS.vpn}
          strokeWidth={highlighted ? 2.5 : 1.5}
        />
        <rect x={vpn.x + 10} y={vpn.y + 12} width={28} height={28} rx={6} fill={COLORS.canvas} stroke={COLORS.vpn} strokeOpacity={0.6} />
        <Lock x={vpn.x + 17} y={vpn.y + 19} width={14} height={14} color={COLORS.vpn} />
        <text x={vpn.x + 46} y={vpn.y + 24} fontSize={12.5} fontWeight={600} fill={COLORS.ink}>
          wireguard
        </text>
        <text x={vpn.x + 46} y={vpn.y + 39} fontSize={10.5} fill={COLORS.muted}>
          VPN gateway
          {vpn.size ? (
            <tspan fontFamily="ui-monospace, monospace" dx={5}>
              {vpn.size}
            </tspan>
          ) : null}
        </text>
        <line x1={vpn.x + 10} y1={vpn.y + 51} x2={vpn.x + NODE_W - 10} y2={vpn.y + 51} stroke={COLORS.line} />
        <text x={vpn.x + 10} y={vpn.y + 66} fontSize={10.5} fill={COLORS.vpn}>
          routes {vpn.allowed}
        </text>
      </g>
    </g>
  );
}

function ServerNode({
  node,
  opacity,
  vpnHighlight,
  onEnter,
  onLeave,
}: {
  node: Node;
  opacity: number;
  vpnHighlight: boolean;
  onEnter: () => void;
  onLeave: () => void;
}) {
  const { server, machine, x, y, reach } = node;
  const windows = server.platform === "windows";
  const Icon = windows ? Monitor : Terminal;
  const roles = server.steps.map((step) => step.role).filter(Boolean);
  const after = [...new Set(server.steps.flatMap((step) => step.after))];
  const size = machineSize(machine);
  const summary = [roles.length ? `${roles.length} ${roles.length === 1 ? "role" : "roles"}` : "no roles", after.length ? `after ${after.join(", ")}` : ""]
    .filter(Boolean)
    .join(" · ");
  const tooltip = [
    `${server.name} (${windows ? "Windows" : "Linux"})`,
    size ? `Size: ${size}` : "",
    machine?.image ? `Image: ${machine.image}` : "",
    ...server.interfaces.map((face) => `${face.name || "interface"}: ${face.segment} ${face.address || "auto"}${face.publicAddress ? " (public)" : ""}`),
    roles.length ? `Roles: ${roles.join(", ")}` : "",
    after.length ? `Runs after: ${after.join(", ")}` : "",
    reach ? `VPN: ${reach.reason}` : "",
  ]
    .filter(Boolean)
    .join("\n");
  const stroke = vpnHighlight && reach ? (reach.ok ? COLORS.vpn : COLORS.blocked) : COLORS.line;

  return (
    <g opacity={opacity} onMouseEnter={onEnter} onMouseLeave={onLeave} style={{ cursor: "default" }}>
      <title>{tooltip}</title>
      <rect x={x} y={y} width={NODE_W} height={NODE_H} rx={8} fill={COLORS.card} stroke={stroke} strokeWidth={vpnHighlight && reach ? 2 : 1.25} />
      <rect x={x + 10} y={y + 12} width={28} height={28} rx={6} fill={COLORS.canvas} stroke={COLORS.line} />
      <Icon x={x + 17} y={y + 19} width={14} height={14} color={windows ? "#60A5FA" : COLORS.primary} />
      <text x={x + 46} y={y + 24} fontSize={12.5} fontWeight={600} fill={COLORS.ink}>
        {clip(server.name, 13)}
      </text>
      <text x={x + 46} y={y + 39} fontSize={10.5} fill={COLORS.muted}>
        {windows ? "Windows" : "Linux"}
        {size ? (
          <tspan fontFamily="ui-monospace, monospace" dx={5}>
            {clip(size, 14)}
          </tspan>
        ) : null}
      </text>
      {reach ? (
        reach.ok ? (
          <ShieldCheck x={x + NODE_W - 22} y={y + 10} width={13} height={13} color={COLORS.vpn} />
        ) : (
          <ShieldOff x={x + NODE_W - 22} y={y + 10} width={13} height={13} color={COLORS.blocked} />
        )
      ) : null}
      <line x1={x + 10} y1={y + 51} x2={x + NODE_W - 10} y2={y + 51} stroke={COLORS.line} />
      <text x={x + 10} y={y + 66} fontSize={10.5} fill={COLORS.muted}>
        {clip(summary, 27)}
      </text>
    </g>
  );
}

/** How to use the VPN, and the private addresses it reaches. */
function VpnAccess({ vpn, nodes, network }: { vpn: Vpn; nodes: Node[]; network: NetworkView | undefined }) {
  const reachable = nodes.filter((node) => node.reach?.ok);
  const blocked = nodes.filter((node) => node.reach && !node.reach.ok);
  return (
    <section className="rounded-lg border border-sky-400/30 bg-sky-400/[0.05] px-4 py-3">
      <div className="flex items-start gap-3">
        <Lock className="mt-0.5 h-4 w-4 shrink-0 text-sky-300" />
        <div className="flex min-w-0 flex-1 flex-col gap-2.5">
          <div>
            <h3 className="text-sm font-medium text-ink">Reach the servers through the WireGuard gateway</h3>
            <p className="mt-0.5 text-xs leading-5 text-muted">
              Every range gets a WireGuard gateway on <span className="text-ink">{vpn.band}</span>. After the build, import the
              range&apos;s WireGuard configuration into the WireGuard app and turn the tunnel on. Your machine then has{" "}
              <span className="font-mono text-ink">{vpn.clientAddress}</span>, and traffic to{" "}
              <span className="font-mono text-ink">{network?.cidr || vpn.allowed}</span> goes through the gateway. That includes
              private segments, which nothing else on the internet can reach. Other traffic doesn&apos;t use the tunnel.
            </p>
          </div>
          {reachable.length ? (
            <ul className="flex flex-wrap gap-1.5">
              {reachable.map((node) => (
                <li
                  key={node.server.name}
                  title={node.reach?.reason}
                  className="inline-flex items-center gap-1.5 rounded border border-line bg-card px-2 py-1 text-xs"
                >
                  <ShieldCheck className="h-3 w-3 text-sky-300" />
                  <span className="text-ink">{node.server.name}</span>
                  <span className="font-mono text-muted">{privateAddresses(node.server)}</span>
                </li>
              ))}
            </ul>
          ) : null}
          {blocked.length ? (
            <p className="text-xs leading-5 text-rose-200">
              <ShieldOff className="mr-1 inline h-3 w-3" />
              Not reachable through the tunnel:{" "}
              {blocked.map((node) => `${node.server.name} (${node.reach?.reason})`).join("; ")}.
            </p>
          ) : null}
        </div>
      </div>
    </section>
  );
}

function Legend({ vpn }: { vpn: boolean }) {
  const items = [
    { color: COLORS.accent, label: "Internet zone / public address" },
    { color: COLORS.primary, label: "Private zone" },
    { color: COLORS.isolated, label: "Isolated zone" },
    ...(vpn ? [{ color: COLORS.vpn, label: "WireGuard VPN" }] : []),
  ];
  return (
    <ul className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
      {items.map((item) => (
        <li key={item.label} className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-sm" style={{ backgroundColor: item.color }} />
          {item.label}
        </li>
      ))}
      <li className="inline-flex items-center gap-1.5">
        <Monitor className="h-3.5 w-3.5 text-blue-400" />
        Windows
      </li>
      <li className="inline-flex items-center gap-1.5">
        <Terminal className="h-3.5 w-3.5 text-primary" />
        Linux
      </li>
      {vpn ? (
        <li className="inline-flex items-center gap-1.5">
          <ShieldCheck className="h-3.5 w-3.5 text-sky-300" />
          Reachable over the VPN
        </li>
      ) : null}
    </ul>
  );
}

function buildLayout(model: TemplateModel): Layout {
  const network = model.networks[0];
  const exposureOf = new Map((network?.zones ?? []).map((zone) => [zone.name, zone.exposure]));

  // Segments from the network, then any a server names that the network lacks.
  type Seed = { name: string; cidr: string; exposure: string; filters: string[] };
  const seeds: Seed[] = (network?.segments ?? []).map((segment) => {
    const zone = segment.zone.split(" · ")[0];
    return { name: segment.name, cidr: segment.size, exposure: exposureOf.get(zone) ?? "private", filters: segment.filters };
  });
  for (const server of model.servers) {
    for (const face of server.interfaces) {
      if (face.segment && !seeds.some((seed) => seed.name === face.segment)) {
        seeds.push({ name: face.segment, cidr: "", exposure: "private", filters: [] });
      }
    }
  }
  if (model.servers.some((server) => server.interfaces.length === 0)) {
    seeds.push({ name: "no interface", cidr: "", exposure: "private", filters: [] });
  }
  const rank = (exposure: string) => {
    const index = EXPOSURE_ORDER.indexOf(exposure);
    return index === -1 ? EXPOSURE_ORDER.length : index;
  };
  seeds.sort((a, b) => rank(a.exposure) - rank(b.exposure));
  const bandIndex = new Map(seeds.map((seed, index) => [seed.name, index]));

  const primaryOf = (server: ServerView) => server.interfaces[0]?.segment || "no interface";

  // The WireGuard gateway goes on the first segment with an internet gateway, as the renderers place it.
  const vpnBand = network?.gateways.find((gateway) => gateway.type === "internet")?.attach;
  const vpnColumns = vpnBand ? 1 : 0;

  // One column per server, ordered by the band it sits in. The gateway, when there is one, takes the first.
  const servers = [...model.servers].sort((a, b) => (bandIndex.get(primaryOf(a)) ?? 0) - (bandIndex.get(primaryOf(b)) ?? 0));
  const managed = model.other.filter(isManaged);
  const columns = Math.max(servers.length + vpnColumns, managed.length + vpnColumns, 1);
  const width = PAD * 2 + GUTTER + columns * COL_W + 24;

  const addressOwner = new Map<string, string>();
  for (const server of model.servers) {
    for (const face of server.interfaces) if (face.address) addressOwner.set(face.address, server.name);
  }

  const netTop = PAD + TOP_H + TOP_GAP;
  let top = netTop + NET_HEAD;
  const bands: Band[] = seeds.map((seed) => {
    const notes: Band["notes"] = [];
    notes.push({ text: [seed.exposure, seed.filters.length ? `filters ${seed.filters.join(", ")}` : "no filters"].join(" · ") });
    for (const entry of network?.reachability ?? []) {
      if (entry.from === seed.name) notes.push({ text: `→ ${entry.to} via ${entry.via}` });
    }
    for (const route of network?.routes ?? []) {
      if (route.from !== seed.name) continue;
      const owner = addressOwner.get(route.via);
      notes.push({ text: `route ${route.prefix} → ${owner ?? route.via}`, tone: "accent" });
    }
    const gateways = (network?.gateways ?? []).filter((gateway) => gateway.attach === seed.name);
    const hasServers = seed.name === vpnBand || servers.some((server) => primaryOf(server) === seed.name);
    const labelH = 22 + LINE_H * (notes.length + 1) + 10;
    const gatewaysH = gateways.length ? gateways.length * (GW_H + GW_GAP) : 0;
    const height = Math.max(hasServers ? NODE_Y + NODE_H + 18 : 0, labelH + gatewaysH + 8, BUS_Y + 30);
    const band: Band = { name: seed.name, cidr: seed.cidr, exposure: seed.exposure, notes, gateways, top, height };
    top += height + BAND_GAP;
    return band;
  });
  const height = top - BAND_GAP + 14 + PAD;

  const bandByName = new Map(bands.map((band) => [band.name, band]));
  const columnX = (column: number) => PAD + GUTTER + column * COL_W + (COL_W - NODE_W) / 2;

  let vpn: Vpn | null = null;
  if (vpnBand && bandByName.has(vpnBand)) {
    const space = parseCidr(network?.cidr ?? "");
    const overlay = OVERLAYS.find((candidate) => !space || !overlaps(parseCidr(candidate)!, space)) ?? OVERLAYS[0];
    const provider = model.machines[0]?.provider || model.builds[0]?.provider || "";
    vpn = {
      band: vpnBand,
      x: columnX(0),
      y: bandByName.get(vpnBand)!.top + NODE_Y,
      size: GATEWAY_SIZE[provider] ?? "",
      overlay,
      gatewayAddress: hostAddress(overlay, 1),
      clientAddress: hostAddress(overlay, 2),
      allowed: network?.cidr ?? "",
    };
  }

  const segmentCidr = new Map(seeds.map((seed) => [seed.name, seed.cidr]));
  const segmentFilters = new Map(seeds.map((seed) => [seed.name, seed.filters]));
  // The gateway's private address is automatic, so a rule must admit its whole segment (or the address space).
  const vpnSource = parseCidr((vpnBand && segmentCidr.get(vpnBand)) || network?.cidr || "");

  const nodes: Node[] = servers.map((server, column) => {
    const band = primaryOf(server);
    return {
      server,
      machine: machineFor(server, model.machines),
      band,
      x: columnX(column + vpnColumns),
      y: (bandByName.get(band)?.top ?? 0) + NODE_Y,
      ports: server.interfaces.map((face) => ({
        iface: face.name,
        address: face.address,
        band: face.segment,
        publicAddress: face.publicAddress,
      })),
      reach: vpn ? reachOf(server, network, segmentFilters, vpnSource) : null,
    };
  });

  const internetGateways: Layout["internetGateways"] = [];
  for (const band of bands) {
    band.gateways.forEach((gateway, index) => {
      if (gateway.type === "internet") internetGateways.push({ band: band.name, index });
    });
  }

  return { width, height, network, netTop, bands, nodes, managed, internetGateways, vpn };
}

/**
 * Whether the gateway can open connections to a server: one of its interfaces must have a filter, from its segment
 * or its own, with an ingress rule whose sources include the gateway. A segment without filters admits nothing.
 */
function reachOf(
  server: ServerView,
  network: NetworkView | undefined,
  segmentFilters: Map<string, string[]>,
  source: Cidr | null,
): Reach {
  if (server.interfaces.length === 0) return { ok: false, reason: "it has no interface" };
  const rulesOf = new Map((network?.filters ?? []).map((filter) => [filter.name, filter.rules]));
  let filtered = false;
  for (const face of server.interfaces) {
    const names = [...new Set([...(segmentFilters.get(face.segment) ?? []), ...face.filters])];
    if (names.length) filtered = true;
    for (const name of names) {
      for (const rule of rulesOf.get(name) ?? []) {
        if (rule.direction !== "ingress") continue;
        const peers = rule.peers.split(",").map((peer) => peer.trim()).filter(Boolean);
        const admits = peers.some((peer) => {
          const range = parseCidr(peer);
          return range !== null && (source === null || covers(range, source));
        });
        if (admits) {
          const ports = rule.ports ? ` ports ${rule.ports}` : "";
          return { ok: true, reason: `filter ${name} admits ${rule.peers} (${rule.protocol}${ports}) on ${face.segment}` };
        }
      }
    }
  }
  return {
    ok: false,
    reason: filtered ? "no filter on its interfaces admits the gateway" : "its segments have no filters, so they admit nothing",
  };
}

/** Top of the index-th gateway in a band's gutter, below the segment label. */
function gatewayY(band: Band, index: number): number {
  const labelH = 22 + LINE_H * (band.notes.length + 1) + 10;
  return band.top + labelH + index * (GW_H + GW_GAP);
}

function isManaged(document: OtherDocument): boolean {
  return document.kind === "ManagedService";
}

function privateAddresses(server: ServerView): string {
  return server.interfaces.map((face) => (face.address && face.address !== "auto" ? face.address : "auto")).join(", ");
}

function perimeterText(network: NetworkView | undefined): string {
  const sources = network?.perimeter ?? [];
  if (sources.length === 0) return "no perimeter set";
  if (sources.includes("0.0.0.0/0")) return "perimeter open to anyone";
  return `perimeter ${sources.join(", ")}`;
}

function clip(value: string, max: number): string {
  return value.length > max ? `${value.slice(0, max - 1)}…` : value;
}

type Cidr = { base: number; bits: number };

function parseCidr(value: string): Cidr | null {
  const match = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?:\/(\d{1,2}))?$/.exec(value.trim());
  if (!match) return null;
  const octets = match.slice(1, 5).map(Number);
  const bits = match[5] === undefined ? 32 : Number(match[5]);
  if (octets.some((octet) => octet > 255) || bits > 32) return null;
  const address = ((octets[0] << 24) | (octets[1] << 16) | (octets[2] << 8) | octets[3]) >>> 0;
  return { base: (address & maskOf(bits)) >>> 0, bits };
}

function maskOf(bits: number): number {
  return bits === 0 ? 0 : (~0 << (32 - bits)) >>> 0;
}

/** outer contains every address of inner. */
function covers(outer: Cidr, inner: Cidr): boolean {
  return outer.bits <= inner.bits && ((inner.base & maskOf(outer.bits)) >>> 0) === outer.base;
}

function overlaps(a: Cidr, b: Cidr): boolean {
  return covers(a, b) || covers(b, a);
}

/** The n-th host address of a network, e.g. 10.255.255.1. */
function hostAddress(cidr: string, n: number): string {
  const range = parseCidr(cidr);
  if (!range) return "";
  const value = (range.base + n) >>> 0;
  return [24, 16, 8, 0].map((shift) => (value >>> shift) & 255).join(".");
}
