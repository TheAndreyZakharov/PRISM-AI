import { useEffect, useRef, useState } from "react";
import type { components } from "../../../packages/contracts/api.generated";
import EntityPicker from "./EntityPicker";
import { LocalApiError, localApi, selectImportFiles } from "./api";
import {
  dateTime,
  errorText,
  newRequestKey,
  useLocalWrite,
  useResource,
} from "./workspace";

type S = components["schemas"];
type Item = S["ImportItem"];
type Job = S["Job"];
type Preview = S["ImportPreview"];
type Choice = S["ImportConfirm"]["selected_items"][number];
export type OpenRecord = (
  section: "candidates" | "vacancies",
  id: string,
) => void;

const kinds: Record<S["ImportKind"], string> = {
  resume: "Резюме (PDF, DOCX, TXT)",
  vacancy_table: "Таблица вакансий (CSV, XLSX)",
  vacancy_text: "Текст вакансии (TXT)",
};

const candidateLabels: Record<string, string> = {
  display_name: "Имя кандидата",
  email: "Электронная почта",
  phone: "Телефон",
  source: "Источник",
  processing_basis: "Основание обработки",
  role: "Должность",
  experience: "Опыт",
  dates: "Периоды работы",
  education: "Образование",
  skills: "Навыки",
  certifications: "Сертификаты",
  languages: "Языки",
  projects: "Проекты",
};
const vacancyLabels: Record<string, string> = {
  external_id: "Код вакансии",
  title: "Название",
  role_family: "Семейство должности",
  location: "Город",
  department: "Подразделение",
  seniority: "Уровень",
  work_format: "Формат работы",
  team: "Команда",
  description: "Описание",
  mandatory_skills: "Обязательные навыки",
  desired_skills: "Желательные навыки",
  salary_min_minor: "Оплата от, в копейках",
  salary_max_minor: "Оплата до, в копейках",
  salary_currency: "Валюта",
};
export const importFieldLabels = { ...candidateLabels, ...vacancyLabels };
const longFields = new Set([
  "experience",
  "education",
  "skills",
  "certifications",
  "languages",
  "projects",
  "description",
  "mandatory_skills",
  "desired_skills",
]);
const actions: Record<Item["action"], string> = {
  create: "Создание",
  update: "Обновление",
  skip: "Пропуск",
  error: "Ошибка",
};
const matchReasons = {
  sha256: "тот же документ",
  email: "совпала почта",
  phone: "совпал телефон",
};
const pageSize = 25;

export function useJob(id: string | undefined) {
  const [current, setCurrent] = useState<{
    id: string;
    job?: Job;
    error?: string;
  }>();
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    if (!id) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    async function update(jobId: string) {
      try {
        const job = await localApi<Job>(`/v1/jobs/${jobId}`);
        if (stopped) return;
        setCurrent({ id: jobId, job });
        if (job.state === "queued" || job.state === "running")
          timer = setTimeout(() => void update(jobId), 650);
      } catch (error) {
        if (!stopped) setCurrent({ id: jobId, error: errorText(error) });
      }
    }
    void update(id);
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [id, revision]);
  return {
    job: current?.id === id ? current?.job : undefined,
    error: current?.id === id ? current?.error : undefined,
    refresh: () => setRevision((value) => value + 1),
  };
}

