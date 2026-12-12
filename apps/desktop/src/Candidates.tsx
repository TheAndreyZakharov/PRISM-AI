import { useEffect, useState, type FormEvent } from "react";
import type { components } from "../../../packages/contracts/api.generated";
import Applications, { stageLabels } from "./Applications";
import CandidateNotes from "./CandidateNotes";
import CandidateDocuments from "./CandidateDocuments";
import EntityPicker from "./EntityPicker";
import { useJob } from "./Imports";
import ListActions from "./ListActions";
import { RecordExport } from "./Settings";
import Tasks from "./Tasks";
import {
  dateTime,
  applicationDates,
  formValue,
  localTimeInput,
  useLocalWrite,
  useResource,
} from "./workspace";

type S = components["schemas"];
type Candidate = S["Candidate"];
type Page<T> = { items: T[]; next_cursor: string | null };

function CandidateForm({
  record,
  saved,
  cancel,
}: {
  record?: Candidate;
  saved: (candidate: Candidate) => void;
  cancel: () => void;
}) {
  const { busy, error, write } = useLocalWrite();
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    void write<Candidate>(
      record ? "PATCH" : "POST",
      record ? `/v1/candidates/${record.id}` : "/v1/candidates",
      {
        display_name: formValue(fields, "display_name"),
        source: formValue(fields, "source"),
        email: formValue(fields, "email") || null,
        phone: formValue(fields, "phone") || null,
        processing_basis: formValue(fields, "processing_basis") || null,
      } satisfies S["CandidateInput"],
      saved,
    );
  }
  return (
    <form className="workspace-card editor" onSubmit={submit}>
      <h2>{record ? "Редактирование кандидата" : "Новый кандидат"}</h2>
      <div className="form-grid">
        <label>
          Имя
          <input
            name="display_name"
            defaultValue={record?.display_name}
            required
          />
        </label>
        <label>
          Источник
          <input name="source" defaultValue={record?.source} required />
        </label>
        <label>
          Электронная почта
          <input name="email" type="email" defaultValue={record?.email ?? ""} />
        </label>
        <label>
          Телефон
          <input name="phone" type="tel" defaultValue={record?.phone ?? ""} />
        </label>
      </div>
      <label>
        Основание обработки данных
        <textarea
          name="processing_basis"
          rows={2}
          defaultValue={record?.processing_basis ?? ""}
        />
      </label>
      {error && (
        <p className="problem" role="alert">
          {error}
        </p>
      )}
      <div className="editor-actions">
        <button className="primary-button" disabled={busy}>
          {record ? "Сохранить" : "Создать кандидата"}
        </button>
        <button type="button" className="quiet-button" onClick={cancel}>
          Отмена
        </button>
      </div>
    </form>
  );
}

