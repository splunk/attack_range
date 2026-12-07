import { useEffect, useState, type FormEvent, type KeyboardEvent, type ReactNode } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import {
  AlertTriangle,
  ArrowRight,
  Eye,
  EyeOff,
  HardDrive,
  KeyRound,
  Layers,
  Loader2,
  Server,
  User,
} from "lucide-react";

import { useAuth } from "@/auth/AuthContext";
import { Brand } from "@/components/ui/Brand";
import { Button } from "@/components/ui/Button";
import { controlClass } from "@/components/ui/Field";
import { Notice } from "@/components/ui/Notice";
import { cn } from "@/lib/cn";

export function LoginPage() {
  const { apiKey, expired, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from;
  const destination = from && from !== "/login" ? from : "/";
  const [user, setUser] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [capsLock, setCapsLock] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  useEffect(() => {
    document.title = "Sign in · Attack Range";
  }, []);

  if (apiKey) return <Navigate to={destination} replace />;

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setPending(true);
    setError(null);
    try {
      await login(user.trim(), password);
      navigate(destination, { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not sign in.");
    } finally {
      setPending(false);
    }
  }

  function trackCapsLock(event: KeyboardEvent<HTMLInputElement>) {
    setCapsLock(event.getModifierState("CapsLock"));
  }

  return (
    <div className="grid min-h-screen bg-canvas lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
      <Showcase />

      <main className="relative flex items-center justify-center px-6 py-12">
        <div className="w-full max-w-[400px]">
          <div className="mb-10 lg:hidden">
            <Brand />
          </div>

          <h1 className="text-2xl font-semibold tracking-tight text-ink">Welcome back</h1>
          <p className="mt-2 text-sm leading-6 text-muted">
            Sign in with the user name and password you set with{" "}
            <code className="rounded border border-line bg-card px-1.5 py-0.5 font-mono text-xs text-ink">
              attack-range init
            </code>
            .
          </p>

          <form onSubmit={onSubmit} className="mt-8 rounded-xl border border-line bg-card/60 p-6 shadow-2xl shadow-black/30">
            <div className="flex flex-col gap-5">
              {expired ? (
                <Notice title="Your session ended" tone="warning">
                  The API key in this browser is no longer valid. Sign in again to continue.
                </Notice>
              ) : null}
              {error ? (
                <Notice title="Could not sign in" tone="error">
                  {error}
                </Notice>
              ) : null}

              <LabeledInput label="User name" icon={<User className="h-4 w-4" />}>
                <input
                  value={user}
                  onChange={(event) => setUser(event.target.value)}
                  autoComplete="username"
                  autoCapitalize="off"
                  spellCheck={false}
                  autoFocus
                  required
                  className={cn(controlClass, "h-10 pl-9")}
                />
              </LabeledInput>

              <LabeledInput
                label="Password"
                icon={<KeyRound className="h-4 w-4" />}
                hint={
                  capsLock ? (
                    <span className="flex items-center gap-1.5 text-amber-300">
                      <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                      Caps Lock is on
                    </span>
                  ) : null
                }
              >
                <input
                  type={showPassword ? "text" : "password"}
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  onKeyDown={trackCapsLock}
                  onKeyUp={trackCapsLock}
                  autoComplete="current-password"
                  required
                  className={cn(controlClass, "h-10 pl-9 pr-10")}
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((shown) => !shown)}
                  className="absolute inset-y-0 right-0 grid w-10 place-items-center rounded-r-md text-muted hover:text-ink"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  aria-pressed={showPassword}
                >
                  {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </LabeledInput>

              <Button type="submit" disabled={pending || !user.trim() || !password} className="mt-1 h-10 w-full">
                {pending ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                    Signing in…
                  </>
                ) : (
                  <>
                    Sign in
                    <ArrowRight className="h-4 w-4" aria-hidden="true" />
                  </>
                )}
              </Button>
            </div>
          </form>

          <p className="mt-6 text-center text-xs leading-5 text-muted">
            Forgot the password? Run{" "}
            <code className="font-mono text-ink">attack-range init</code> on the API host to set a new one. It
            is refused while a range is built.
          </p>
        </div>
      </main>
    </div>
  );
}

function LabeledInput({
  label,
  icon,
  hint,
  children,
}: {
  label: string;
  icon: ReactNode;
  hint?: ReactNode;
  children: ReactNode;
}) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-sm font-medium text-ink">{label}</span>
      <span className="relative block">
        <span className="pointer-events-none absolute inset-y-0 left-0 grid w-9 place-items-center text-muted" aria-hidden="true">
          {icon}
        </span>
        {children}
      </span>
      {hint ? <span className="mt-1.5 block text-xs">{hint}</span> : null}
    </label>
  );
}

