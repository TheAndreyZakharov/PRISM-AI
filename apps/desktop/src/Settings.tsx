import { invoke } from "@tauri-apps/api/core";
import { useState } from "react";
import type {
  components,
  paths,
} from "../../../packages/contracts/api.generated";
import EntityPicker from "./EntityPicker";
import HorillaExport from "./HorillaExport";
import { useJob } from "./Imports";
import IntegrationCredentials from "./IntegrationCredentials";
import { LocalApiError, localApi } from "./api";
import {
  dateTime,
  errorText,
  formValue,
  newRequestKey,
  useLocalWrite,
  useResource,
} from "./workspace";

type S = components["schemas"];
type Job = S["Job"];
type CacheCleanup =
  paths["/v1/storage/cleanup"]["post"]["responses"][200]["content"]["application/json"];
type Storage = {
  profile_path: string;
  profile_bytes: number;
  free_bytes: number;
  components: Record<string, number>;
};
type RestoreFile = { source_handle: string; byte_size: number };
const bytes = (size: number) =>
  `${(size / 1024 / 1024).toLocaleString("ru-RU", { maximumFractionDigits: 1 })} МБ`;
const includeOptions = {
  events: "Истории этапов",
  contacts: "Контакты и данные связи",
  tasks: "Задачи",
  notes: "Заметки",
  documents: "Документы и оригиналы",
  predictions: "Прогнозы модели",
} as const;
const cloudflareModels: Record<S["CloudflareModel"], string> = {
  "@cf/google/gemma-4-26b-a4b-it": "Google Gemma 4 26B A4B",
  "@cf/meta/llama-3.3-70b-instruct-fp8-fast": "Meta Llama 3.3 70B FP8 Fast",
};

export function RecordExport({
  candidateId,
  vacancyId,
}: {
  candidateId?: string;
  vacancyId?: string;
}) {
  const [kind, setKind] = useState<"candidates" | "vacancies">(
    vacancyId ? "vacancies" : "candidates",
  );
  const [chosen, setChosen] = useState("");
  const [ids, setIds] = useState<string[]>([]);
  const [jobId, setJobId] = useState<string>();
  const [message, setMessage] = useState("");
  const [saving, setSaving] = useState(false);
  const status = useJob(jobId);
  const write = useLocalWrite();
  const active =
    !!jobId && ["queued", "running"].includes(status.job?.state ?? "queued");
  return (
    <section className="workspace-card editor">
      <h3>Выгрузка записей</h3>
      <form
        className="editor"
        onSubmit={(event) => {
          event.preventDefault();
          const data = new FormData(event.currentTarget);
          const selection = {
            vacancy_ids: vacancyId
              ? [vacancyId]
              : kind === "vacancies"
                ? [...new Set([...ids, chosen].filter(Boolean))]
                : [],
            candidate_ids: candidateId
              ? [candidateId]
              : kind === "candidates"
                ? [...new Set([...ids, chosen].filter(Boolean))]
                : [],
            include: Object.keys(includeOptions).filter((key) => data.has(key)),
          };
          const mapping: Record<string, string> = {};
          for (const [key, field] of [
            ["candidates.display_name", "candidateMapping"],
            ["vacancies.title", "vacancyMapping"],
          ]) {
            const mapped = formValue(data, field);
            if (mapped) mapping[key] = mapped;
          }
          void write.write<Job>(
            "POST",
            "/v1/exports",
            {
              destination: "local",
              format: formValue(data, "format"),
              selection,
              field_mapping: mapping,
            },
            (job) => {
              setMessage("");
              setJobId(job.id);
            },
          );
        }}
      >
        {!candidateId && !vacancyId && (
          <>
            <label>
              Записи
              <select
                value={kind}
                onChange={(event) => {
                  setKind(event.target.value as typeof kind);
                  setChosen("");
                  setIds([]);
                }}
              >
                <option value="candidates">Кандидаты</option>
                <option value="vacancies">Вакансии</option>
              </select>
            </label>
            <EntityPicker
              kind={kind}
              label="Выберите запись"
              value={chosen}
              onChange={setChosen}
            />
            <div className="editor-actions">
              <button
                type="button"
                className="quiet-button"
                disabled={!chosen}
                onClick={() => {
                  setIds((current) => [...new Set([...current, chosen])]);
                  setChosen("");
                }}
              >
                Добавить к выборке
              </button>
              {ids.length > 0 && (
                <button
                  type="button"
                  className="quiet-button"
                  onClick={() => {
                    setIds([]);
                    setChosen("");
                  }}
                >
                  Сбросить
                </button>
              )}
              <span>
                Выбрано {new Set([...ids, chosen].filter(Boolean)).size}
              </span>
            </div>
          </>
        )}
        <div className="form-grid">
          <label>
            Формат
            <select name="format">
              <option value="csv">CSV</option>
              <option value="json">JSON</option>
            </select>
          </label>
          <label>
            Поле имени кандидата
            <input
              name="candidateMapping"
              placeholder="display_name"
              maxLength={120}
            />
          </label>
          <label>
            Поле названия вакансии
            <input name="vacancyMapping" placeholder="title" maxLength={120} />
          </label>
        </div>
        <fieldset className="plain-fieldset">
          <legend>Дополнительно включить</legend>
          {Object.entries(includeOptions).map(([key, text]) => (
            <label key={key} className="inline-check">
              <input type="checkbox" name={key} />
              {text}
            </label>
          ))}
        </fieldset>
        <label className="inline-check">
          <input type="checkbox" required />
          Выгрузка может содержать персональные данные. Я проверил выборку и
          место хранения.
        </label>
        <button
          className="primary-button"
          disabled={
            write.busy ||
            active ||
            (!candidateId && !vacancyId && !chosen && !ids.length)
          }
        >
          Подготовить выгрузку
        </button>
      </form>
      {active && <p role="status">Собираем выбранные записи…</p>}
      {(write.error || status.error || status.job?.error?.message) && (
        <p className="problem" role="alert">
          {write.error || status.error || status.job?.error?.message}
        </p>
      )}
      {status.job?.result?.download_available && (
        <div className="editor-actions">
          <span>
            Записей {status.job.result.succeeded ?? 0} · замечаний{" "}
            {status.job.result.failed ?? 0}
          </span>
          <button
            className="quiet-button"
            disabled={saving}
            onClick={async () => {
              setMessage("");
              setSaving(true);
              try {
                if (await invoke<boolean>("save_selection_export", { jobId }))
                  setMessage("Выгрузка сохранена.");
              } catch {
                setMessage("Не удалось сохранить выгрузку.");
              } finally {
                setSaving(false);
              }
            }}
          >
            Сохранить ZIP
          </button>
        </div>
      )}
      {message && <p role="status">{message}</p>}
    </section>
  );
}

