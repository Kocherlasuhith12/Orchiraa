import Link from "next/link";
import { Icon, Logo, type IconName } from "@/components/icons";

const FEATURES: [IconName, string, string][] = [
  ["agents", "Multi-agent orchestration", "A planner, supervisor, researcher, analyst, verifier and reporter share one traceable run."],
  ["evidence", "Evidence-backed results", "Every report section cites the tool results it rests on, and a reviewer checks each finding."],
  ["book", "Document intelligence", "Upload text, Markdown and PDF files. Research searches them next to the web and earlier runs."],
  ["flow", "Custom workflows", "Save templates that choose the tools, revisions, task limit and approval rule of a run."],
  ["pulse", "Live execution", "Watch each agent start and finish. Leave and come back: the run keeps going."],
  ["shield", "Human approval", "Pause a run before it calls tools, and approve or reject each request."],
];

const AGENTS: [string, string][] = [
  ["Planner", "Splits the objective into numbered tasks with completion criteria."],
  ["Supervisor", "Picks the next task and keeps the run inside its budgets."],
  ["Research", "Chooses read-only tool calls and summarizes what they return."],
  ["Analyst", "Turns a task's evidence into a cited finding with its limits."],
  ["Verification", "Checks each finding against its excerpts and asks for revisions."],
  ["Report", "Writes the final report from accepted findings, with citations."],
];

const JOURNEY = ["Define the objective", "Plan tasks", "Agents collaborate", "Verify findings", "Read the report", "Export it"];

const AUDIENCE: [string, string][] = [
  ["Students", "Research and study material"], ["Engineers", "Technology comparisons"],
  ["Founders", "Market and product research"], ["Analysts", "Data and report analysis"],
  ["Researchers", "Literature and document review"], ["Writers", "Topic research and planning"],
];

export default function Landing() {
  return (
    <div className="min-h-screen">
      <header className="mx-auto flex max-w-[1200px] flex-wrap items-center justify-between gap-4 px-4 py-5 sm:px-6">
        <Link href="/" className="flex items-center gap-2 text-ink no-underline">
          <Logo size={36} />
          <span className="text-2xl font-bold">Orchiraa</span>
        </Link>
        <nav aria-label="Start" className="flex flex-wrap items-center gap-2">
          <Link href="/sign-in" className="button-link quiet text-ink">Sign in</Link>
          <Link href="/dashboard" className="button-link primary">Open the dashboard</Link>
        </nav>
      </header>

      <main className="mx-auto max-w-[1200px] space-y-20 px-4 pt-10 pb-20 sm:px-6">
        <section className="grid items-center gap-10 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
          <div className="space-y-6">
            <p className="chip" data-tone="accent">Local-first research with a team of agents</p>
            <h1 className="text-4xl leading-tight font-bold sm:text-6xl">
              Multiple agents. <span className="brand-text">One intelligence.</span>
            </h1>
            <p className="max-w-[60ch] text-lg text-soft">
              Orchiraa plans, researches, analyses and verifies, then writes a report that cites its evidence. It runs on
              your own model server, and every step stays traceable.
            </p>
            <div className="flex flex-wrap gap-3">
              <Link href="/playground" className="button-link primary">
                Start a research run <Icon name="arrow" />
              </Link>
              <Link href="/sign-in" className="button-link quiet text-ink">Sign in or create an account</Link>
            </div>
          </div>
          <div className="card relative overflow-hidden p-6" aria-hidden="true">
            <div className="absolute -top-20 -right-20 h-64 w-64 rounded-full bg-accent opacity-20 blur-3xl" />
            <div className="absolute -bottom-24 -left-16 h-56 w-56 rounded-full bg-alarm opacity-20 blur-3xl" />
            <ol className="relative space-y-3">
              {AGENTS.map(([name], index) => (
                <li key={name} className="flex items-center gap-3 rounded-lg border border-line bg-raised px-4 py-3">
                  <span className={`grid h-8 w-8 place-items-center rounded-full text-sm font-bold ${
                    index < 4 ? "bg-ink text-panel" : index === 4 ? "bg-accent text-on-accent" : "border border-line-strong"}`}>
                    {index < 4 ? <Icon name="check" size={16} /> : index + 1}
                  </span>
                  <span className="font-semibold">{name}</span>
                  <span className="ml-auto text-sm text-soft">{index < 4 ? "Done" : index === 4 ? "Working" : "Waiting"}</span>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section aria-labelledby="features" className="space-y-6">
          <h2 id="features" className="text-3xl font-bold">What it does</h2>
          <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {FEATURES.map(([icon, title, text]) => (
              <li key={title} className="card space-y-2 p-5">
                <span className="grid h-11 w-11 place-items-center rounded-lg bg-accent-wash text-accent"><Icon name={icon} size={22} /></span>
                <h3 className="text-lg font-bold">{title}</h3>
                <p className="text-soft">{text}</p>
              </li>
            ))}
          </ul>
        </section>

        <section aria-labelledby="journey" className="space-y-6">
          <h2 id="journey" className="text-3xl font-bold">From idea to final report</h2>
          <ol className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
            {JOURNEY.map((step, index) => (
              <li key={step} className="card p-4">
                <span className="text-3xl font-bold text-accent">{index + 1}</span>
                <p className="mt-1 font-semibold">{step}</p>
              </li>
            ))}
          </ol>
        </section>

        <section aria-labelledby="agents" className="space-y-6">
          <h2 id="agents" className="text-3xl font-bold">The six agents</h2>
          <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {AGENTS.map(([name, text]) => (
              <li key={name} className="card p-5">
                <h3 className="font-bold">{name} agent</h3>
                <p className="mt-1 text-soft">{text}</p>
              </li>
            ))}
          </ul>
        </section>

        <section aria-labelledby="audience" className="space-y-6">
          <h2 id="audience" className="text-3xl font-bold">Who uses Orchiraa</h2>
          <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {AUDIENCE.map(([who, what]) => (
              <li key={who} className="card flex items-baseline justify-between gap-3 p-4">
                <span className="font-bold">{who}</span>
                <span className="text-right text-sm text-soft">{what}</span>
              </li>
            ))}
          </ul>
        </section>

        <section className="card flex flex-wrap items-center justify-between gap-4 p-8">
          <div>
            <h2 className="text-2xl font-bold">Ready to research?</h2>
            <p className="text-soft">Sign in, write an objective and watch the agents work.</p>
          </div>
          <Link href="/dashboard" className="button-link primary">Open the dashboard <Icon name="arrow" /></Link>
        </section>
      </main>
    </div>
  );
}
