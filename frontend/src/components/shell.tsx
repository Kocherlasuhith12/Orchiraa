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

/** The model and its tools in a few words, for the sidebar. The full sentence is its tooltip. */
export function modelText(backend: Backend) {
  if (backend === "checking") return "Checking";
  if (backend === "offline") return "Backend offline";
  if (backend.status.provider_status !== "available") return "Model server down";
  if (backend.status.model_status !== "installed") return `${backend.status.model} missing`;
  const tools = backend.tools.filter((tool) => tool.available).length;
  return `${backend.status.model} · ${tools}/${backend.tools.length} tools`;
}

// Five places. Each also lights up for the screens it leads to.
const NAV: { href: string; label: string; icon: IconName; also: string[] }[] = [
  { href: "/dashboard", label: "Workspace", icon: "dashboard", also: [] },
  { href: "/history", label: "Runs", icon: "history", also: ["/monitor", "/evidence", "/report", "/playground"] },
  { href: "/builder", label: "Build", icon: "flow", also: [] },
  { href: "/approvals", label: "Approvals", icon: "shield", also: [] },
  { href: "/resources", label: "Resources", icon: "book", also: ["/knowledge", "/tools", "/agents", "/analytics"] },
];

function Navigation({ pending, onNavigate }: { pending: number; onNavigate: () => void }) {
  const path = usePathname();
  return (
    <nav aria-label="Main">
      <ul className="space-y-0.5">
        {NAV.map((item) => (
          <li key={item.href}>
            <Link href={item.href} className="nav-link" onClick={onNavigate}
              aria-current={path === item.href || item.also.includes(path) ? "page" : undefined}>
              <Icon name={item.icon} size={18} />
              <span className="flex-1">{item.label}</span>
              {item.href === "/approvals" && pending > 0 && (
                <span className="chip" data-tone="accent" data-testid="pending-count">{pending}</span>
              )}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}

function ModelChip({ backend, className = "" }: { backend: Backend; className?: string }) {
  const ready = typeof backend === "object" && backend.status.provider_status === "available"
    && backend.status.model_status === "installed";
  return (
    <p className={`items-center gap-2 rounded-xl border border-line bg-panel px-3 py-2 text-sm text-soft ${className}`}
      title={backendText(backend)}>
      <span className={`inline-block h-2 w-2 shrink-0 rounded-full ${ready ? "bg-ok"
        : backend === "checking" ? "bg-line-strong" : "bg-alarm"}`} />
      <span data-testid="backend" className="truncate">{modelText(backend)}</span>
    </p>
  );
}

/** The signed-in account under a small menu beside Settings. */
function Account({ me, onSignOut }: { me: Me; onSignOut: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="relative">
      <button type="button" className="icon-button" aria-label="Account" aria-expanded={open} title="Account"
        onClick={() => setOpen(!open)}>
        <span className="grid h-7 w-7 place-items-center rounded-full bg-accent-wash text-xs font-bold text-ink uppercase" aria-hidden="true">
          {(me.username ?? "T")[0]}
        </span>
      </button>
      {open && (
        <div className="card absolute right-0 bottom-12 z-20 w-56 space-y-2 p-3 shadow-xl">
          <p className="text-sm break-all" data-testid="account">{me.username ?? "Access token"}, {me.role}</p>
          <button type="button" className="quiet min-h-9! w-full text-sm" onClick={onSignOut}>Sign out</button>
        </div>
      )}
    </div>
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

  const path = usePathname();
  // The workspace uses the full width, for its run trace on the right.
  const wide = path === "/dashboard";
  // The sidebar's chip is short, so a backend that cannot answer is also explained above the page.
  const problem = backend === "offline" || (signedIn && (backend.status.provider_status !== "available"
    || backend.status.model_status !== "installed"));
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
            <Navigation pending={pending} onNavigate={() => setOpen(false)} />
            <div className="mt-auto space-y-2">
              <ModelChip backend={backend} className="hidden lg:flex" />
              <div className="flex items-center gap-1">
                <Link href="/settings" className="nav-link flex-1" onClick={() => setOpen(false)}
                  aria-current={path === "/settings" ? "page" : undefined}>
                  <Icon name="settings" size={18} /> Settings
                </Link>
                {me && <Account me={me} onSignOut={() => signOut().then(() => router.replace("/sign-in"),
                  () => setNotice("Sign out failed."))} />}
              </div>
            </div>
          </div>
        </aside>
        <div className="glow min-w-0">
          <header className={`no-print sticky top-0 z-10 flex flex-wrap items-center gap-x-3 gap-y-2 bg-ground/80 px-4 py-3 backdrop-blur sm:px-8 ${
            collapsed ? "" : "lg:hidden"}`}>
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
            <Link href="/" className="flex items-center gap-2 text-ink no-underline">
              <Logo size={26} />
              <span className="font-bold">Orchiraa</span>
            </Link>
            <ModelChip backend={backend} className={`flex min-w-0 rounded-full! py-1.5! ${collapsed ? "" : "lg:hidden"}`} />
          </header>
          {notice && <p role="alert" className="px-6 pt-4">{notice}</p>}
          {problem && (
            <p role="status" className="mx-4 mt-4 rounded-xl border border-alarm bg-alarm-wash px-4 py-2 text-sm sm:mx-8">
              {backendText(backend)}
            </p>
          )}
          <main className={wide ? "space-y-6 px-4 py-6 sm:px-6" : "mx-auto max-w-[1200px] space-y-6 px-4 py-6 sm:px-8"}>
            {children}
          </main>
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