function BackupControls() {
  const [jobId, setJobId] = useState<string>();
  const [activationId, setActivationId] = useState<string>();
  const [mode, setMode] = useState<"backup" | "restore">("backup");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [problem, setProblem] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [removeId, setRemoveId] = useState<string>();
  const [backupCursor, setBackupCursor] = useState<string>();
  const current = useJob(jobId);
  const activation = useJob(activationId);
  const existing = useResource<{ items: Job[]; next_cursor: string | null }>(
    "/v1/jobs",
    {
      cursor: backupCursor,
      kind: "backup",
      state: "completed",
      limit: 10,
    },
  );
  const active =
    !!jobId && ["queued", "running"].includes(current.job?.state ?? "queued");

  async function backup(form: HTMLFormElement) {
    setBusy(true);
    setMessage("");
    setProblem("");
    try {
      let source: RestoreFile | undefined;
      if (mode === "restore") {
        const uploaded = await invoke<{
          status: number;
          body: RestoreFile | S["Error"];
        } | null>("select_restore_file", { idempotencyKey: newRequestKey() });
        if (!uploaded) return;
        if (uploaded.status !== 201)
          throw new LocalApiError(uploaded.status, uploaded.body as S["Error"]);
        source = uploaded.body as RestoreFile;
      }
      const { handle } = await localApi<{ handle: string }>(
        "/v1/storage/password-handles",
        {
          method: "POST",
          body: { password: String(new FormData(form).get("password") ?? "") },
          idempotencyKey: newRequestKey(),
        },
      );
      form.reset();
      const job = await localApi<Job>(
        source ? "/v1/storage/restores" : "/v1/storage/backups",
        {
          method: "POST",
          idempotencyKey: newRequestKey(),
          body: source
            ? { source_handle: source.source_handle, encryption_handle: handle }
            : {
                destination_handle: crypto.randomUUID(),
                encryption_handle: handle,
              },
        },
      );
      setActivationId(undefined);
      setConfirmed(false);
      setJobId(job.id);
    } catch (failure) {
      setProblem(errorText(failure));
    } finally {
      setBusy(false);
    }
  }

  async function save(job: string) {
    setBusy(true);
    setProblem("");
    setMessage("");
    try {
      if (await invoke<boolean>("save_profile_backup", { jobId: job }))
        setMessage("Копия сохранена.");
      existing.refresh();
    } catch {
      setProblem("Не удалось сохранить копию.");
    } finally {
      setBusy(false);
    }
  }

  async function remove(job: string) {
    setBusy(true);
    setProblem("");
    setMessage("");
    try {
      await localApi(`/v1/storage/backups/${job}`, {
        method: "DELETE",
        body: { confirmation: true },
        idempotencyKey: newRequestKey(),
      });
      setRemoveId(undefined);
      setMessage("Копия удалена из текущего профиля.");
      current.refresh();
      existing.refresh();
    } catch (failure) {
      setProblem(errorText(failure));
    } finally {
      setBusy(false);
    }
  }

  function removeControls(job: string) {
    return removeId === job ? (
      <form
        className="inset-editor editor"
        onSubmit={(event) => {
          event.preventDefault();
          void remove(job);
        }}
      >
        <label className="inline-check">
          <input type="checkbox" required />
          Удалить эту зашифрованную копию из профиля
        </label>
        <p>Файлы, сохранённые отдельно, управляются через Finder.</p>
        <div className="editor-actions">
          <button disabled={busy}>Подтвердить удаление</button>
          <button
            type="button"
            className="quiet-button"
            onClick={() => setRemoveId(undefined)}
          >
            Отмена
          </button>
        </div>
      </form>
    ) : (
      <button
        type="button"
        className="quiet-button"
        disabled={busy}
        onClick={() => setRemoveId(job)}
      >
        Удалить из профиля
      </button>
    );
  }

  return (
    <section className="workspace-card editor">
      <h3>Резервное копирование и восстановление</h3>
      <form
        className="editor"
        onSubmit={(event) => {
          event.preventDefault();
          void backup(event.currentTarget);
        }}
      >
        <label>
          Операция
          <select
            value={mode}
            onChange={(event) => setMode(event.target.value as typeof mode)}
          >
            <option value="backup">Создать зашифрованную копию</option>
            <option value="restore">Проверить копию для восстановления</option>
          </select>
        </label>
        <label>
          Пароль копии
          <input
            type="password"
            name="password"
            minLength={12}
            maxLength={512}
            autoComplete={
              mode === "backup" ? "new-password" : "current-password"
            }
            required
          />
        </label>
        <button className="primary-button" disabled={busy || active}>
          {mode === "backup" ? "Подготовить копию" : "Выбрать файл копии"}
        </button>
      </form>
      {active && (
        <div className="editor-actions">
          <p role="status">Подготавливаем данные…</p>
          <button
            className="quiet-button"
            disabled={busy}
            onClick={async () => {
              if (!jobId) return;
              try {
                await localApi(`/v1/jobs/${jobId}/cancel`, {
                  method: "POST",
                  idempotencyKey: newRequestKey(),
                });
                current.refresh();
              } catch (failure) {
                setProblem(errorText(failure));
              }
            }}
          >
            Отменить
          </button>
        </div>
      )}
      {jobId && current.job?.result?.download_available && (
        <div className="editor-actions">
          <button
            className="quiet-button"
            disabled={busy}
            onClick={() => void save(jobId)}
          >
            Сохранить зашифрованную копию
          </button>
          {removeControls(jobId)}
        </div>
      )}
      {(backupCursor ||
        existing.data?.next_cursor ||
        existing.data?.items.some(
          (job) => job.id !== jobId && job.result?.download_available,
        )) && (
        <details>
          <summary>Ранее подготовленные копии</summary>
          <ul className="record-list">
            {existing.data?.items
              .filter(
                (job) => job.id !== jobId && job.result?.download_available,
              )
              .map((job) => (
                <li key={job.id}>
                  {dateTime(job.created_at)} ·{" "}
                  {bytes(job.result?.byte_size ?? 0)}
                  <button
                    className="quiet-button"
                    disabled={busy}
                    onClick={() => void save(job.id)}
                  >
                    Сохранить
                  </button>
                  {removeControls(job.id)}
                </li>
              ))}
          </ul>
          <div className="job-pagination">
            {backupCursor && (
              <button
                type="button"
                className="quiet-button"
                onClick={() => setBackupCursor(undefined)}
              >
                К первым копиям
              </button>
            )}
            {existing.data?.next_cursor && (
              <button
                type="button"
                className="quiet-button"
                onClick={() =>
                  setBackupCursor(existing.data?.next_cursor ?? undefined)
                }
              >
                Ещё копии
              </button>
            )}
          </div>
        </details>
      )}
      {jobId && current.job?.result?.restore_ready && !activationId && (
        <div className="inset-editor editor">
          <p>
            Копия проверена. При переключении текущий профиль останется
            отдельной папкой.
          </p>
          <label className="inline-check">
            <input
              type="checkbox"
              checked={confirmed}
              onChange={(event) => setConfirmed(event.target.checked)}
            />
            Перейти к проверенному профилю
          </label>
          <button
            className="primary-button"
            disabled={!confirmed || busy}
            onClick={async () => {
              setBusy(true);
              try {
                const job = await localApi<Job>(
                  `/v1/storage/restores/${jobId}/activate`,
                  {
                    method: "POST",
                    idempotencyKey: newRequestKey(),
                  },
                );
                setActivationId(job.id);
              } catch (failure) {
                setProblem(errorText(failure));
              } finally {
                setBusy(false);
              }
            }}
          >
            Подтвердить переключение
          </button>
        </div>
      )}
      {activationId && activation.job?.result?.restart_required && (
        <button
          className="primary-button"
          onClick={() => {
            void invoke("restart_with_profile", { jobId: activationId }).catch(
              (failure) => setProblem(errorText(failure)),
            );
          }}
        >
          Перезапустить приложение с проверенным профилем
        </button>
      )}
      {(problem ||
        current.error ||
        current.job?.error?.message ||
        activation.error ||
        activation.job?.error?.message) && (
        <p className="problem" role="alert">
          {problem ||
            current.error ||
            current.job?.error?.message ||
            activation.error ||
            activation.job?.error?.message}
        </p>
      )}
      {message && <p role="status">{message}</p>}
    </section>
  );
}