function Contacts({ candidate }: { candidate: Candidate }) {
  const [adding, setAdding] = useState(false);
  const [when, setWhen] = useState(() => localTimeInput());
  const [cursor, setCursor] = useState<string>();
  const contacts = useResource<Page<S["Contact"]>>(
    `/v1/candidates/${candidate.id}/contacts`,
    { cursor },
  );
  const applications = useResource<Page<S["Application"]>>(
    adding ? "/v1/applications" : undefined,
    { candidate_id: candidate.id, limit: 100 },
  );
  const { busy, error, write } = useLocalWrite();

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    void write<S["Contact"]>(
      "POST",
      `/v1/candidates/${candidate.id}/contacts`,
      {
        application_id: formValue(data, "application_id") || null,
        channel: formValue(data, "channel"),
        kind: formValue(data, "kind"),
        occurred_at: new Date(formValue(data, "occurred_at")).toISOString(),
        summary: formValue(data, "summary"),
      } satisfies S["ContactInput"],
      () => {
        setAdding(false);
        setCursor(undefined);
        contacts.refresh();
      },
    );
  }
  return (
    <section className="linked-workspace" aria-label="Контакты">
      <header className="panel-heading">
        <h3>Контакты</h3>
        {!candidate.archived_at && (
          <button
            className="quiet-button"
            onClick={() => {
              setWhen(localTimeInput());
              setAdding(true);
            }}
          >
            Добавить контакт
          </button>
        )}
      </header>
      {adding && (
        <form className="workspace-card editor" onSubmit={submit}>
          <div className="form-grid">
            <label>
              Канал
              <select name="channel" required>
                <option>Телефон</option>
                <option>Электронная почта</option>
                <option>Мессенджер</option>
                <option>Встреча</option>
                <option>Другое</option>
              </select>
            </label>
            <label>
              Тип контакта
              <input
                name="kind"
                required
                placeholder="Например, первый звонок"
              />
            </label>
            <label>
              Дата контакта
              <input
                name="occurred_at"
                type="datetime-local"
                step="1"
                required
                defaultValue={when}
              />
            </label>
            <label>
              Связанная заявка
              <select name="application_id">
                <option value="">Без заявки</option>
                {applications.data?.items.map((item) => (
                  <ContactApplicationOption key={item.id} application={item} />
                ))}
              </select>
            </label>
          </div>
          <label>
            Итог контакта
            <textarea name="summary" rows={2} maxLength={10000} />
          </label>
          {(error || applications.error) && (
            <p className="problem" role="alert">
              {error || applications.error}
            </p>
          )}
          <div className="editor-actions">
            <button className="primary-button" disabled={busy}>
              Сохранить контакт
            </button>
            <button
              className="quiet-button"
              type="button"
              onClick={() => setAdding(false)}
            >
              Отмена
            </button>
          </div>
        </form>
      )}
      {contacts.error && (
        <p className="problem" role="alert">
          {contacts.error}
        </p>
      )}
      {contacts.data?.items.length === 0 && (
        <p>Записей о контактах пока нет.</p>
      )}
      <ul className="record-list">
        {contacts.data?.items.map((contact) => (
          <li key={contact.id}>
            <strong>
              {contact.kind} · {contact.channel}
            </strong>
            <small>
              {dateTime(contact.occurred_at)} · {contact.operator}
            </small>
            {contact.summary && <p>{contact.summary}</p>}
          </li>
        ))}
      </ul>
      {(cursor || contacts.data?.next_cursor) && (
        <div className="job-pagination">
          {cursor && (
            <button
              className="quiet-button"
              onClick={() => setCursor(undefined)}
            >
              К последним
            </button>
          )}
          {contacts.data?.next_cursor && (
            <button
              className="quiet-button"
              onClick={() => setCursor(contacts.data?.next_cursor ?? undefined)}
            >
              Ранее
            </button>
          )}
        </div>
      )}
    </section>
  );
}

function ContactApplicationOption({
  application,
}: {
  application: S["Application"];
}) {
  return (
    <option value={application.id}>
      {application.vacancy_title ?? dateTime(application.applied_at)}
    </option>
  );
}

