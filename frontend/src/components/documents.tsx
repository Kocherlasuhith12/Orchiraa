"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { deleteDocument, listDocuments, RunError, uploadDocument } from "@/lib/api";
import type { DocumentList, StoredDocument } from "@/lib/types";

const message = (error: unknown) =>
  error instanceof RunError ? error.detail.message : "The page could not read the backend's answer.";

function Row({ item, onDelete }: { item: StoredDocument; onDelete?: (item: StoredDocument) => void }) {
  const kind = item.kind === "run" ? "Earlier run" : item.media_type === "application/pdf" ? "PDF" : "Text";
  return (
    <li className="flex items-center gap-3 py-2">
      <span className="min-w-0 flex-1 truncate">{item.title}</span>
      <span className="shrink-0 text-soft">
        {kind}, {item.chunk_count} {item.chunk_count === 1 ? "passage" : "passages"}
        {!item.searchable && ", other embedding model"}
      </span>
      {onDelete && (
        <button type="button" className="quiet" aria-label={`Delete ${item.title}`} onClick={() => onDelete(item)}>
          Delete
        </button>
      )}
    </li>
  );
}

/** Uploaded documents and run memories. `version` changes when a run ends, which may add a memory. */
export function Documents({ version, editable = true }: { version: string; editable?: boolean }) {
  const [list, setList] = useState<DocumentList>();
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const input = useRef<HTMLInputElement>(null);

  const refresh = useCallback(() => listDocuments().then(setList, (error) => setProblem(message(error))), []);
  useEffect(() => void refresh(), [refresh, version]);

  async function upload(event: FormEvent) {
    event.preventDefault();
    if (!file) return;
    setBusy(true);
    setProblem("");
    try {
      await uploadDocument(file, title.trim() || file.name);
      setFile(null);
      setTitle("");
      if (input.current) input.current.value = "";
      await refresh();
    } catch (error) {
      setProblem(message(error));
    } finally {
      setBusy(false);
    }
  }

  async function remove(item: StoredDocument) {
    setProblem("");
    try {
      await deleteDocument(item.document_id);
      await refresh();
    } catch (error) {
      setProblem(message(error));
    }
  }

  if (!list) return problem ? <p role="alert">{problem}</p> : <p className="text-soft">Reading documents</p>;
  if (!list.enabled) {
    return <p className="text-soft">Documents are off. Set ORCHIRAA_EMBED_MODEL on the backend to turn them on.</p>;
  }
  const uploads = list.documents.filter((item) => item.kind === "upload");
  const memories = list.documents.filter((item) => item.kind === "run");
  const passages = list.documents.reduce((sum, item) => sum + item.chunk_count, 0);
  return (
    <div className="space-y-4">
      <dl className="grid grid-cols-3 gap-3" aria-label="Knowledge totals">
        {([["Documents", uploads.length], ["Remembered runs", memories.length], ["Passages", passages]] as const).map(([label, value]) => (
          <div key={label} className="rounded-lg border border-line bg-raised p-3">
            <dt className="text-sm text-soft">{label}</dt>
            <dd className="stat-value">{value}</dd>
          </div>
        ))}
      </dl>
      {editable && <form onSubmit={upload} className="flex flex-wrap items-center gap-3">
        <input ref={input} type="file" accept=".txt,.md,.markdown,.pdf,text/plain,text/markdown,application/pdf"
          aria-label="Document file" disabled={busy}
          onChange={(event) => { setFile(event.target.files?.[0] ?? null); setTitle(event.target.files?.[0]?.name ?? ""); }} />
        <input type="text" aria-label="Document title" placeholder="Title" maxLength={200} value={title}
          disabled={busy || !file} onChange={(event) => setTitle(event.target.value)} />
        <button type="submit" className="primary" disabled={busy || !file}>{busy ? "Reading" : "Upload"}</button>
      </form>}
      {problem && <p role="alert">{problem}</p>}
      <p className="text-soft">
        Research can search these with the document tools. Text, Markdown and text PDFs. Embedded by {list.embed_model}.
      </p>
      {uploads.length > 0
        ? <ul className="divide-y divide-line" aria-label="Documents">{uploads.map((item) =>
            <Row key={item.document_id} item={item} onDelete={editable ? remove : undefined} />)}</ul>
        : <p className="text-soft">No documents yet.</p>}
      {memories.length > 0 && (
        <>
          <h3 className="font-semibold">Remembered runs</h3>
          <ul className="divide-y divide-line" aria-label="Remembered runs">{memories.map((item) =>
            <Row key={item.document_id} item={item} onDelete={editable ? remove : undefined} />)}</ul>
        </>
      )}
    </div>
  );
}