export type TextScale = "100" | "125" | "150";

export default function Settings({
  textScale,
  onTextScale,
}: {
  textScale: TextScale;
  onTextScale: (scale: TextScale) => void;
}) {
  const [marketAddress, setMarketAddress] = useState<string | null>(null);
  const settings = useResource<S["Settings"]>("/v1/settings");
  const model = useResource<S["ApprovedModel"]>("/v1/model");
  const storage = useResource<Storage>("/v1/storage/status");
  const write = useLocalWrite();
  const [message, setMessage] = useState("");
  const [savedSettings, setSavedSettings] = useState<S["Settings"]>();
  const config = savedSettings ?? settings.data;
  const cloudflareTarget =
    config?.cloudflare_account_id && config.cloudflare_gateway_id
      ? `${config.cloudflare_account_id}/${config.cloudflare_gateway_id}`
      : undefined;

  return (
    <div className="workspace-stack">
      <header className="page-heading">
        <h1>Настройки</h1>
      </header>
      <section
        className="workspace-card editor"
        aria-labelledby="display-settings"
      >
        <h2 id="display-settings">Отображение</h2>
        <label>
          Размер текста
          <select
            value={textScale}
            onChange={(event) =>
              onTextScale(event.currentTarget.value as TextScale)
            }
          >
            <option value="100">100 %</option>
            <option value="125">125 %</option>
            <option value="150">150 %</option>
          </select>
        </label>
      </section>
      {(settings.error || storage.error || write.error) && (
        <p className="problem" role="alert">
          {settings.error || storage.error || write.error}
        </p>
      )}
      {!config && !settings.error && <p role="status">Загружаем настройки…</p>}
      {!config && settings.error && (
        <button
          type="button"
          className="quiet-button"
          onClick={settings.refresh}
        >
          Повторить загрузку настроек
        </button>
      )}
      {model.data && (
        <section className="workspace-card editor">
          <h3>Локальная модель</h3>
          {model.data.unavailable && <p>{model.data.unavailable}</p>}
          {model.data.version && (
            <>
              <p>
                Версия {model.data.version} · Данные {model.data.dataset}
              </p>
              <div
                className="table-scroll"
                role="region"
                aria-label="Результаты на синтетической тестовой выборке"
                tabIndex={0}
              >
                <table className="workspace-table">
                  <caption>
                    Результаты на синтетической тестовой выборке
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col">Этап</th>
                      <th scope="col">Ошибка Q (MAE)</th>
                      <th scope="col">Охват диапазона</th>
                      <th scope="col">ECE удержания</th>
                      <th scope="col">ECE адаптации</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries({
                      match: "Сопоставление",
                      screening: "Первичный отбор",
                      assessment: "Тестирование",
                      interview: "Интервью",
                      offer: "Оффер",
                    }).map(([stage, label]) => {
                      const metrics = model.data?.metrics[stage];
                      return (
                        metrics && (
                          <tr key={stage}>
                            <th scope="row">{label}</th>
                            <td>
                              {metrics.q_mae.toLocaleString("ru-RU", {
                                maximumFractionDigits: 3,
                              })}
                            </td>
                            <td>
                              {metrics.interval_coverage.toLocaleString(
                                "ru-RU",
                                {
                                  style: "percent",
                                  maximumFractionDigits: 1,
                                },
                              )}
                            </td>
                            <td>
                              {metrics.r12_calibration_error.toLocaleString(
                                "ru-RU",
                                { maximumFractionDigits: 3 },
                              )}
                            </td>
                            <td>
                              {metrics.a_calibration_error.toLocaleString(
                                "ru-RU",
                                { maximumFractionDigits: 3 },
                              )}
                            </td>
                          </tr>
                        )
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </section>
      )}
      {config && (
        <form
          className="workspace-card editor"
          onSubmit={(event) => {
            event.preventDefault();
            const form = new FormData(event.currentTarget);
            void write.write<S["Settings"]>(
              "PATCH",
              "/v1/settings",
              {
                display_name: formValue(form, "organization"),
                timezone: formValue(form, "timezone"),
                trudvsem_api_url: formValue(form, "trudvsemApiUrl") || null,
                horilla_base_url: formValue(form, "horillaUrl") || null,
                plane_base_url: formValue(form, "planeBaseUrl") || null,
                plane_workspace_slug: formValue(form, "planeWorkspace") || null,
                plane_project_id: formValue(form, "planeProject") || null,
                cloudflare_account_id:
                  formValue(form, "cloudflareAccount") || null,
                cloudflare_gateway_id:
                  formValue(form, "cloudflareGateway") || null,
                cloudflare_model: formValue(form, "cloudflareModel"),
                cloudflare_enabled: form.has("cloudflareEnabled"),
              },
              (saved) => {
                setSavedSettings(saved);
                setMarketAddress(null);
                setMessage("Настройки сохранены.");
              },
            );
          }}
        >
          <h3>Профиль</h3>
          <div className="form-grid">
            <label>
              Организация
              <input
                name="organization"
                defaultValue={config.display_name}
                required
                maxLength={200}
              />
            </label>
            <label>
              Часовой пояс
              <input
                name="timezone"
                defaultValue={config.timezone}
                required
                maxLength={100}
              />
            </label>
            <label>
              Валюта учёта
              <output>{config.base_currency}</output>
            </label>
          </div>
          <fieldset className="plain-fieldset">
            <legend>Внешние сервисы</legend>
            <div className="editor">
              <label>
                Адрес API «Работы России»
                <input
                  type="url"
                  name="trudvsemApiUrl"
                  maxLength={400}
                  spellCheck={false}
                  autoCapitalize="none"
                  value={marketAddress ?? config.trudvsem_api_url}
                  onChange={(event) => setMarketAddress(event.target.value)}
                  aria-describedby="trudvsem-api-help"
                />
              </label>
              <div className="field-actions">
                <button
                  type="button"
                  className="quiet-button"
                  onClick={() => setMarketAddress("")}
                >
                  Вернуть стандартный адрес
                </button>
              </div>
              <p id="trudvsem-api-help">
                Для поиска вакансий нужен только HTTPS-адрес API на домене
                trudvsem.ru. Пустое поле при сохранении возвращает стандартный
                адрес.
              </p>
            </div>
            <div className="form-grid">
              <label>
                Адрес Horilla
                <input
                  type="url"
                  name="horillaUrl"
                  defaultValue={config.horilla_base_url ?? ""}
                />
              </label>
              <label>
                Plane API URL
                <input
                  type="url"
                  name="planeBaseUrl"
                  defaultValue={config.plane_base_url ?? "https://api.plane.so"}
                  spellCheck={false}
                  autoCapitalize="none"
                />
              </label>
              <label>
                Plane workspace slug
                <input
                  name="planeWorkspace"
                  defaultValue={config.plane_workspace_slug ?? ""}
                  maxLength={80}
                  spellCheck={false}
                  autoCapitalize="none"
                />
              </label>
              <label>
                Plane project ID
                <input
                  name="planeProject"
                  defaultValue={config.plane_project_id ?? ""}
                  maxLength={100}
                  spellCheck={false}
                  autoCapitalize="none"
                />
              </label>
              <label>
                Cloudflare Account ID
                <input
                  name="cloudflareAccount"
                  defaultValue={config.cloudflare_account_id ?? ""}
                  spellCheck={false}
                  autoCapitalize="none"
                />
              </label>
              <label>
                Cloudflare Gateway ID
                <input
                  name="cloudflareGateway"
                  defaultValue={config.cloudflare_gateway_id ?? ""}
                  spellCheck={false}
                  autoCapitalize="none"
                  aria-describedby="cloudflare-gateway-help"
                />
              </label>
              <label>
                Модель Cloudflare
                <select
                  name="cloudflareModel"
                  defaultValue={config.cloudflare_model}
                >
                  {Object.entries(cloudflareModels).map(([id, label]) => (
                    <option key={id} value={id}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="inline-check">
                <input
                  type="checkbox"
                  name="cloudflareEnabled"
                  defaultChecked={config.cloudflare_enabled}
                />
                Включить Cloudflare
              </label>
            </div>
            <p id="cloudflare-gateway-help">
              Gateway ID можно посмотреть в Cloudflare → AI → AI Gateway.
              Сохраните параметры и токен в разделе «Подключения». Для запуска
              из репозитория также доступен импорт из .env.local.
            </p>
          </fieldset>
          <button className="primary-button" disabled={write.busy}>
            Сохранить настройки
          </button>
        </form>
      )}
      {config && (
        <section className="workspace-card editor">
          <h2>Подключения</h2>
          <div className="form-grid">
            <IntegrationCredentials
              provider="horilla"
              target={config.horilla_base_url ?? undefined}
            />
            <IntegrationCredentials
              provider="plane"
              target={
                config.plane_base_url &&
                config.plane_workspace_slug &&
                config.plane_project_id
                  ? `${config.plane_base_url}/${config.plane_workspace_slug}/${config.plane_project_id}`
                  : undefined
              }
            />
            <IntegrationCredentials
              provider="cloudflare"
              target={cloudflareTarget}
            />
          </div>
        </section>
      )}
      <section className="workspace-card editor">
        <div className="panel-heading">
          <h3>Хранилище</h3>
          <button className="quiet-button" onClick={storage.refresh}>
            Обновить
          </button>
        </div>
        {storage.data && (
          <dl className="record-facts">
            <div>
              <dt>Каталог профиля</dt>
              <dd>{storage.data.profile_path}</dd>
            </div>
            <div>
              <dt>Объём профиля</dt>
              <dd>{bytes(storage.data.profile_bytes)}</dd>
            </div>
            <div>
              <dt>Свободно на диске</dt>
              <dd>{bytes(storage.data.free_bytes)}</dd>
            </div>
            <div>
              <dt>Файлы резюме</dt>
              <dd>{bytes(storage.data.components.documents ?? 0)}</dd>
            </div>
          </dl>
        )}
        <form
          className="editor-actions"
          onSubmit={(event) => {
            event.preventDefault();
            const form = new FormData(event.currentTarget);
            void write.write<CacheCleanup>(
              "POST",
              "/v1/storage/cleanup",
              { older_than_days: Number(formValue(form, "days")) },
              (result) => {
                storage.refresh();
                setMessage(
                  `Удалено выгрузок ${result.removed_exports} и снимков рынка ${result.removed_market_snapshots}.` +
                    (result.pending_files
                      ? ` Ожидают повторной очистки ${result.pending_files}.`
                      : ""),
                );
              },
            );
          }}
        >
          <label>
            Возраст кэша в днях
            <input
              name="days"
              type="number"
              min={1}
              max={3650}
              defaultValue={30}
              required
            />
          </label>
          <label className="inline-check">
            <input type="checkbox" required />
            Удалить устаревшие выгрузки и рыночные снимки
          </label>
          <button className="quiet-button" disabled={write.busy}>
            Очистить кэш
          </button>
        </form>
        {message && <p role="status">{message}</p>}
      </section>
      <BackupControls />
      <HorillaExport
        key={config?.horilla_base_url ?? "no-horilla"}
        configured={!!config?.horilla_base_url}
      />
      <RecordExport />
    </div>
  );
}
