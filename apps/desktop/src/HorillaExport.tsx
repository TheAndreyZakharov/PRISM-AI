import { invoke } from "@tauri-apps/api/core";
import { useRef, useState } from "react";
import type { components } from "../../../packages/contracts/api.generated";
import { LocalApiError, localApi } from "./api";
import EntityPicker from "./EntityPicker";
import { useJob } from "./Imports";
import {
  errorText,
  formValue,
  newRequestKey,
  useLocalWrite,
  useResource,
} from "./workspace";

type S = components["schemas"];
type Kind = "vacancies" | "candidates" | "applications";
type Native<T> = { status: number; body: T | S["Error"] };
const groupLabels: Record<string, string> = {
  vacancies: "Вакансии",
  candidates: "Кандидаты",
  applications: "Заявки",
  requirements: "Требования",
  events: "История этапов",
  notes: "Заметки",
  documents: "Документы",
  contacts: "История контактов",
  tasks: "Задачи",
  predictions: "Прогнозы модели",
};
const optionalFileGroups = [
  "notes",
  "events",
  "documents",
  "contacts",
  "tasks",
  "predictions",
] as const;
const statusLabels: Record<string, string> = {
  not_found: "Запись недоступна",
  contacts_required: "Нужны согласие и адрес электронной почты",
  candidate_file_only: "Карточка доступна для файловой выгрузки",
  stage_file_only: "Для этого этапа доступна файловая выгрузка",
  pdf_consent_required: "Для новой заявки Horilla нужен выбранный оригинал PDF",
  remote_access_denied: "Horilla отклонила токен или права доступа",
  remote_rate_limited: "Сработало ограничение частоты запросов Horilla",
  remote_mapping_rejected: "Horilla отклонила поля или код сопоставления",
  remote_mapping_changed:
    "Компания, должность или дата отличаются от созданной вакансии",
  vacancy_not_exported: "Сначала нужна связанная вакансия в Horilla",
  remote_identity_conflict: "Найдено неоднозначное соответствие в Horilla",
  remote_unavailable: "Horilla недоступна",
  source_changed: "Оригинал резюме изменился. Проверьте запись.",
  integration_secret_required:
    "Сохраните токен Horilla в настройках подключения",
};

async function native<T>(command: string, args?: Record<string, unknown>) {
  const response = await invoke<Native<T>>(command, args);
  if (response.status >= 400)
    throw new LocalApiError(response.status, response.body as S["Error"]);
  return response.body as T;
}

