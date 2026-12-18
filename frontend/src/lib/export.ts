import { toolLabel } from "./run";
import type { Evidence, Report } from "./types";

// Model and retrieved text is untrusted: keep it from forming Markdown links, images or HTML.
const plain = (text: string) => text.replace(/[\\`*_[\]<>!#|]/g, (character) => `\\${character}`);

/** The report as Markdown, with numbered citations and the evidence they point to. */
export function reportMarkdown(report: Report, evidence: Evidence[], objective?: string): string {
  const numbers = new Map(evidence.map((item, index) => [item.evidence_id, index + 1]));
  const cite = (ids: string[]) => ids.map((id) => `[${numbers.get(id) ?? "?"}]`).join("");
  const caveats = [...new Set([...report.limitations, ...report.review_limitations])];
  const lines = [`# ${plain(report.title)}`, ""];
  if (objective) lines.push(`Objective: ${plain(objective)}`, "");
  lines.push(plain(report.executive_summary), "");
  for (const section of report.sections) {
    lines.push(`## ${plain(section.heading)}`, "", `${plain(section.content)} ${cite(section.evidence_ids)}`, "");
  }
  lines.push("## Key findings", "", ...report.key_findings.map((text) => `- ${plain(text)}`), "");
  lines.push("## Conclusion", "", plain(report.conclusion), "");
  lines.push("## Limitations", "", ...caveats.map((text) => `- ${plain(text)}`), "");
  lines.push("## Evidence", "");
  for (const item of evidence) {
    const address = item.source_url && /^https?:\/\//i.test(item.source_url) ? ` <${item.source_url.replace(/[<>\s]/g, "")}>` : "";
    lines.push(`${numbers.get(item.evidence_id)}. ${plain(item.source_title)} (${toolLabel(item.source_type)}, task ${item.task_id})${address}`,
      "", `   > ${plain(item.excerpt).replace(/\n/g, "\n   > ")}`, "");
  }
  lines.push("A local model wrote this report. Check important facts against the evidence.", "");
  return lines.join("\n");
}

export function download(name: string, text: string, type = "text/markdown") {
  const url = URL.createObjectURL(new Blob([text], { type: `${type};charset=utf-8` }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  URL.revokeObjectURL(url);
}

export const fileName = (title: string) =>
  (title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 60) || "report") + ".md";
