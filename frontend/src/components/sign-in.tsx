"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { getHealth, register, RunError, signIn } from "@/lib/api";
import { Logo } from "./icons";

// Only paths inside this site, so a crafted link cannot send a fresh session elsewhere.
const safeNext = (value: string | null) => value && /^\/(?!\/)/.test(value) ? value : "/dashboard";

function problemText(error: unknown) {
  const detail = error instanceof RunError ? error.detail : null;
  if (detail?.code === "invalid_token") return "That token is not correct.";
  if (detail?.code === "invalid_credentials") return "That username or password is not correct.";
  if (detail?.code === "backend_unreachable") return "The backend did not answer. Start it on port 8000.";
  return detail?.message ?? "The page could not read the backend's answer.";
}

export function SignInPage() {
  const router = useRouter();
  const next = safeNext(useSearchParams().get("next"));
  const [mode, setMode] = useState<"sign-in" | "register">("sign-in");
  const [registration, setRegistration] = useState(false);
  const [byToken, setByToken] = useState(false);
  const [token, setToken] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => void getHealth().then((health) => setRegistration(health.registration), () => {}), []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (mode === "register" && password !== confirm) return setProblem("The two passwords differ.");
    setBusy(true);
    setProblem("");
    try {
      if (mode === "register") await register(username.trim(), password);
      else await signIn(byToken ? { token: token.trim() } : { username: username.trim(), password });
      router.replace(next);
    } catch (error) {
      setProblem(problemText(error));
      setBusy(false);
    }
  }

  const ready = mode === "register" ? !!username.trim() && !!password && !!confirm
    : byToken ? !!token.trim() : !!username.trim() && !!password;
  const switchTo = (value: typeof mode) => { setMode(value); setProblem(""); setByToken(false); };

  return (
    <main className="grid min-h-screen place-items-center px-4 py-10">
      <div className="w-full max-w-[28rem] space-y-6">
        <Link href="/" className="flex items-center justify-center gap-2 text-ink no-underline">
          <Logo size={40} />
          <span className="text-3xl font-bold">Orchiraa</span>
        </Link>
        <div className="card space-y-3 p-6">
          {registration && (
            <div className="grid grid-cols-2 gap-1 rounded-lg bg-raised p-1" role="group" aria-label="Choose">
              {(["sign-in", "register"] as const).map((value) => (
                <button key={value} type="button" aria-pressed={mode === value} onClick={() => switchTo(value)}
                  className={mode === value ? "primary" : ""}>
                  {value === "sign-in" ? "Sign in" : "Create account"}
                </button>
              ))}
            </div>
          )}
        <form onSubmit={submit} className="flex flex-col gap-3" aria-label={mode === "register" ? "Create account" : "Sign in"}>
          <h1 className="text-xl font-bold">{mode === "register" ? "Create your account" : "Sign in to your account"}</h1>
          {mode === "register" && <p className="text-soft">New accounts can read runs. An admin grants the operator role.</p>}
          {byToken ? <>
            <label htmlFor="token">Access token</label>
            <p className="text-soft">Use the ORCHIRAA_API_TOKEN value from the backend&apos;s .env file. It signs in as an admin.</p>
            <input id="token" type="password" autoComplete="current-password" value={token}
              onChange={(event) => setToken(event.target.value)} />
          </> : <>
            <label htmlFor="username">Username</label>
            <input id="username" autoComplete="username" value={username} maxLength={64}
              onChange={(event) => setUsername(event.target.value)} />
            <label htmlFor="password">Password</label>
            <input id="password" type="password" autoComplete={mode === "register" ? "new-password" : "current-password"}
              value={password} onChange={(event) => setPassword(event.target.value)} />
            {mode === "register" && <>
              <label htmlFor="confirm">Repeat the password</label>
              <input id="confirm" type="password" autoComplete="new-password" value={confirm}
                onChange={(event) => setConfirm(event.target.value)} />
              <p className="text-sm text-soft">12 to 256 characters, different from the username.</p>
            </>}
          </>}
          {problem && <p role="alert" className="text-alarm">{problem}</p>}
          <button type="submit" className="primary mt-2" disabled={busy || !ready}>
            {mode === "register" ? "Create account" : "Sign in"}
          </button>
          {mode === "sign-in" && (
            <button type="button" className="quiet" onClick={() => { setByToken(!byToken); setProblem(""); }}>
              {byToken ? "Use a username and password" : "Use the access token"}
            </button>
          )}
        </form>
        </div>
      </div>
    </main>
  );
}
