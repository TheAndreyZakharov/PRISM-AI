import { useState, type FormEvent } from "react";
import type { components } from "../../../packages/contracts/api.generated";
import { dateTime, formValue, useLocalWrite, useResource } from "./workspace";

type S = components["schemas"];
type Note = S["CandidateNote"];

export default function CandidateNotes({
  candidate,
}: {
  candidate: S["Candidate"];
}) {
  const [editor, setEditor] = useState<Note | "new">();
  const [cursor, setCursor] = useState<string>();
  const path = `/v1/candidates/${candidate.id}/notes` as const;
  const notes = useResource<{ items: Note[]; next_cursor: string | null }>(
    path,
    { cursor },
  );
  const { busy, error, write } = useLocalWrite();

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const body = {
      body: formValue(form, "body"),
      author: formValue(form, "author"),
      source: formValue(form, "source"),
    };
    function saved() {
      setEditor(undefined);
      setCursor(undefined);
      notes.refresh();
    }
    if (editor === "new") void write<Note>("POST", path, body, saved);
    else if (editor)
      void write<Note>(
        "PATCH",
        `${path}/${editor.id}`,
        { ...body, expected_revision: editor.revision },
        saved,
      );
  }

  return (
    <section className="workspace-card editor" aria-label="Заметки">
      <header className="panel-heading">
        <h3>Заметки</h3>
        {!candidate.archived_at && (
          <button className="quiet-button" onClick={() => setEditor("new")}>
            Добавить заметку
          </button>
        )}
      </header>
      {editor && (
        <form
          className="editor inset-editor"
          onSubmit={submit}
          key={editor === "new" ? "new" : editor.id}
        >
          <div className="form-grid">
            <label>
              Автор
              <input
                name="author"
                required
                defaultValue={editor === "new" ? "" : editor.author}
              />
            </label>
            <label>
              Источник
              <input
                name="source"
                required
                defaultValue={editor === "new" ? "" : editor.source}
              />
            </label>
          </div>
          <label>
            Заметка
            <textarea
              name="body"
              rows={4}
              required
              maxLength={10000}
              defaultValue={editor === "new" ? "" : editor.body}
            />
          </label>
          {error && (
            <p className="problem" role="alert">
              {error}
            </p>
          )}
          <div className="editor-actions">
            <button className="primary-button" disabled={busy}>
              Сохранить заметку
            </button>
            <button
              className="quiet-button"
              type="button"
              onClick={() => setEditor(undefined)}
            >
              Отмена
            </button>
          </div>
        </form>
      )}
      {notes.error && (
        <p className="problem" role="alert">
          {notes.error}
        </p>
      )}
      {notes.data?.items.length === 0 && <p>Заметок пока нет.</p>}
      <ul className="record-list">
        {notes.data?.items.map((note) => (
          <li key={note.id}>
            <header className="panel-heading">
              <small>
                {note.author} · {note.source} · {dateTime(note.updated_at)}
              </small>
              {!candidate.archived_at && (
                <button
                  className="quiet-button"
                  onClick={() => setEditor(note)}
                >
                  Редактировать
                </button>
              )}
            </header>
            <p>{note.body}</p>
          </li>
        ))}
      </ul>
      {(cursor || notes.data?.next_cursor) && (
        <div className="job-pagination">
          {cursor && (
            <button
              className="quiet-button"
              onClick={() => setCursor(undefined)}
            >
              К последним
            </button>
          )}
          {notes.data?.next_cursor && (
            <button
              className="quiet-button"
              onClick={() => setCursor(notes.data?.next_cursor ?? undefined)}
            >
              Ранее
            </button>
          )}
        </div>
      )}
    </section>
  );
}
