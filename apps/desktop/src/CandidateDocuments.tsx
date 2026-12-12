import { invoke } from "@tauri-apps/api/core";
import { useState } from "react";
import type { components } from "../../../packages/contracts/api.generated";
import { importFieldLabels } from "./Imports";
import { dateTime, useResource } from "./workspace";

type S = components["schemas"];

export default function CandidateDocuments({
  candidateId,
}: {
  candidateId: string;
}) {
  const [selected, setSelected] = useState<string>();
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [problem, setProblem] = useState("");
  const documents = useResource<S["Document"][]>(
    `/v1/candidates/${candidateId}/documents`,
  );
  const detail = useResource<S["DocumentDetail"]>(
    selected
      ? `/v1/candidates/${candidateId}/documents/${selected}`
      : undefined,
  );

  async function save(document: S["Document"]) {
    setSaving(true);
    setMessage("");
    setProblem("");
    try {
      if (
        await invoke<boolean>("save_document_copy", {
          documentId: document.id,
          suggestedName: document.original_name || "Документ",
        })
      )
        setMessage("Копия оригинала сохранена.");
    } catch {
      setProblem("Не удалось сохранить оригинал документа.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="workspace-card editor">
      <h3>Документы</h3>
      {(documents.error || detail.error || problem) && (
        <p className="problem" role="alert">
          {documents.error || detail.error || problem}
        </p>
      )}
      {message && <p role="status">{message}</p>}
      {documents.data?.length === 0 && (
        <p>К карточке пока не прикреплены документы.</p>
      )}
      <ul className="record-list">
        {documents.data?.map((document) => (
          <li key={document.id}>
            <div className="panel-heading">
              <button
                className="quiet-button"
                aria-expanded={selected === document.id}
                onClick={() =>
                  setSelected(
                    selected === document.id ? undefined : document.id,
                  )
                }
              >
                {document.original_name || document.media_type}
              </button>
              {document.review_state === "confirmed" && (
                <button
                  className="quiet-button"
                  disabled={saving}
                  onClick={() => void save(document)}
                >
                  Сохранить копию
                </button>
              )}
            </div>
            <small>
              {dateTime(document.imported_at)} ·{" "}
              {Math.ceil(document.byte_size / 1024)} КБ ·{" "}
              {document.review_state === "confirmed"
                ? "Проверен"
                : document.review_state === "failed"
                  ? "Ошибка"
                  : "Ожидает проверки"}
            </small>
            {selected === document.id && detail.data && (
              <div className="inset-editor">
                <dl className="record-facts">
                  {Object.entries(detail.data.fields).map(([name, value]) =>
                    value == null ? null : (
                      <div key={name}>
                        <dt>{importFieldLabels[name] || name}</dt>
                        <dd>{String(value)}</dd>
                      </div>
                    ),
                  )}
                </dl>
                {!!detail.data.pages.some((page) => page.method === "ocr") && (
                  <p>
                    OCR ·{" "}
                    {detail.data.pages
                      .filter((page) => page.method === "ocr")
                      .map(
                        (page) =>
                          `стр. ${page.number}${page.confidence == null ? "" : `, ${page.confidence}%`}`,
                      )
                      .join(" · ")}
                  </p>
                )}
                {detail.data.text && (
                  <details>
                    <summary>Извлечённый текст</summary>
                    <pre className="preview-text">{detail.data.text}</pre>
                  </details>
                )}
              </div>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
