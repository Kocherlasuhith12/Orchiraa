"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { getBackend, listApprovals, RunError, signOut, type SystemStatus, type ToolInfo } from "@/lib/api";
import { can, type ApiError, type Me } from "@/lib/types";
import { Icon, Logo, type IconName } from "./icons";

type Backend = { status: SystemStatus; tools: ToolInfo[]; me: Me } | "checking" | "offline";

type Session = {
  backend: Backend;
  me: Me | null;
  /** May start runs, upload documents and decide approvals. Without an answer yet, the page offers them. */
  operate: boolean;
  admin: boolean;
  pending: number;
  refreshPending: () => void;
  /** Sends the browser to the sign-in page, and back here afterwards. */
  lock: () => void;
};

const SessionContext = createContext<Session | null>(null);

export function useSession() {
  const session = useContext(SessionContext);
  if (!session) throw new Error("useSession needs the app shell");
  return session;
}

export const needsSignIn = (error: unknown) =>
  error instanceof RunError && error.detail.code === "authentication_required";

export function errorDetail(error: unknown): ApiError {
  return error instanceof RunError ? error.detail
    : { code: "client_error", message: "The page could not read the backend's answer." };
}

export function backendText(backend: Backend) {
  if (backend === "checking") return "Checking the backend";
  if (backend === "offline") return "Backend offline. Start it on port 8000, then reload.";
  if (backend.status.provider_status !== "available") return "Backend running, but the model server is not answering";
  if (backend.status.model_status !== "installed") return `Model ${backend.status.model} is not installed`;
  const tools = backend.tools.filter((tool) => tool.available).length;
  return `Ready. ${backend.status.model}, ${tools} of ${backend.tools.length} tools available`;
}

const NAV: { group: string; items: { href: string; label: string; icon: IconName }[] }[] = [
  { group: "Work", items: [
    { href: "/dashboard", label: "Dashboard", icon: "dashboard" },
    { href: "/playground", label: "Playground", icon: "play" },
    { href: "/monitor", label: "Live monitor", icon: "pulse" },
    { href: "/evidence", label: "Evidence", icon: "evidence" },
    { href: "/report", label: "Reports", icon: "report" },
  ] },
  { group: "Build", items: [
    { href: "/builder", label: "Workflow builder", icon: "flow" },
    { href: "/agents", label: "Agent studio", icon: "agents" },
    { href: "/approvals", label: "Approvals", icon: "shield" },
  ] },
  { group: "Library", items: [
    { href: "/knowledge", label: "Knowledge base", icon: "book" },
    { href: "/tools", label: "Tool registry", icon: "wrench" },
    { href: "/history", label: "History", icon: "history" },
    { href: "/analytics", label: "Analytics", icon: "chart" },
    { href: "/settings", label: "Settings", icon: "settings" },
  ] },
];

