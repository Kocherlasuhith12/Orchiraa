import Link from "next/link";
import { Icon, type IconName } from "@/components/icons";
import { PageHeader } from "@/components/shell";

// Everything the five sidebar places do not open directly.
const GROUPS: { title: string; items: { href: string; label: string; icon: IconName; text: string }[] }[] = [
  { title: "Library", items: [
    { href: "/knowledge", label: "Knowledge base", icon: "book", text: "Documents the research agents can search." },
    { href: "/tools", label: "Tool registry", icon: "wrench", text: "Switch research tools on and off." },
    { href: "/agents", label: "Agent studio", icon: "agents", text: "Standing guidance for each agent." },
  ] },
  { title: "Runs in detail", items: [
    { href: "/playground", label: "Playground", icon: "play", text: "Start a run with every option." },
    { href: "/monitor", label: "Live monitor", icon: "pulse", text: "Follow one run step by step." },
    { href: "/evidence", label: "Evidence", icon: "evidence", text: "Every source a run collected." },
    { href: "/report", label: "Reports", icon: "report", text: "Read and download finished reports." },
    { href: "/analytics", label: "Analytics", icon: "chart", text: "Runs, durations and tokens over time." },
  ] },
];

export default function Resources() {
  return (
    <>
      <PageHeader title="Resources" description="Documents, tools, agents and every view of a run." />
      {GROUPS.map((group) => (
        <section key={group.title} aria-label={group.title}>
          <h2 className="mb-3 text-sm font-semibold text-soft">{group.title}</h2>
          <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {group.items.map((item) => (
              <li key={item.href}>
                <Link href={item.href} aria-label={item.label} aria-describedby={`about${item.href.replace("/", "-")}`}
                  className="card flex h-full items-start gap-3 p-4 text-ink no-underline hover:border-line-strong">
                  <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg border border-line bg-raised" aria-hidden="true">
                    <Icon name={item.icon} size={18} />
                  </span>
                  <span className="min-w-0">
                    <span className="block font-medium">{item.label}</span>
                    <span id={`about${item.href.replace("/", "-")}`} className="block text-sm text-soft">{item.text}</span>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </>
  );
}
