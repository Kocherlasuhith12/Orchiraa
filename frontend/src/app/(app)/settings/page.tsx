"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Audit, Password, Users } from "@/components/admin";
import { PageHeader, Panel, useSession } from "@/components/shell";
import { signOutEverywhere } from "@/lib/api";

const ROLE_TEXT = {
  viewer: "You can read runs, reports, evidence and documents.",
  operator: "You can also start and cancel your own runs, upload your own documents and decide approvals for your runs. Only you and admins see them.",
  admin: "You can also see everyone's runs and documents, manage templates, tools and accounts, set agent guidance and read the audit log.",
};

export default function Settings() {
  const router = useRouter();
  const { backend, me, admin } = useSession();
  const [notice, setNotice] = useState("");
  const status = typeof backend === "object" ? backend.status : null;

  return (
    <>
      <PageHeader title="Settings" description="Model, account and workspace settings." />
      <div className="grid items-start gap-6 lg:grid-cols-2">
        <Panel title="Model">
          {status ? (
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2">
              <dt className="text-soft">Provider</dt><dd>{status.provider === "openai_compatible" ? "OpenAI-compatible server" : "Ollama"}</dd>
              <dt className="text-soft">Model</dt><dd className="font-mono">{status.model}</dd>
              <dt className="text-soft">Server</dt><dd>{status.provider_status}</dd>
              <dt className="text-soft">Model installed</dt><dd>{status.model_status}</dd>
            </dl>
          ) : <p className="text-soft">Reading the backend</p>}
          <p className="mt-3 text-sm text-soft">
            The backend chooses its provider and model at startup, from ORCHIRAA_PROVIDER and ORCHIRAA_MODEL. Change them in its
            .env file and restart it.
          </p>
        </Panel>
        <Panel title="Your account">
          {me && <>
            <p><strong>{me.username ?? "Access token"}</strong>, {me.role}</p>
            <p className="mt-1 text-soft">{ROLE_TEXT[me.role]}</p>
            <button type="button" className="quiet mt-4"
              onClick={() => signOutEverywhere().then(() => router.replace("/sign-in"), () => setNotice("Signing out everywhere failed."))}>
              Sign out everywhere
            </button>
            {notice && <p role="alert">{notice}</p>}
          </>}
        </Panel>
        {me?.kind === "user" && <Panel title="Your password"><Password me={me} /></Panel>}
      </div>
      {admin && <>
        <Panel title="Accounts"><Users /></Panel>
        <Panel title="Audit log"><Audit /></Panel>
      </>}
    </>
  );
}