function DraftEditor({
  draft,
  submitting,
  onConfirm,
  onDiscard,
  openRecord,
}: {
  draft: Preview;
  submitting: boolean;
  onConfirm: (body: S["ImportConfirm"]) => void;
  onDiscard: () => void;
  openRecord: OpenRecord;
}) {
  const [page, setPage] = useState(0);
  const [activeId, setActiveId] = useState(draft.items[0]?.item_id);
  const [picked, setPicked] = useState<string[]>([]);
  const [edits, setEdits] = useState<Record<string, Choice>>({});
  const [mappings, setMappings] = useState<
    Record<number, Record<string, string>>
  >({});
  const [discard, setDiscard] = useState(false);
  const active = draft.items.find((item) => item.item_id === activeId);
  const isResume = draft.kind === "resume";
  const eligible = (item: Item) => item.action !== "error" && !item.confirmed;
  const choiceFor = (item: Item): Choice =>
    edits[item.item_id] ?? {
      item_id: item.item_id,
      existing_id: item.existing_id,
    };
  const choice = active ? choiceFor(active) : undefined;
  const mapping = active
    ? (mappings[active.file_index] ?? active.column_mapping ?? {})
    : {};
  const visible = draft.items.slice(page * pageSize, (page + 1) * pageSize);

  function setChoice(item: Item, changes: Partial<Choice>) {
    setEdits((previous) => ({
      ...previous,
      [item.item_id]: { ...choiceFor(item), ...changes },
    }));
  }

  function toggle(item: Item, enabled: boolean) {
    setPicked((previous) =>
      enabled
        ? [...new Set([...previous, item.item_id])]
        : previous.filter((id) => id !== item.item_id),
    );
  }

  const correctableFields = Object.keys(
    isResume ? candidateLabels : vacancyLabels,
  );
  return (
    <section className="workspace-stack" aria-label="Предпросмотр импорта">
      <div className="workspace-columns">
        <section className="workspace-card editor">
          <div className="panel-heading">
            <h2>Пачка · {draft.items.length}</h2>
            {!draft.confirmed_at && (
              <button
                className="quiet-button"
                onClick={() => {
                  setPicked(
                    draft.items
                      .filter((item) => eligible(item) && !item.issues.length)
                      .map((item) => item.item_id),
                  );
                }}
              >
                Выбрать без замечаний
              </button>
            )}
          </div>
          <ul className="record-list">
            {visible.map((item) => (
              <li key={item.item_id} className="import-row">
                <input
                  type="checkbox"
                  aria-label={`Включить ${item.source_name}${item.row_number ? `, строка ${item.row_number}` : ""}`}
                  checked={picked.includes(item.item_id)}
                  disabled={!eligible(item) || submitting}
                  onChange={(event) => toggle(item, event.target.checked)}
                />
                <button
                  className="quiet-button"
                  aria-current={item.item_id === activeId ? "true" : undefined}
                  onClick={() => setActiveId(item.item_id)}
                >
                  {item.fields.display_name ||
                    item.fields.title ||
                    item.source_name}
                  <small>
                    {item.row_number ? `Строка ${item.row_number} · ` : ""}
                    {item.confirmed ? "Записано" : actions[item.action]}
                  </small>
                </button>
              </li>
            ))}
          </ul>
          {draft.items.length > pageSize && (
            <div className="editor-actions">
              <button
                disabled={page === 0}
                className="quiet-button"
                onClick={() => setPage(page - 1)}
              >
                Назад
              </button>
              <span>
                {page + 1} из {Math.ceil(draft.items.length / pageSize)}
              </span>
              <button
                disabled={(page + 1) * pageSize >= draft.items.length}
                className="quiet-button"
                onClick={() => setPage(page + 1)}
              >
                Далее
              </button>
            </div>
          )}
        </section>
        {active && choice && (
          <section className="workspace-card editor">
            <h2>{active.source_name}</h2>
            {!!active.issues.length && (
              <ul className="record-list">
                {active.issues.map((issue, index) => (
                  <li key={`${issue.code}-${index}`}>{issue.message}</li>
                ))}
              </ul>
            )}
            {active.confirmed && (
              <div className="editor-actions">
                <p>Строка записана.</p>
                {active.existing_id && (
                  <button
                    className="quiet-button"
                    onClick={() => {
                      if (active.existing_id)
                        openRecord(
                          isResume ? "candidates" : "vacancies",
                          active.existing_id,
                        );
                    }}
                  >
                    Открыть карточку
                  </button>
                )}
              </div>
            )}
            {eligible(active) && (
              <>
                {!!active.matches?.length && (
                  <div className="inset-editor">
                    <label>
                      Совпадение кандидата
                      <select
                        value={choice.existing_id ?? ""}
                        onChange={(event) =>
                          setChoice(active, {
                            existing_id: event.target.value || undefined,
                            allow_shared_contact: false,
                          })
                        }
                      >
                        <option value="">Создать новую карточку</option>
                        {active.matches.map((match) => (
                          <option
                            key={match.id}
                            value={match.id}
                            disabled={match.archived}
                          >
                            {match.name} · {matchReasons[match.reason]}
                            {match.archived ? " · архив" : ""}
                          </option>
                        ))}
                      </select>
                    </label>
                    {!choice.existing_id &&
                      !active.matches.some(
                        (match) => match.reason === "sha256",
                      ) && (
                        <label className="inline-check">
                          <input
                            type="checkbox"
                            checked={choice.allow_shared_contact ?? false}
                            onChange={(event) =>
                              setChoice(active, {
                                allow_shared_contact: event.target.checked,
                              })
                            }
                          />
                          Проверено, общий контакт относится к разным людям
                        </label>
                      )}
                  </div>
                )}
                {!isResume && (
                  <EntityPicker
                    kind="vacancies"
                    label="Обновить существующую вакансию"
                    value={choice.existing_id ?? ""}
                    onChange={(value) =>
                      setChoice(active, { existing_id: value || undefined })
                    }
                  />
                )}
                <p>Проверьте предложенные поля перед сохранением.</p>
                {active.columns && (
                  <details className="inset-editor">
                    <summary>Колонки файла</summary>
                    <p>
                      Выбранные соответствия действуют для всех строк этого
                      файла.
                    </p>
                    <dl className="record-facts">
                      {active.columns.map((name, index) => (
                        <div key={name}>
                          <dt>{name}</dt>
                          <dd>{active.cells?.[index] || "—"}</dd>
                        </div>
                      ))}
                    </dl>
                  </details>
                )}
                <div className="editor-grid">
                  {correctableFields.map((name) => {
                    const value = String(
                      choice.corrected_fields?.[name] ??
                        (active.columns
                          ? (active.cells?.[
                              active.columns.indexOf(mapping[name] ?? "")
                            ] ?? "")
                          : active.fields[name]) ??
                        "",
                    );
                    const edit = (next: string) =>
                      setChoice(active, {
                        corrected_fields: {
                          ...choice.corrected_fields,
                          [name]: next,
                        },
                      });
                    return (
                      <label key={name}>
                        {importFieldLabels[name]}
                        {longFields.has(name) ? (
                          <textarea
                            rows={3}
                            value={value}
                            maxLength={name === "description" ? 30_000 : 10_000}
                            onChange={(event) => edit(event.target.value)}
                          />
                        ) : (
                          <input
                            value={value}
                            maxLength={name === "email" ? 254 : 256}
                            onChange={(event) => edit(event.target.value)}
                          />
                        )}
                        {active.columns && (
                          <select
                            aria-label={`Колонка для поля ${importFieldLabels[name]}`}
                            value={mapping[name] ?? ""}
                            onChange={(event) => {
                              const next = { ...mapping };
                              if (event.target.value)
                                next[name] = event.target.value;
                              else delete next[name];
                              setMappings((previous) => ({
                                ...previous,
                                [active.file_index]: next,
                              }));
                            }}
                          >
                            <option value="">Без колонки</option>
                            {active.columns.map((column) => (
                              <option key={column}>{column}</option>
                            ))}
                          </select>
                        )}
                      </label>
                    );
                  })}
                </div>
              </>
            )}
            {!!active.pages?.some((page) => page.method === "ocr") && (
              <p>
                OCR ·{" "}
                {active.pages
                  .filter((page) => page.method === "ocr")
                  .map(
                    (page) =>
                      `стр. ${page.number}, ${page.confidence === null ? "без оценки" : `${page.confidence}%`}`,
                  )
                  .join(" · ")}
              </p>
            )}
            {active.text && (
              <details>
                <summary>Извлечённый текст</summary>
                <pre className="preview-text">{active.text}</pre>
              </details>
            )}
          </section>
        )}
      </div>
      {!draft.confirmed_at && (
        <div className="editor-actions">
          <button
            className="primary-button"
            disabled={!picked.length || submitting}
            onClick={() =>
              onConfirm({
                expected_revision: draft.revision,
                file_column_mappings: mappings,
                selected_items: draft.items
                  .filter((item) => picked.includes(item.item_id))
                  .map(choiceFor),
              })
            }
          >
            Подтвердить выбранные · {picked.length}
          </button>
          {discard ? (
            <>
              <button
                className="quiet-button"
                disabled={submitting}
                onClick={onDiscard}
              >
                Удалить оставшийся черновик
              </button>
              <button
                className="quiet-button"
                onClick={() => setDiscard(false)}
              >
                Отмена
              </button>
            </>
          ) : (
            <button
              className="quiet-button"
              disabled={submitting}
              onClick={() => setDiscard(true)}
            >
              Отменить черновик
            </button>
          )}
        </div>
      )}
    </section>
  );
}

