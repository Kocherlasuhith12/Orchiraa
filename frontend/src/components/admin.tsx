"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { changePassword, createUser, deleteUser, getAudit, listUsers, RunError, updateUser } from "@/lib/api";
import type { Account, AuditEvent, Me, Role } from "@/lib/types";

const ROLES: Role[] = ["viewer", "operator", "admin"];
const message = (error: unknown) =>
  error instanceof RunError ? error.detail.message : "The page could not read the backend's answer.";

/** Account administration. Every change ends that account's sessions on the server. */
export function Users() {
  const [users, setUsers] = useState<Account[]>([]);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<Role>("viewer");
  const [problem, setProblem] = useState("");

  const refresh = useCallback(() => listUsers().then(setUsers, (error) => setProblem(message(error))), []);
  useEffect(() => void refresh(), [refresh]);

  async function act(action: () => Promise<unknown>) {
    setProblem("");
    try {
      await action();
      await refresh();
    } catch (error) {
      setProblem(message(error));
    }
  }

  function create(event: FormEvent) {
    event.preventDefault();
    void act(async () => {
      await createUser(username.trim(), password, role);
      setUsername("");
      setPassword("");
    });
  }

  function reset(account: Account) {
    const next = window.prompt(`New password for ${account.username}, at least 12 characters`);
    if (next) void act(() => updateUser(account.user_id, { password: next }));
  }

  return (
    <div className="space-y-4">
      <form onSubmit={create} className="flex flex-wrap items-center gap-3" aria-label="New account">
        <input aria-label="Email" placeholder="Email" type="email" autoComplete="off" value={username} maxLength={254}
          onChange={(event) => setUsername(event.target.value)} />
        <input aria-label="Password" placeholder="Password, 12 or more characters" type="password"
          autoComplete="new-password" value={password} onChange={(event) => setPassword(event.target.value)} />
        <select aria-label="Role" value={role} onChange={(event) => setRole(event.target.value as Role)}>
          {ROLES.map((name) => <option key={name} value={name}>{name}</option>)}
        </select>
        <button type="submit" className="primary" disabled={!username.trim() || !password}>Add account</button>
      </form>
      {problem && <p role="alert">{problem}</p>}
      <p className="text-soft">Viewers read runs and documents. Operators also run research and manage documents.
        Admins also manage accounts and read the audit log.</p>
      {users.length === 0 ? <p className="text-soft">No accounts yet. The access token works as an admin.</p> : (
        <ul className="divide-y divide-line" aria-label="Accounts">
          {users.map((account) => (
            <li key={account.user_id} className="flex flex-wrap items-center gap-3 py-2">
              <span className="min-w-0 flex-1 truncate">{account.username}{account.disabled && " (disabled)"}</span>
              <select aria-label={`Role of ${account.username}`} value={account.role}
                onChange={(event) => void act(() => updateUser(account.user_id, { role: event.target.value as Role }))}>
                {ROLES.map((name) => <option key={name} value={name}>{name}</option>)}
              </select>
              <button type="button" className="quiet"
                onClick={() => void act(() => updateUser(account.user_id, { disabled: !account.disabled }))}>
                {account.disabled ? "Enable" : "Disable"}
              </button>
              <button type="button" className="quiet" onClick={() => reset(account)}>Reset password</button>
              <button type="button" className="quiet" aria-label={`Delete ${account.username}`}
                onClick={() => window.confirm(`Delete ${account.username}?`) && void act(() => deleteUser(account.user_id))}>
                Delete
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

const OUTCOME = { success: "", failure: "failed", denied: "denied" };

export function Audit() {
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [problem, setProblem] = useState("");
  const refresh = useCallback(() => getAudit().then(setEvents, (error) => setProblem(message(error))), []);
  useEffect(() => void refresh(), [refresh]);
  return (
    <div className="space-y-3">
      <button type="button" className="quiet" onClick={() => void refresh()}>Refresh</button>
      {problem && <p role="alert">{problem}</p>}
      <ul className="divide-y divide-line text-sm" aria-label="Audit log">
        {events.map((item) => (
          <li key={item.id} className="flex flex-wrap gap-x-3 py-1" data-outcome={item.outcome}>
            <span className="text-soft tabular-nums">
              {new Date(item.at).toLocaleString([], { dateStyle: "short", timeStyle: "medium" })}
            </span>
            <span className="font-semibold">{item.event} {OUTCOME[item.outcome]}</span>
            <span>{item.actor ?? "unknown"}</span>
            {item.target && <span className="truncate text-soft">{item.target}</span>}
            {item.client && <span className="text-soft">from {item.client}</span>}
          </li>
        ))}
      </ul>
    </div>
  );
}

export function Password({ me }: { me: Me }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [result, setResult] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    try {
      await changePassword(current, next);
      setCurrent("");
      setNext("");
      setResult("Password changed. Your other sessions were signed out.");
    } catch (error) {
      setResult(message(error));
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-wrap items-center gap-3" aria-label="Change password">
      <input type="text" autoComplete="username" value={me.username ?? ""} readOnly hidden />
      <input aria-label="Current password" type="password" autoComplete="current-password" value={current}
        onChange={(event) => setCurrent(event.target.value)} />
      <input aria-label="New password" type="password" autoComplete="new-password" value={next}
        onChange={(event) => setNext(event.target.value)} />
      <button type="submit" className="primary" disabled={!current || !next}>Change password</button>
      {result && <p role="status">{result}</p>}
    </form>
  );
}