function Navigation({ pending, onNavigate }: { pending: number; onNavigate: () => void }) {
  const path = usePathname();
  return (
    <nav aria-label="Main" className="space-y-5">
      {NAV.map(({ group, items }) => (
        <div key={group}>
          <p className="mb-1 px-3 text-xs font-semibold tracking-wider text-soft uppercase">{group}</p>
          <ul className="space-y-0.5">
            {items.map((item) => (
              <li key={item.href}>
                <Link href={item.href} className="nav-link" onClick={onNavigate}
                  aria-current={path === item.href ? "page" : undefined}>
                  <Icon name={item.icon} />
                  <span className="flex-1">{item.label}</span>
                  {item.href === "/approvals" && pending > 0 && (
                    <span className="chip" data-tone="alarm" data-testid="pending-count">{pending}</span>
                  )}
                </Link>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </nav>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [backend, setBackend] = useState<Backend>("checking");
  const [pending, setPending] = useState(0);
  const [open, setOpen] = useState(false);
  const [notice, setNotice] = useState("");

  const lock = useCallback(() => {
    const here = window.location.pathname + window.location.search;
    router.replace(`/sign-in?next=${encodeURIComponent(here)}`);
  }, [router]);

  useEffect(() => {
    getBackend().then(setBackend, (error) => needsSignIn(error) ? lock() : setBackend("offline"));
  }, [lock]);

  const signedIn = typeof backend === "object";
  const refreshPending = useCallback(() => {
    listApprovals("pending").then((items) => setPending(items.length), () => {});
  }, []);
  useEffect(() => {
    if (!signedIn) return;
    refreshPending();
    const timer = setInterval(refreshPending, 5000);
    return () => clearInterval(timer);
  }, [signedIn, refreshPending]);

  const me = signedIn ? backend.me : null;
  const session: Session = {
    backend, me, operate: !me || can(me, "operator"), admin: !!me && can(me, "admin"), pending, refreshPending, lock,
  };

  return (
    <SessionContext.Provider value={session}>
      <div className="min-h-screen lg:grid lg:grid-cols-[256px_minmax(0,1fr)]">
        <aside className={`no-print border-line bg-panel lg:sticky lg:top-0 lg:block lg:h-screen lg:overflow-y-auto lg:border-r ${
          open ? "block border-b" : "hidden"}`}>
          <div className="flex flex-col gap-6 p-4">
            <Link href="/" className="hidden items-center gap-2 text-ink no-underline lg:flex">
              <Logo />
              <span className="text-xl font-bold">Orchiraa</span>
            </Link>
            <Navigation pending={pending} onNavigate={() => setOpen(false)} />
          </div>
        </aside>
        <div className="min-w-0">
          <header className="no-print sticky top-0 z-10 flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line bg-panel/95 px-4 py-3 backdrop-blur sm:px-6">
            <button type="button" className="quiet lg:hidden" aria-expanded={open} aria-label="Menu"
              onClick={() => setOpen(!open)}>
              <Icon name="menu" />
            </button>
            <Link href="/" className="flex items-center gap-2 text-ink no-underline lg:hidden">
              <Logo size={28} />
              <span className="font-bold">Orchiraa</span>
            </Link>
            <p className="order-last flex w-full min-w-0 items-center gap-2 text-sm text-soft sm:order-none sm:w-auto sm:flex-1">
              <span className={`inline-block h-2.5 w-2.5 shrink-0 rounded-full ${
                signedIn && backend.status.provider_status === "available" ? "bg-accent"
                  : backend === "checking" ? "bg-line-strong" : "bg-alarm"}`} />
              <span data-testid="backend">{backendText(backend)}</span>
            </p>
            {me && <>
              <p className="ml-auto text-sm sm:ml-0" data-testid="account">{me.username ?? "Access token"}, {me.role}</p>
              <button type="button" className="quiet"
                onClick={() => signOut().then(() => router.replace("/sign-in"), () => setNotice("Sign out failed."))}>
                Sign out
              </button>
            </>}
          </header>
          {notice && <p role="alert" className="px-6 pt-4">{notice}</p>}
          <main className="mx-auto max-w-[1280px] space-y-6 px-4 py-6 sm:px-6">{children}</main>
        </div>
      </div>
    </SessionContext.Provider>
  );
}

export function PageHeader({ title, description, children }: { title: string; description?: string; children?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        <h1 className="text-2xl font-bold sm:text-3xl">{title}</h1>
        {description && <p className="mt-1 max-w-[70ch] text-soft">{description}</p>}
      </div>
      {children && <div className="no-print flex flex-wrap items-center gap-2">{children}</div>}
    </div>
  );
}

export function Panel({ title, children, actions, className = "" }: {
  title?: string; children: ReactNode; actions?: ReactNode; className?: string;
}) {
  return (
    <section className={`card p-5 ${className}`} aria-label={title}>
      {(title || actions) && (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          {title && <h2 className="text-lg font-bold">{title}</h2>}
          {actions}
        </div>
      )}
      {children}
    </section>
  );
}

export function Stat({ label, value, icon, tone }: { label: string; value: ReactNode; icon: IconName; tone?: "accent" | "alarm" }) {
  return (
    <div className="card flex items-center gap-4 p-4">
      <span className={`grid h-11 w-11 shrink-0 place-items-center rounded-lg ${
        tone === "alarm" ? "bg-alarm-wash text-alarm" : "bg-accent-wash text-accent"}`}>
        <Icon name={icon} size={22} />
      </span>
      <div className="min-w-0">
        <p className="stat-value">{value}</p>
        <p className="text-sm text-soft">{label}</p>
      </div>
    </div>
  );
}