export default function Imports({
  openRecord,
  initialId,
}: {
  openRecord: OpenRecord;
  initialId?: string;
}) {
  const [kind, setKind] = useState<S["ImportKind"]>("resume");
  const [vacancy, setVacancy] = useState<string>();
  const [uploading, setUploading] = useState(false);
  const uploadKey = useRef<string>(undefined);
  const [uploadError, setUploadError] = useState("");
  const [previewId, setPreviewId] = useState(initialId);
  const [commitId, setCommitId] = useState<string>();
  const [cursor, setCursor] = useState<string>();
  const pending = useJob(previewId);
  const confirmation = useJob(commitId);
  const jobs = useResource<{ items: Job[]; next_cursor: string | null }>(
    "/v1/jobs",
    { kind: "import_preview", cursor },
  );
  const draft = useResource<Preview>(
    pending.job?.state === "completed" && previewId
      ? `/v1/imports/${previewId}/preview`
      : undefined,
    {},
    confirmation.job?.result?.revision ?? 0,
  );
  const write = useLocalWrite();
  const committing =
    !!commitId &&
    !confirmation.error &&
    (!confirmation.job ||
      ["queued", "running"].includes(confirmation.job.state));

  function choose(id: string) {
    setCommitId(undefined);
    setPreviewId(id);
  }

  async function upload() {
    setUploading(true);
    setUploadError("");
    const key = uploadKey.current ?? newRequestKey();
    uploadKey.current = key;
    try {
      const job = await selectImportFiles(
        kind,
        kind === "resume" ? vacancy : undefined,
        key,
      );
      uploadKey.current = undefined;
      if (job) {
        choose(job.id);
        setCursor(undefined);
        jobs.refresh();
      }
    } catch (error) {
      if (error instanceof LocalApiError && error.status < 500)
        uploadKey.current = undefined;
      const nativeIssues: Record<string, string> = {
        import_file_count: "Выберите не больше 20 файлов.",
        import_batch_size: "Суммарный размер файлов превышает 100 МБ.",
        import_file_unavailable: "Один из выбранных файлов недоступен.",
      };
      setUploadError(
        typeof error === "string"
          ? nativeIssues[error] || errorText(error)
          : errorText(error),
      );
    } finally {
      setUploading(false);
    }
  }

  return (
    <div className="workspace-stack">
      <header className="page-heading">
        <h1>Импорт</h1>
      </header>
      <section className="workspace-card editor">
        <div className="editor-grid">
          <label>
            Данные для импорта
            <select
              value={kind}
              onChange={(event) => {
                setKind(event.target.value as S["ImportKind"]);
                uploadKey.current = undefined;
              }}
              disabled={uploading}
            >
              {Object.entries(kinds).map(([value, name]) => (
                <option key={value} value={value}>
                  {name}
                </option>
              ))}
            </select>
          </label>
          {kind === "resume" && (
            <EntityPicker
              kind="vacancies"
              label="Вакансия для новых заявок"
              value={vacancy ?? ""}
              openOnly
              onChange={(value) => {
                setVacancy(value || undefined);
                uploadKey.current = undefined;
              }}
            />
          )}
        </div>
        <p>До 20 файлов, 20 МБ на файл и 100 МБ на пачку.</p>
        <div className="editor-actions">
          <button
            className="primary-button"
            disabled={uploading}
            onClick={() => void upload()}
          >
            {uploading ? "Загрузка…" : "Выбрать файлы"}
          </button>
          {uploadError && (
            <p role="alert" className="problem">
              {uploadError}
            </p>
          )}
        </div>
      </section>
      {!!jobs.data?.items.length && (
        <section className="workspace-card editor">
          <label>
            Более ранние загрузки
            <select
              value={
                jobs.data.items.some((item) => item.id === previewId)
                  ? previewId
                  : ""
              }
              onChange={(event) => {
                if (event.target.value) choose(event.target.value);
              }}
            >
              <option value="">Выберите пачку</option>
              {jobs.data.items.map((job) => (
                <option key={job.id} value={job.id}>
                  {dateTime(job.created_at)} ·{" "}
                  {job.result?.item_count ?? job.progress_count} поз.
                </option>
              ))}
            </select>
          </label>
          <div className="editor-actions">
            {cursor && (
              <button
                className="quiet-button"
                onClick={() => setCursor(undefined)}
              >
                Сначала
              </button>
            )}
            {jobs.data.next_cursor && (
              <button
                className="quiet-button"
                onClick={() => setCursor(jobs.data?.next_cursor ?? undefined)}
              >
                Ранее
              </button>
            )}
          </div>
        </section>
      )}
      {pending.job && ["queued", "running"].includes(pending.job.state) && (
        <p role="status">
          Разбор файлов {pending.job.progress_count} /{" "}
          {pending.job.total_count ?? "…"}
        </p>
      )}
      {pending.job &&
        ["queued", "running", "failed", "cancelled"].includes(
          pending.job.state,
        ) && (
          <div className="editor-actions">
            <button
              className="quiet-button"
              disabled={write.busy}
              onClick={() => {
                const job = pending.job;
                if (!job) return;
                const action =
                  job.state === "failed" || job.state === "cancelled"
                    ? "retry"
                    : "cancel";
                void write.write<Job>(
                  "POST",
                  `/v1/jobs/${job.id}/${action}`,
                  undefined,
                  pending.refresh,
                );
              }}
            >
              {pending.job.state === "failed" ||
              pending.job.state === "cancelled"
                ? "Повторить разбор"
                : "Остановить разбор"}
            </button>
          </div>
        )}
      {[
        jobs.error,
        pending.error,
        pending.job?.error?.message,
        draft.error,
        confirmation.error,
        confirmation.job?.error?.message,
        write.error,
      ]
        .filter(Boolean)
        .map((error, index) => (
          <p key={index} className="problem" role="alert">
            {error}
          </p>
        ))}
      {committing && <p role="status">Сохраняем подтверждённые записи…</p>}
      {confirmation.error && (
        <button className="quiet-button" onClick={confirmation.refresh}>
          Проверить задание
        </button>
      )}
      {!!confirmation.job?.result?.items?.length && (
        <section className="workspace-card editor">
          <h2>Результат подтверждения</h2>
          <ul className="record-list">
            {confirmation.job.result.items.map((item) => (
              <li key={item.item_id}>
                {item.error?.message ||
                  {
                    create: "Создано",
                    update: "Обновлено",
                    skip: "Уже сохранено",
                    error: "Ошибка",
                  }[item.action]}
                {item.record_id && draft.data && (
                  <button
                    className="quiet-button"
                    onClick={() =>
                      openRecord(
                        draft.data?.kind === "resume"
                          ? "candidates"
                          : "vacancies",
                        item.record_id!,
                      )
                    }
                  >
                    Открыть карточку
                  </button>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
      {draft.data?.discarded && <p role="status">Черновик удалён.</p>}
      {draft.data && !draft.data.discarded && previewId && (
        <DraftEditor
          key={`${previewId}:${draft.data.revision}`}
          draft={draft.data}
          openRecord={openRecord}
          submitting={committing || write.busy}
          onConfirm={(body) => {
            void write.write<Job>(
              "POST",
              `/v1/imports/${previewId}/confirm`,
              body,
              (job) => setCommitId(job.id),
            );
          }}
          onDiscard={() => {
            void write.write(
              "DELETE",
              `/v1/imports/${previewId}/preview`,
              { expected_revision: draft.data?.revision },
              () => {
                draft.refresh();
                jobs.refresh();
              },
            );
          }}
        />
      )}
    </div>
  );
}
