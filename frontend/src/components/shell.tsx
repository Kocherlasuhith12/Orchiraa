"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useState, useSyncExternalStore, type ReactNode } from "react";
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
          <p className="mb-1 px-3 text-xs font-semibold text-soft">{group}</p>
          <ul className="space-y-0.5">
            {items.map((item) => (
              <li key={item.href}>
                <Link href={item.href} className="nav-link" onClick={onNavigate}
                  aria-current={path === item.href ? "page" : undefined}>
                  <Icon name={item.icon} size={18} />
                  <span className="flex-1">{item.label}</span>
                  {item.href === "/approvals" && pending > 0 && (
                    <span className="chip" data-tone="accent" data-testid="pending-count">{pending}</span>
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

// Whether the sidebar is closed on wide screens, remembered in this browser.
const SIDEBAR = "orchiraa.sidebar";
const sidebarListeners = new Set<() => void>();
function subscribeSidebar(listener: () => void) {
  sidebarListeners.add(listener);
  window.addEventListener("storage", listener);
  return () => { sidebarListeners.delete(listener); window.removeEventListener("storage", listener); };
}
const sidebarClosed = () => localStorage.getItem(SIDEBAR) === "closed";
function setSidebarClosed(closed: boolean) {
  localStorage.setItem(SIDEBAR, closed ? "closed" : "open");
  sidebarListeners.forEach((listener) => listener());
}

export function Shell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [backend, setBackend] = useState<Backend>("checking");
  const [pending, setPending] = useState(0);
  const [open, setOpen] = useState(false);
  const collapsed = useSyncExternalStore(subscribeSidebar, sidebarClosed, () => false);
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
      <div className="min-h-screen lg:grid lg:grid-cols-[auto_minmax(0,1fr)]">
        <aside id="sidebar" data-collapsed={collapsed}
          className={`sidebar no-print border-line bg-sidebar lg:sticky lg:top-0 lg:block lg:h-screen lg:overflow-x-hidden lg:overflow-y-auto lg:border-r ${
          open ? "block border-b" : "hidden"}`}>
          <div className="flex min-h-full flex-col gap-5 p-4 lg:w-[260px]">
            <div className="hidden items-center justify-between gap-2 lg:flex">
              <Link href="/" className="flex items-center gap-2.5 px-1.5 text-ink no-underline">
                <Logo size={28} />
                <span className="text-lg font-bold tracking-tight">Orchiraa</span>
              </Link>
              <button type="button" className="icon-button" aria-label="Close sidebar" aria-controls="sidebar"
                aria-expanded={!collapsed} title="Close sidebar" onClick={() => setSidebarClosed(true)}>
                <Icon name="sidebar" size={20} />
              </button>
            </div>
            <Link href="/playground" className="button-link primary justify-center" onClick={() => setOpen(false)}>
              <Icon name="plus" size={16} /> New research
            </Link>
            <Navigation pending={pending} onNavigate={() => setOpen(false)} />
            {me && (
              <div className="mt-auto flex flex-wrap items-center gap-3 rounded-2xl border border-line p-3">
                <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-accent-wash text-sm font-bold uppercase" aria-hidden="true">
                  {(me.username ?? "T")[0]}
                </span>
                <p className="min-w-0 flex-1 text-sm break-all" data-testid="account">
                  {me.username ?? "Access token"}, {me.role}
                </p>
                <button type="button" className="quiet min-h-9! w-full text-sm"
                  onClick={() => signOut().then(() => router.replace("/sign-in"), () => setNotice("Sign out failed."))}>
                  Sign out
                </button>
              </div>
            )}
          </div>
        </aside>
        <div className="glow min-w-0">
          <header className="no-print sticky top-0 z-10 flex flex-wrap items-center gap-x-3 gap-y-2 bg-ground/80 px-4 py-3 backdrop-blur sm:px-8">
            <button type="button" className="quiet lg:hidden" aria-expanded={open} aria-label="Menu"
              onClick={() => setOpen(!open)}>
              <Icon name="menu" />
            </button>
            {collapsed && (
              <button type="button" className="icon-button hidden lg:grid" aria-label="Open sidebar" aria-controls="sidebar"
                aria-expanded={false} title="Open sidebar" onClick={() => setSidebarClosed(false)}>
                <Icon name="sidebar" size={20} />
              </button>
            )}
            <Link href="/" className={`flex items-center gap-2 text-ink no-underline ${collapsed ? "" : "lg:hidden"}`}>
              <Logo size={26} />
              <span className="font-bold">Orchiraa</span>
            </Link>
            <p className="flex min-w-0 items-center gap-2 rounded-full border border-line bg-panel px-3 py-1.5 text-sm text-soft">
              <span className={`inline-block h-2 w-2 shrink-0 rounded-full ${
                signedIn && backend.status.provider_status === "available" ? "bg-ok"
                  : backend === "checking" ? "bg-line-strong" : "bg-alarm"}`} />
              <span data-testid="backend" className="truncate">{backendText(backend)}</span>
            </p>
          </header>
          {notice && <p role="alert" className="px-6 pt-4">{notice}</p>}
          <main className="mx-auto max-w-[1200px] space-y-6 px-4 py-6 sm:px-8">{children}</main>
        </div>
      </div>
    </SessionContext.Provider>
  );
}

export function PageHeader({ title, description, children }: { title: string; description?: string; children?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">{title}</h1>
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
          {title && <h2 className="text-base font-semibold">{title}</h2>}
          {actions}
        </div>
      )}
      {children}
    </section>
  );
}

export function Stat({ label, value, icon, tone, note }: {
  label: string; value: ReactNode; icon: IconName; tone?: "accent" | "alarm"; note?: string;
}) {
  return (
    <div className="card flex flex-col gap-1.5 px-5 py-4">
      <p className="flex items-center gap-2 text-sm text-soft"><Icon name={icon} size={16} />{label}</p>
      <p className={`stat-value ${tone === "alarm" ? "text-alarm" : ""}`}>{value}</p>
      {note && <p className="text-xs text-soft">{note}</p>}
    </div>
  );
}