function CandidateDetails({
  id,
  edit,
  changed,
  removed,
}: {
  id: string;
  edit: (candidate: Candidate) => void;
  changed: () => void;
  removed: () => void;
}) {
  const [part, setPart] = useState<
    "applications" | "contacts" | "tasks" | "documents" | "notes"
  >("applications");
  const detail = useResource<Candidate>(`/v1/candidates/${id}`);
  const { busy, error, write } = useLocalWrite();
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const [deletion, setDeletion] = useState<string>();
  const deletionStatus = useJob(deletion);
  useEffect(() => {
    if (deletionStatus.job?.result?.removed) removed();
  }, [deletionStatus.job?.result?.removed, removed]);
  const record = detail.data;
  if (!record)
    return (
      <section className="workspace-card editor">
        <p role={detail.error ? "alert" : "status"}>
          {detail.error ?? "Загружаем карточку…"}
        </p>
      </section>
    );
  function archive() {
    void write<Candidate>(
      "PATCH",
      `/v1/candidates/${id}`,
      { archived: !record?.archived_at },
      () => {
        detail.refresh();
        changed();
      },
    );
  }
  return (
    <section className="workspace-stack" aria-label="Карточка кандидата">
      <article className="workspace-card editor">
        <header className="panel-heading">
          <div>
            <h2>{record.display_name}</h2>
            <p>
              {record.source}
              {record.archived_at ? " · В архиве" : ""}
            </p>
          </div>
        </header>
        {(record.email || record.phone || record.processing_basis) && (
          <dl className="definition-list">
            {record.email && (
              <div>
                <dt>Почта</dt>
                <dd>{record.email}</dd>
              </div>
            )}
            {record.phone && (
              <div>
                <dt>Телефон</dt>
                <dd>{record.phone}</dd>
              </div>
            )}
            {record.processing_basis && (
              <div>
                <dt>Основание обработки</dt>
                <dd>{record.processing_basis}</dd>
              </div>
            )}
          </dl>
        )}
        {error && (
          <p className="problem" role="alert">
            {error}
          </p>
        )}
        <div className="editor-actions">
          {!record.archived_at && (
            <button className="quiet-button" onClick={() => edit(record)}>
              Редактировать
            </button>
          )}
          <button className="quiet-button" disabled={busy} onClick={archive}>
            {record.archived_at ? "Восстановить" : "В архив"}
          </button>
          <button
            className="quiet-button"
            onClick={() => setExportOpen(!exportOpen)}
          >
            Выгрузка карточки
          </button>
          {record.archived_at && (
            <button
              className="quiet-button"
              onClick={() => setDeleteOpen(!deleteOpen)}
            >
              Удалить окончательно
            </button>
          )}
        </div>
        {deleteOpen && record.archived_at && (
          <form
            className="editor inset-editor"
            onSubmit={(event) => {
              event.preventDefault();
              if (deletion && deletionStatus.job?.state !== "failed") return;
              const form = new FormData(event.currentTarget);
              void write<S["Job"]>(
                "DELETE",
                `/v1/candidates/${record.id}`,
                {
                  confirmation_name: formValue(form, "confirmation"),
                },
                (job) => setDeletion(job.id),
              );
            }}
          >
            <p>
              Будут удалены карточка, связанные заявки, документы, контакты и
              результаты. Ранее сохранённые копии и выгрузки содержат данные на
              дату создания. Записи, переданные в Horilla, удаляются в самой
              Horilla.
            </p>
            <label>
              Введите имя кандидата
              <input name="confirmation" required autoComplete="off" />
            </label>
            <div className="editor-actions">
              <button
                className="primary-button"
                disabled={
                  busy || (!!deletion && deletionStatus.job?.state !== "failed")
                }
              >
                Подтвердить удаление
              </button>
              <button
                type="button"
                className="quiet-button"
                onClick={() => setDeleteOpen(false)}
              >
                Отмена
              </button>
            </div>
            {deletionStatus.job?.error && (
              <p className="problem" role="alert">
                {deletionStatus.job.error.message}
              </p>
            )}
          </form>
        )}
        {exportOpen && <RecordExport candidateId={record.id} />}
        <nav className="record-tabs" aria-label="Разделы карточки кандидата">
          {(
            [
              ["applications", "Заявки"],
              ["contacts", "Контакты"],
              ["tasks", "Задачи"],
              ["notes", "Заметки"],
              ["documents", "Документы"],
            ] as const
          ).map(([partId, label]) => (
            <button
              className="quiet-button"
              aria-current={part === partId ? "page" : undefined}
              key={partId}
              onClick={() => setPart(partId)}
            >
              {label}
            </button>
          ))}
        </nav>
      </article>
      {part === "applications" && (
        <Applications scope={{ candidate: record }} inline />
      )}
      {part === "contacts" && <Contacts candidate={record} />}
      {part === "notes" && <CandidateNotes candidate={record} />}
      {part === "tasks" && <Tasks scope={{ candidate: record }} inline />}
      {part === "documents" && <CandidateDocuments candidateId={id} />}
    </section>
  );
}