const FEATURES = [
  { icon: Server, title: "Ranges", text: "Build, follow, update and destroy lab environments." },
  { icon: Layers, title: "Templates", text: "Start from shipped templates or save your own." },
  { icon: HardDrive, title: "Images", text: "Upload Windows VHDs to Azure as managed images." },
];

function Showcase() {
  return (
    <section className="relative hidden overflow-hidden border-r border-line bg-sidebar lg:flex lg:flex-col lg:justify-between lg:p-12">
      {/* Grid backdrop, faded toward the edges, with a soft brand glow. */}
      <div
        className="pointer-events-none absolute inset-0 opacity-[0.35] [background-image:linear-gradient(to_right,#273244_1px,transparent_1px),linear-gradient(to_bottom,#273244_1px,transparent_1px)] [background-size:40px_40px] [mask-image:radial-gradient(ellipse_at_center,black_30%,transparent_75%)]"
        aria-hidden="true"
      />
      <div
        className="pointer-events-none absolute -left-32 top-1/3 h-96 w-96 rounded-full bg-primary/20 blur-3xl"
        aria-hidden="true"
      />

      <div className="relative">
        <Brand />
      </div>

      <div className="relative">
        <p className="text-xs font-medium uppercase tracking-[0.16em] text-primary">Splunk Attack Range</p>
        <h2 className="mt-3 max-w-lg text-4xl font-semibold leading-tight tracking-tight text-ink">
          Lab infrastructure for detection development.
        </h2>
        <p className="mt-4 max-w-md text-sm leading-6 text-muted">
          Stand up a small network, simulate attacks against it and collect the telemetry in Splunk.
        </p>

        <Topology />

        <ul className="mt-10 grid max-w-lg gap-4">
          {FEATURES.map(({ icon: Icon, title, text }) => (
            <li key={title} className="flex items-start gap-3">
              <span className="grid h-8 w-8 shrink-0 place-items-center rounded-md border border-line bg-card text-primary">
                <Icon className="h-4 w-4" aria-hidden="true" />
              </span>
              <span>
                <span className="block text-sm font-medium text-ink">{title}</span>
                <span className="block text-sm text-muted">{text}</span>
              </span>
            </li>
          ))}
        </ul>
      </div>

      <p className="relative text-xs text-muted">
        This console talks to the Attack Range API. Ranges and templates live on the API host.
      </p>
    </section>
  );
}

/** A small, decorative picture of a range: attacker, perimeter, and the lab behind it. */
function Topology() {
  const hosts = [
    { y: 28, label: "splunk" },
    { y: 76, label: "win-dc" },
    { y: 124, label: "win" },
  ];
  return (
    <svg viewBox="0 0 420 152" className="mt-10 w-full max-w-lg" aria-hidden="true">
      {hosts.map((host) => (
        <path
          key={host.label}
          d={`M 196 76 C 240 76, 240 ${host.y}, 284 ${host.y}`}
          fill="none"
          stroke="#00A76F"
          strokeOpacity="0.55"
          strokeWidth="1.5"
          strokeDasharray="4 4"
          className="motion-safe:animate-[dash_1.2s_linear_infinite]"
        />
      ))}
      <line
        x1="100"
        y1="76"
        x2="164"
        y2="76"
        stroke="#FFAB00"
        strokeOpacity="0.7"
        strokeWidth="1.5"
        strokeDasharray="4 4"
        className="motion-safe:animate-[dash_1.2s_linear_infinite]"
      />

      <Node x={10} y={58} width={90} label="attacker" tone="accent" />

      <g>
        <rect x="164" y="56" width="32" height="40" rx="6" fill="#161E2E" stroke="#273244" />
        <path
          d="M180 66 l7 3 v6 c0 5 -3 8 -7 10 c-4 -2 -7 -5 -7 -10 v-6 z"
          fill="none"
          stroke="#00A76F"
          strokeWidth="1.5"
          strokeLinejoin="round"
        />
        <text x="180" y="112" textAnchor="middle" className="fill-[#9CA3AF] text-[10px]">
          perimeter
        </text>
      </g>

      {hosts.map((host) => (
        <Node key={host.label} x={284} y={host.y - 14} width={116} label={host.label} tone="primary" />
      ))}
    </svg>
  );
}

function Node({
  x,
  y,
  width,
  label,
  tone,
}: {
  x: number;
  y: number;
  width: number;
  label: string;
  tone: "primary" | "accent";
}) {
  const color = tone === "primary" ? "#00A76F" : "#FFAB00";
  return (
    <g>
      <rect x={x} y={y} width={width} height="28" rx="6" fill="#161E2E" stroke="#273244" />
      <circle cx={x + 14} cy={y + 14} r="3.5" fill={color} />
      <text x={x + 26} y={y + 18} className="fill-[#F9FAFB] font-mono text-[11px]">
        {label}
      </text>
    </g>
  );
}
