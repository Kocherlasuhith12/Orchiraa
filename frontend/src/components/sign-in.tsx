"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { getHealth, getMe, register, RunError, signIn, signOut } from "@/lib/api";
import type { Me } from "@/lib/types";
import { Logo } from "./icons";

// Only paths inside this site, so a crafted link cannot send a fresh session elsewhere.
const safeNext = (value: string | null) => value && /^\/(?!\/)/.test(value) ? value : "/dashboard";

function problemText(error: unknown) {
  const detail = error instanceof RunError ? error.detail : null;
  if (detail?.code === "invalid_token") return "That token is not correct.";
  if (detail?.code === "invalid_credentials") return "That email or password is not correct.";
  if (detail?.code === "username_taken") return "An account with this email already exists. Sign in instead.";
  if (detail?.code === "weak_password") return "Use a password of 12 to 256 characters that differs from your email.";
  if (detail?.code === "registration_disabled") return "New accounts are switched off. Ask an admin to add you.";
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
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  // An existing session is offered, not followed: the visitor chooses to continue or to switch accounts.
  const [current, setCurrent] = useState<Me | null>(null);

  useEffect(() => {
    getHealth().then((health) => setRegistration(health.registration), () => {});
    getMe().then(setCurrent, () => {});
  }, []);

  async function switchAccount() {
    setBusy(true);
    try {
      await signOut();
      setCurrent(null);
    } catch {
      setProblem("Sign out failed. Try again.");
    }
    setBusy(false);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (mode === "register" && password !== confirm) return setProblem("The two passwords differ.");
    setBusy(true);
    setProblem("");
    try {
      if (mode === "register") await register(email.trim(), password);
      else await signIn(byToken ? { token: token.trim() } : { username: email.trim(), password });
      router.replace(next);
    } catch (error) {
      setProblem(problemText(error));
      setBusy(false);
    }
  }

  const ready = mode === "register" ? !!email.trim() && !!password && !!confirm
    : byToken ? !!token.trim() : !!email.trim() && !!password;
  const switchTo = (value: typeof mode) => { setMode(value); setProblem(""); setByToken(false); };

  return (
    <main className="glow grid min-h-screen place-items-center px-4 py-10">
      <div className="w-full max-w-[28rem] space-y-6">
        <Link href="/" className="flex items-center justify-center gap-2 text-ink no-underline">
          <Logo size={40} />
          <span className="text-3xl font-bold">Orchiraa</span>
        </Link>
        {current && (
          <section className="card space-y-3 p-6" aria-label="Signed in">
            <p>You are signed in as <strong className="break-all">{current.username ?? "the access token"}</strong>, {current.role}.</p>
            <div className="flex flex-wrap gap-2">
              <button type="button" className="primary flex-1" disabled={busy} onClick={() => router.replace(next)}>Continue</button>
              <button type="button" className="quiet flex-1" disabled={busy} onClick={switchAccount}>Use another account</button>
            </div>
          </section>
        )}
        <div className={`card space-y-3 p-6 ${current ? "hidden" : ""}`}>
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
          {mode === "register" && <p className="text-soft">Use your email and a password. You sign in with the same two later.</p>}
          {byToken ? <>
            <label htmlFor="token">Access token</label>
            <p className="text-soft">Use the ORCHIRAA_API_TOKEN value from the backend&apos;s .env file. It signs in as an admin.</p>
            <input id="token" type="password" autoComplete="current-password" value={token}
              onChange={(event) => setToken(event.target.value)} />
          </> : <>
            <label htmlFor="email">Email</label>
            <input id="email" type="email" autoComplete="email" inputMode="email" value={email} maxLength={254}
              placeholder="you@example.com" onChange={(event) => setEmail(event.target.value)} />
            <label htmlFor="password">Password</label>
            <input id="password" type="password" autoComplete={mode === "register" ? "new-password" : "current-password"}
              value={password} onChange={(event) => setPassword(event.target.value)} />
            {mode === "register" && <>
              <label htmlFor="confirm">Repeat the password</label>
              <input id="confirm" type="password" autoComplete="new-password" value={confirm}
                onChange={(event) => setConfirm(event.target.value)} />
              <p className="text-sm text-soft">12 to 256 characters, different from your email.</p>
            </>}
          </>}
          {problem && <p role="alert" className="text-alarm">{problem}</p>}
          <button type="submit" className="primary mt-2" disabled={busy || !ready}>
            {mode === "register" ? "Create account" : "Sign in"}
          </button>
          {mode === "sign-in" && (
            <button type="button" className="quiet" onClick={() => { setByToken(!byToken); setProblem(""); }}>
              {byToken ? "Use an email and password" : "Use the access token"}
            </button>
          )}
        </form>
        </div>
      </div>
    </main>
  );
}