export default function Candidates({ initialId }: { initialId?: string }) {
  const [selected, setSelected] = useState(initialId);
  const [editor, setEditor] = useState<Candidate | "new">();
  const [search, setSearch] = useState("");
  const [source, setSource] = useState("");
  const [vacancy, setVacancy] = useState("");
  const [filters, setFilters] = useState<Record<string, string | undefined>>(
    {},
  );
  const [archived, setArchived] = useState(false);
  const [cursor, setCursor] = useState<string>();
  const listQuery = {
    ...filters,
    q: search || undefined,
    source: source || undefined,
    archived: archived ? "only" : "exclude",
  };
  const list = useResource<Page<Candidate>>("/v1/candidates", {
    ...listQuery,
    cursor,
  });
  function saved(record: Candidate) {
    setEditor(undefined);
    setSelected(record.id);
    list.refresh();
  }
  return (
    <>
      <header className="page-heading">
        <h1>Кандидаты</h1>
        <button className="primary-button" onClick={() => setEditor("new")}>
          Добавить кандидата
        </button>
      </header>
      <div className="workspace-columns">
        <section
          className="workspace-card vacancy-list"
          aria-label="Список кандидатов"
        >
          <form
            className="vacancy-filters"
            onSubmit={(event) => {
              event.preventDefault();
              const data = new FormData(event.currentTarget);
              setSearch(formValue(data, "search"));
              setSource(formValue(data, "source"));
              setFilters({
                vacancy_id: vacancy || undefined,
                stage: formValue(data, "stage") || undefined,
                skill: formValue(data, "skill") || undefined,
                sort: formValue(data, "sort") || undefined,
                ...applicationDates(data),
              });
              setCursor(undefined);
            }}
          >
            <label className="search-field">
              <span className="visually-hidden">Поиск по имени</span>
              <input
                name="search"
                placeholder="Поиск по имени"
                maxLength={200}
              />
            </label>
            <label>
              <span className="visually-hidden">Источник</span>
              <input name="source" placeholder="Источник" />
            </label>
            <button type="submit" className="quiet-button">
              Найти
            </button>
            <label className="archive-toggle">
              <input
                type="checkbox"
                checked={archived}
                onChange={(event) => {
                  setArchived(event.target.checked);
                  setCursor(undefined);
                }}
              />
              Архив
            </label>
            <details className="advanced-filters">
              <summary>Фильтры по заявкам</summary>
              <div className="editor">
                <EntityPicker
                  kind="vacancies"
                  label="Вакансия"
                  value={vacancy}
                  onChange={setVacancy}
                />
                <div className="form-grid">
                  <label>
                    Этап
                    <select name="stage">
                      <option value="">Все этапы</option>
                      {Object.entries(stageLabels).map(([value, label]) => (
                        <option key={value} value={value}>
                          {label}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    Ключ подтверждённого навыка
                    <input name="skill" maxLength={200} />
                  </label>
                  <label>
                    Отклики с<input name="applied_from" type="date" />
                  </label>
                  <label>
                    До даты (не включая)
                    <input name="applied_until" type="date" />
                  </label>
                  <label>
                    Порядок
                    <select name="sort">
                      <option value="created_desc">Сначала новые</option>
                      <option value="name_asc">По имени</option>
                    </select>
                  </label>
                </div>
                <button className="quiet-button" type="submit">
                  Применить фильтры
                </button>
              </div>
            </details>
          </form>
          <ListActions
            key={JSON.stringify(listQuery)}
            kind="candidates"
            query={listQuery}
            list={list.data}
            archived={archived}
            onChange={list.refresh}
          />
          {list.error && (
            <p role="alert" className="problem">
              {list.error}
            </p>
          )}
          {!list.data && !list.error && (
            <p className="empty-state">Загружаем кандидатов…</p>
          )}
          {list.data?.items.length === 0 && (
            <p className="empty-state">По этим условиям кандидатов нет.</p>
          )}
          <ul>
            {list.data?.items.map((candidate) => (
              <li key={candidate.id}>
                <button
                  type="button"
                  className={`vacancy-row ${candidate.id === selected ? "is-selected" : ""}`}
                  onClick={() => {
                    setEditor(undefined);
                    setSelected(candidate.id);
                  }}
                >
                  <div>
                    <strong>{candidate.display_name}</strong>
                    <span>{candidate.source}</span>
                  </div>
                  {candidate.archived_at && (
                    <span className="status-label">В архиве</span>
                  )}
                </button>
              </li>
            ))}
          </ul>
          {(cursor || list.data?.next_cursor) && (
            <div className="job-pagination">
              {cursor && (
                <button
                  className="quiet-button"
                  onClick={() => setCursor(undefined)}
                >
                  К первым
                </button>
              )}
              {list.data?.next_cursor && (
                <button
                  className="quiet-button"
                  onClick={() => setCursor(list.data?.next_cursor ?? undefined)}
                >
                  Далее
                </button>
              )}
            </div>
          )}
        </section>
        {editor ? (
          <CandidateForm
            key={editor === "new" ? "new" : editor.id}
            record={editor === "new" ? undefined : editor}
            saved={saved}
            cancel={() => setEditor(undefined)}
          />
        ) : (
          selected && (
            <CandidateDetails
              key={selected}
              id={selected}
              edit={setEditor}
              changed={list.refresh}
              removed={() => {
                setSelected(undefined);
                list.refresh();
              }}
            />
          )
        )}
      </div>
    </>
  );
}