export default function HorillaExport({ configured }: { configured: boolean }) {
  const [kind, setKind] = useState<Kind>("applications");
  const [selected, setSelected] = useState("");
  const [scope, setScope] = useState<string[]>([]);
  const [applicationCursor, setApplicationCursor] = useState<string>();
  const [preview, setPreview] = useState<{
    body: S["HorillaTransfer"];
    value: S["HorillaPreview"];
  }>();
  const [directory, setDirectory] = useState<S["HorillaDirectory"]>();
  const [problem, setProblem] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [jobId, setJobId] = useState<string>();
  const [fileId, setFileId] = useState<string>();
  const key = useRef<string>(undefined);
  const queued = useJob(jobId);
  const file = useJob(fileId);
  const write = useLocalWrite();
  const active =
    !!jobId &&
    !queued.error &&
    (!queued.job || ["queued", "running"].includes(queued.job.state));
  const requests = useResource<{
    items: S["Application"][];
    next_cursor: string | null;
  }>(kind === "applications" ? "/v1/applications" : undefined, {
    limit: 25,
    cursor: applicationCursor,
  });

  function invalidate() {
    setPreview(undefined);
    key.current = undefined;
  }

  const ids = [...new Set([...scope, selected].filter(Boolean))];

  function selection(form: FormData): S["ExportSelection"] {
    return {
      vacancy_ids: kind === "vacancies" ? ids : [],
      candidate_ids: kind === "candidates" ? ids : [],
      application_ids: kind === "applications" ? ids : [],
      include: optionalFileGroups.filter((name) => form.has(name)),
    };
  }

  async function action(operation: () => Promise<void>) {
    setBusy(true);
    setProblem("");
    setMessage("");
    try {
      await operation();
    } catch (error) {
      setProblem(
        typeof error === "string"
          ? (statusLabels[error] ?? errorText(error))
          : errorText(error),
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="workspace-card editor">
      <h2>Экспорт в Horilla</h2>
      <p>
        Выберите записи для передачи или сохраните пакет CSV/JSON для ручного
        импорта.
      </p>
      <form
        className="editor"
        onChange={invalidate}
        onSubmit={(event) => {
          event.preventDefault();
          const form = new FormData(event.currentTarget);
          if (
            (event.nativeEvent as SubmitEvent).submitter?.getAttribute(
              "value",
            ) === "file"
          ) {
            if (!form.has("fileConsent")) {
              setProblem("Подтвердите сохранение выбранных данных в файл.");
              return;
            }
            void write.write<S["Job"]>(
              "POST",
              "/v1/exports",
              {
                destination: "local",
                format: formValue(form, "format"),
                selection: selection(form),
              },
              (job) => setFileId(job.id),
            );
            return;
          }
          const body: S["HorillaTransfer"] = {
            selection: selection(form),
            company_id: Number(formValue(form, "company")),
            job_position_id: Number(formValue(form, "position")),
            start_date: formValue(form, "start"),
            send_description: form.has("description"),
            send_candidate_contacts: form.has("personal"),
            send_pdf: form.has("pdf"),
          };
          void action(async () => {
            const value = await localApi<S["HorillaPreview"]>(
              "/v1/integrations/horilla/preview",
              { method: "POST", body },
            );
            setPreview({ body, value });
          });
        }}
      >
        <label>
          Записи
          <select
            value={kind}
            onChange={(event) => {
              setKind(event.target.value as Kind);
              setSelected("");
              setScope([]);
              invalidate();
            }}
          >
            <option value="applications">Заявки</option>
            <option value="vacancies">Вакансии и связанные заявки</option>
            <option value="candidates">Кандидаты и связанные заявки</option>
          </select>
        </label>
        {kind === "applications" ? (
          <label>
            Заявка
            <select
              value={selected}
              onChange={(event) => setSelected(event.target.value)}
            >
              <option value="">Выбрать</option>
              {requests.data?.items.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.candidate_display_name} · {item.vacancy_title}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <EntityPicker
            kind={kind}
            label="Запись"
            value={selected}
            onChange={(value) => {
              setSelected(value);
              invalidate();
            }}
          />
        )}
        {requests.error && (
          <p role="alert" className="problem">
            {requests.error}
          </p>
        )}
        {kind === "applications" &&
          (applicationCursor || requests.data?.next_cursor) && (
            <div className="job-pagination">
              {applicationCursor && (
                <button
                  type="button"
                  className="quiet-button"
                  onClick={() => setApplicationCursor(undefined)}
                >
                  К первым заявкам
                </button>
              )}
              {requests.data?.next_cursor && (
                <button
                  type="button"
                  className="quiet-button"
                  onClick={() => {
                    setScope(ids);
                    setSelected("");
                    setApplicationCursor(
                      requests.data?.next_cursor ?? undefined,
                    );
                    invalidate();
                  }}
                >
                  Ещё заявки
                </button>
              )}
            </div>
          )}
        <div className="editor-actions">
          <button
            type="button"
            disabled={!selected}
            className="quiet-button"
            onClick={() => {
              setScope(ids);
              setSelected("");
              invalidate();
            }}
          >
            Добавить к выборке
          </button>
          <button
            type="button"
            disabled={!ids.length}
            className="quiet-button"
            onClick={() => {
              setScope([]);
              setSelected("");
              invalidate();
            }}
          >
            Сбросить
          </button>
          <span>Выбрано {ids.length}</span>
        </div>
        {configured && (
          <fieldset className="plain-fieldset">
            <legend>Сопоставление Horilla</legend>
            <button
              type="button"
              className="quiet-button"
              disabled={busy || active}
              onClick={() => {
                void action(async () =>
                  setDirectory(
                    await native<S["HorillaDirectory"]>("horilla_directory"),
                  ),
                );
              }}
            >
              Загрузить компании и должности
            </button>
            <div className="form-grid">
              <label>
                Компания
                <select name="company" required>
                  <option value="">Выбрать</option>
                  {directory?.companies.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name} · {item.id}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Должность
                <select name="position" required>
                  <option value="">Выбрать</option>
                  {directory?.positions.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name} · {item.id}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Дата открытия в Horilla
                <input name="start" type="date" required />
              </label>
            </div>
            <label className="inline-check">
              <input type="checkbox" name="description" />
              Передать описание вакансии
            </label>
            <label className="inline-check">
              <input type="checkbox" name="personal" />
              Передать имя, адрес электронной почты и поддерживаемый этап заявки
            </label>
            <label className="inline-check">
              <input type="checkbox" name="pdf" />
              Передать последний подтверждённый PDF для каждой новой заявки
            </label>
            <button disabled={!ids.length || busy || active || !directory}>
              Предпросмотр отправки
            </button>
          </fieldset>
        )}
        <fieldset className="plain-fieldset">
          <legend>Файловый пакет</legend>
          <div className="form-grid">
            <label>
              Формат
              <select name="format">
                <option value="csv">CSV</option>
                <option value="json">JSON</option>
              </select>
            </label>
            {optionalFileGroups.map((name) => (
              <label className="inline-check" key={name}>
                <input type="checkbox" name={name} />
                {groupLabels[name]}
              </label>
            ))}
          </div>
          <label className="inline-check">
            <input type="checkbox" name="fileConsent" />Я проверил выборку и
            место хранения файлового пакета
          </label>
          <button
            type="submit"
            value="file"
            formNoValidate
            disabled={!ids.length || write.busy}
          >
            Подготовить пакет
          </button>
          {file.job?.result?.download_available && (
            <button
              type="button"
              onClick={() =>
                void action(async () => {
                  if (
                    await invoke<boolean>("save_selection_export", {
                      jobId: fileId,
                    })
                  )
                    setMessage("Пакет сохранён.");
                })
              }
            >
              Сохранить ZIP
            </button>
          )}
        </fieldset>
      </form>
      {preview && (
        <div className="workspace-card editor">
          <h3>Предпросмотр отправки</h3>
          <p>Адрес · {preview.value.destination}</p>
          <p>
            Создаваемые вакансии сохраняются в Horilla без публикации. Локальные
            требования, история этапов и заметки доступны в файловом пакете.
          </p>
          <ul className="job-list">
            {preview.value.vacancies.map((item) => (
              <li key={item.external_id}>
                <details>
                  <summary>{item.title}</summary>
                  <p>
                    Компания {item.company_id} · должность{" "}
                    {item.job_position_id} · {item.start_date}
                  </p>
                  <p className="preserved-text">{item.description}</p>
                </details>
              </li>
            ))}
            {preview.value.applications.map((item) => (
              <li key={item.external_id}>
                <details>
                  <summary>
                    {item.name} · {item.stage}
                  </summary>
                  <p>{item.email}</p>
                  <p>{item.pdf?.name ?? "PDF в этом запросе отсутствует"}</p>
                </details>
              </li>
            ))}
          </ul>
          {(preview.value.issues.length > 0 ||
            preview.value.file_only.length > 0) && (
            <ul className="job-list">
              {preview.value.issues.map((item) => (
                <li key={item.external_id + item.code}>
                  {item.external_id} · {statusLabels[item.code] ?? item.code}
                </li>
              ))}
              {preview.value.file_only.map((item) => (
                <li key={item.kind}>
                  {groupLabels[item.kind] ?? item.kind} · в файл ({item.count})
                </li>
              ))}
            </ul>
          )}
          <form
            onSubmit={(event) => {
              event.preventDefault();
              void action(async () => {
                key.current ??= newRequestKey();
                const job = await native<S["Job"]>("confirm_horilla_export", {
                  body: {
                    ...preview.body,
                    preview_digest: preview.value.digest,
                  },
                  idempotencyKey: key.current,
                });
                key.current = undefined;
                setJobId(job.id);
              });
            }}
          >
            <label className="inline-check">
              <input type="checkbox" required />
              Подтверждаю передачу показанных полей в указанную Horilla
            </label>
            <button disabled={busy || active}>
              {queued.job?.result?.failed || queued.job?.state === "failed"
                ? "Повторить экспорт"
                : "Экспортировать в Horilla"}
            </button>
          </form>
        </div>
      )}
      {active && (
        <p role="status">
          Отправлено {queued.job?.progress_count ?? 0} из{" "}
          {queued.job?.total_count ?? "подготавливаем выборку"}.
        </p>
      )}
      {queued.job?.result?.records && (
        <div>
          <h3>Результат выгрузки</h3>
          <ul className="job-list">
            {queued.job.result.records.map((item) => (
              <li key={item.external_id + item.kind}>
                {item.external_id} ·{" "}
                {item.state === "exported"
                  ? `Horilla #${item.remote_id}`
                  : (statusLabels[item.code ?? ""] ?? item.code)}
              </li>
            ))}
          </ul>
        </div>
      )}
      {(problem ||
        write.error ||
        queued.error ||
        queued.job?.error?.message ||
        file.job?.error?.message) && (
        <p role="alert" className="problem">
          {problem ||
            write.error ||
            queued.error ||
            queued.job?.error?.message ||
            file.job?.error?.message}
        </p>
      )}
      {message && <p role="status">{message}</p>}
    </section>
  );
}
