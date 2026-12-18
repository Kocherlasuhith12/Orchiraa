"use client";

import { Documents } from "@/components/documents";
import { PageHeader, Panel, useSession } from "@/components/shell";

export default function KnowledgeBase() {
  const { operate } = useSession();
  return (
    <>
      <PageHeader title="Knowledge base"
        description="Documents and earlier runs that research can search. Text, Markdown and text PDFs are cut into passages and embedded." />
      <Panel title="Documents and memory">
        <Documents version="knowledge" editable={operate} />
      </Panel>
    </>
  );
}
