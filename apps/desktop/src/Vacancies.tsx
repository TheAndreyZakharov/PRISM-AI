import { useEffect, useRef, useState, type FormEvent } from "react";
import type {
  components,
  paths,
} from "../../../packages/contracts/api.generated";
import { LocalApiError, localApi } from "./api";
import { VacancyCharts } from "./Analytics";
import Applications from "./Applications";
import { VacancyFinance } from "./RecruitmentObservations";
import Tasks from "./Tasks";
import ListActions from "./ListActions";
import { minorUnitFactor, useResource } from "./workspace";

type Schemas = components["schemas"];
type Vacancy = Schemas["Vacancy"];
type Criterion = Schemas["Criterion"];
type Requirements = Schemas["Requirements"];
type RequirementsInput = Schemas["RequirementsInput"];
type Page =
  paths["/v1/vacancies"]["get"]["responses"][200]["content"]["application/json"];

const statuses: Record<Vacancy["status"], string> = {
  draft: "Черновик",
  open: "Открыта",
  paused: "На паузе",
  closed: "Закрыта",
};
const transitions: Record<Vacancy["status"], Vacancy["status"][]> = {
  draft: ["open", "closed"],
  open: ["paused", "closed"],
  paused: ["open", "closed"],
  closed: ["open"],
};
const stages = {
  screening: "Первичный отбор",
  assessment: "Тестирование",
  interview: "Интервью",
} as const;
const criterionKinds: Record<Criterion["kind"], string> = {
  skill: "Навык",
  experience: "Опыт",
  education: "Образование",
  certification: "Сертификат",
};

const baseRequirements: RequirementsInput = {
  criteria: [],
  applicable_stages: ["screening", "assessment", "interview"],
  reason: "Первичные требования",
};

function date(value: string) {
  return new Date(value).toLocaleDateString("ru-RU");
}

function errorText(error: unknown) {
  return error instanceof LocalApiError
    ? error.message
    : "Локальный сервис недоступен. Повторите запрос.";
}

function useVacancyWrite() {
  const request = useRef<{ identity: string; key: string } | undefined>(
    undefined,
  );
  return async <T,>(
    method: "POST" | "PATCH",
    path: `/v1/${string}`,
    body: unknown,
  ) => {
    const identity = JSON.stringify([method, path, body]);
    if (request.current?.identity !== identity) {
      request.current = { identity, key: crypto.randomUUID() };
    }
    const data = await localApi<T>(path, {
      method,
      body,
      idempotencyKey: request.current.key,
    });
    request.current = undefined;
    return data;
  };
}

function RequirementsFields({
  value,
  change,
}: {
  value: RequirementsInput;
  change: (value: RequirementsInput) => void;
}) {
  function update(index: number, criterion: Criterion) {
    change({
      ...value,
      criteria: value.criteria.map((item, i) =>
        i === index ? criterion : item,
      ),
    });
  }
  return (
    <div className="requirements-fields">
      <fieldset className="plain-fieldset">
        <legend>Этапы оценки</legend>
        <div className="stage-options">
          {Object.entries(stages).map(([id, label]) => {
            const stage = id as keyof typeof stages;
            return (
              <label key={id}>
                <input
                  type="checkbox"
                  checked={value.applicable_stages.includes(stage)}
                  onChange={(event) =>
                    change({
                      ...value,
                      applicable_stages: event.target.checked
                        ? [...value.applicable_stages, stage]
                        : value.applicable_stages.filter(
                            (item) => item !== stage,
                          ),
                    })
                  }
                />
                {label}
              </label>
            );
          })}
        </div>
      </fieldset>
      {value.criteria.map((criterion, index) => (
        <fieldset className="criterion" key={criterion.key}>
          <legend>Критерий {index + 1}</legend>
          <div className="form-grid">
            <label>
              Название
              <input
                required
                value={criterion.label}
                onChange={(event) =>
                  update(index, { ...criterion, label: event.target.value })
                }
              />
            </label>
            <label>
              Тип
              <select
                value={criterion.kind}
                onChange={(event) =>
                  update(index, {
                    ...criterion,
                    kind: event.target.value as Criterion["kind"],
                  })
                }
              >
                {Object.entries(criterionKinds).map(([kind, label]) => (
                  <option key={kind} value={kind}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Вес, %
              <input
                type="number"
                required
                min="0"
                max="100"
                value={Math.round(criterion.weight * 100)}
                onChange={(event) =>
                  update(index, {
                    ...criterion,
                    weight: Number(event.target.value) / 100,
                  })
                }
              />
            </label>
            {criterion.kind === "experience" && (
              <label>
                Минимальный опыт, мес.
                <input
                  type="number"
                  min="0"
                  value={criterion.minimum_months ?? ""}
                  onChange={(event) =>
                    update(index, {
                      ...criterion,
                      minimum_months:
                        event.target.value === ""
                          ? undefined
                          : Number(event.target.value),
                    })
                  }
                />
              </label>
            )}
            <label>
              Синонимы
              <input
                placeholder="Через запятую"
                defaultValue={criterion.synonyms?.join(", ")}
                onChange={(event) =>
                  update(index, {
                    ...criterion,
                    synonyms: event.target.value
                      .split(",")
                      .map((item) => item.trim())
                      .filter(Boolean),
                  })
                }
              />
            </label>
            <label>
              Как подтвердить
              <input
                value={criterion.evidence_rule ?? ""}
                onChange={(event) =>
                  update(index, {
                    ...criterion,
                    evidence_rule: event.target.value || undefined,
                  })
                }
              />
            </label>
            <label>
              Источник
              <input
                value={criterion.source ?? ""}
                onChange={(event) =>
                  update(index, {
                    ...criterion,
                    source: event.target.value || undefined,
                  })
                }
              />
            </label>
          </div>
          <div className="stage-options">
            <label>
              <input
                type="checkbox"
                checked={criterion.mandatory}
                onChange={(event) =>
                  update(index, {
                    ...criterion,
                    mandatory: event.target.checked,
                  })
                }
              />
              Обязательный
            </label>
            <button
              type="button"
              className="quiet-button"
              onClick={() =>
                change({
                  ...value,
                  criteria: value.criteria.filter((_, i) => i !== index),
                })
              }
            >
              Убрать критерий
            </button>
          </div>
        </fieldset>
      ))}
      <button
        className="quiet-button"
        type="button"
        onClick={() =>
          change({
            ...value,
            criteria: [
              ...value.criteria,
              {
                key: crypto.randomUUID(),
                label: "",
                kind: "skill",
                mandatory: true,
                weight: 1,
              },
            ],
          })
        }
      >
        Добавить критерий
      </button>
    </div>
  );
}

function VacancyForm({
  record,
  close,
  saved,
}: {
  record?: Vacancy;
  close: () => void;
  saved: (record: Vacancy) => void;
}) {
  const [requirements, setRequirements] = useState(baseRequirements);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const write = useVacancyWrite();

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const text = (key: string) => String(data.get(key) ?? "").trim();
    const currency = text("currency").toUpperCase() || null;
    const factor = minorUnitFactor(currency || undefined);
    const money = (key: string) =>
      text(key) ? Math.round(Number(text(key)) * factor) : null;
    const fields = {
      title: text("title"),
      role_family: text("role_family"),
      department: text("department") || null,
      seniority: text("seniority") || null,
      location: text("location") || null,
      work_format: text("work_format") || null,
      team: text("team") || null,
      description: text("description"),
      salary_min_minor: money("minimum"),
      salary_max_minor: money("maximum"),
      salary_currency: currency,
    };
    setBusy(true);
    setProblem("");
    try {
      const result = record
        ? await write<Vacancy>("PATCH", `/v1/vacancies/${record.id}`, fields)
        : await write<Vacancy>("POST", "/v1/vacancies", {
            ...fields,
            requirements,
          });
      saved(result);
    } catch (error) {
      setProblem(errorText(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form
      className="workspace-card editor"
      onSubmit={(event) => void submit(event)}
    >
      <h2>{record ? "Редактирование вакансии" : "Новая вакансия"}</h2>
      <div className="form-grid">
        <label>
          Название
          <input autoFocus required name="title" defaultValue={record?.title} />
        </label>
        <label>
          Семейство должностей
          <input
            required
            name="role_family"
            defaultValue={record?.role_family}
          />
        </label>
        <label>
          Подразделение
          <input name="department" defaultValue={record?.department ?? ""} />
        </label>
        <label>
          Уровень
          <input name="seniority" defaultValue={record?.seniority ?? ""} />
        </label>
        <label>
          Локация
          <input name="location" defaultValue={record?.location ?? ""} />
        </label>
        <label>
          Формат работы
          <input name="work_format" defaultValue={record?.work_format ?? ""} />
        </label>
        <label>
          Команда
          <input name="team" defaultValue={record?.team ?? ""} />
        </label>
        <label>
          Валюта
          <input
            name="currency"
            pattern="[A-Za-z]{3}"
            maxLength={3}
            placeholder="RUB"
            defaultValue={record?.salary_currency ?? ""}
          />
        </label>
        <label>
          Оплата от
          <input
            type="number"
            min="0"
            step="any"
            name="minimum"
            defaultValue={
              record?.salary_min_minor == null
                ? ""
                : record.salary_min_minor /
                  minorUnitFactor(record.salary_currency ?? undefined)
            }
          />
        </label>
        <label>
          Оплата до
          <input
            type="number"
            min="0"
            step="any"
            name="maximum"
            defaultValue={
              record?.salary_max_minor == null
                ? ""
                : record.salary_max_minor /
                  minorUnitFactor(record.salary_currency ?? undefined)
            }
          />
        </label>
      </div>
      <label>
        Описание
        <textarea
          rows={4}
          name="description"
          defaultValue={record?.description}
        />
      </label>
      {!record && (
        <RequirementsFields value={requirements} change={setRequirements} />
      )}
      {problem && (
        <p role="alert" className="problem">
          {problem}
        </p>
      )}
      <div className="editor-actions">
        <button type="submit" className="primary-button" disabled={busy}>
          {record ? "Сохранить" : "Создать вакансию"}
        </button>
        <button type="button" className="quiet-button" onClick={close}>
          Отмена
        </button>
      </div>
    </form>
  );
}

function VacancyDetails({
  record,
  edit,
  saved,
}: {
  record: Vacancy;
  edit: () => void;
  saved: (record: Vacancy) => void;
}) {
  const write = useVacancyWrite();
  const [versions, setVersions] = useState<Requirements[]>([]);
  const [editing, setEditing] = useState<RequirementsInput>();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const path = `/v1/vacancies/${record.id}` as const;

  useEffect(() => {
    let stopped = false;
    void localApi<Requirements[]>(`${path}/requirements`).then(
      (items) => {
        if (!stopped) setVersions(items);
      },
      (error: unknown) => {
        if (!stopped) setProblem(errorText(error));
      },
    );
    return () => {
      stopped = true;
    };
  }, [path, record.requirements_version]);

  async function change(body: Schemas["VacancyUpdate"]) {
    setBusy(true);
    setProblem("");
    try {
      saved(await write<Vacancy>("PATCH", path, body));
    } catch (error) {
      setProblem(errorText(error));
    } finally {
      setBusy(false);
    }
  }

  async function saveVersion(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setProblem("");
    try {
      const version = await write<Requirements>(
        "POST",
        `${path}/requirements`,
        {
          ...editing,
          expected_version: record.requirements_version,
        },
      );
      setVersions((previous) => [version, ...previous]);
      saved({ ...record, requirements_version: version.version });
      setEditing(undefined);
    } catch (error) {
      setProblem(errorText(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="workspace-card editor">
      <header className="panel-heading">
        <div>
          <h2>{record.title}</h2>
          <p>
            {record.role_family} ·{" "}
            {record.archived_at ? "В архиве" : statuses[record.status]}
          </p>
        </div>
      </header>
      {record.description && <p>{record.description}</p>}
      <div className="editor-actions">
        {record.archived_at ? (
          <button
            className="quiet-button"
            disabled={busy}
            onClick={() => void change({ archived: false })}
          >
            Восстановить
          </button>
        ) : (
          <>
            <button className="quiet-button" disabled={busy} onClick={edit}>
              Редактировать
            </button>
            {transitions[record.status].map((status) => (
              <button
                className="quiet-button"
                key={status}
                disabled={busy}
                onClick={() => void change({ status })}
              >
                {status === "open"
                  ? "Открыть"
                  : status === "paused"
                    ? "Приостановить"
                    : "Закрыть"}
              </button>
            ))}
            {record.status !== "open" && (
              <button
                className="quiet-button"
                disabled={busy}
                onClick={() => void change({ archived: true })}
              >
                В архив
              </button>
            )}
          </>
        )}
      </div>
      {problem && (
        <p role="alert" className="problem">
          {problem}
        </p>
      )}
      <div className="panel-heading">
        <h3>Требования</h3>
        {!record.archived_at && !editing && versions[0] && (
          <button
            className="quiet-button"
            onClick={() =>
              setEditing({
                criteria: versions[0].criteria,
                applicable_stages: versions[0].applicable_stages,
                reason: "",
              })
            }
          >
            Новая версия
          </button>
        )}
      </div>
      {editing && (
        <form className="editor" onSubmit={(event) => void saveVersion(event)}>
          <RequirementsFields value={editing} change={setEditing} />
          <label>
            Причина изменений
            <input
              required
              value={editing.reason}
              onChange={(event) =>
                setEditing({ ...editing, reason: event.target.value })
              }
            />
          </label>
          <div className="editor-actions">
            <button className="primary-button" disabled={busy}>
              Сохранить версию
            </button>
            <button
              type="button"
              className="quiet-button"
              onClick={() => setEditing(undefined)}
            >
              Отмена
            </button>
          </div>
        </form>
      )}
      <div className="version-list">
        {versions.map((version) => (
          <details
            key={version.version}
            open={version.version === record.requirements_version}
          >
            <summary>
              Версия {version.version} · {date(version.available_at)}
            </summary>
            <p>{version.reason}</p>
            {version.criteria.length > 0 ? (
              <ul>
                {version.criteria.map((criterion) => (
                  <li key={criterion.key}>
                    {criterion.label} ·{" "}
                    {criterion.mandatory ? "обязательно" : "желательно"}
                  </li>
                ))}
              </ul>
            ) : (
              <p>Критериев пока нет.</p>
            )}
          </details>
        ))}
      </div>
    </section>
  );
}

export default function Vacancies({
  initialId,
  openAnalytics,
  openMarket,
  openApplication,
}: {
  initialId?: string;
  openAnalytics?: (id: string) => void;
  openMarket?: (id: string) => void;
  openApplication?: (id: string) => void;
}) {
  const [cursor, setCursor] = useState<string>();
  const [problem, setProblem] = useState("");
  const [status, setStatus] = useState("");
  const [query, setQuery] = useState("");
  const [archive, setArchive] = useState(false);
  const [sort, setSort] = useState("created_desc");
  const [selected, setSelected] = useState<Vacancy>();
  const [editor, setEditor] = useState<"new" | "edit">();

  useEffect(() => {
    if (!initialId) return;
    let stopped = false;
    void localApi<Vacancy>(`/v1/vacancies/${initialId}`).then(
      (record) => {
        if (!stopped) setSelected(record);
      },
      (error: unknown) => {
        if (!stopped) setProblem(errorText(error));
      },
    );
    return () => {
      stopped = true;
    };
  }, [initialId]);

  const listQuery = {
    q: query || undefined,
    archived: archive ? "only" : "exclude",
    status: status || undefined,
    sort,
  };
  const {
    data: page,
    error: listError,
    refresh,
  } = useResource<Page>("/v1/vacancies", { ...listQuery, cursor });

  function saved(record: Vacancy) {
    setEditor(undefined);
    setSelected(record);
    refresh();
  }

  return (
    <>
      <header className="page-heading">
        <h1>Вакансии</h1>
        <button className="primary-button" onClick={() => setEditor("new")}>
          Создать вакансию
        </button>
      </header>
      <div className="workspace-columns">
        <section
          className="workspace-card vacancy-list"
          aria-label="Список вакансий"
        >
          <form
            className="vacancy-filters"
            onSubmit={(event) => {
              event.preventDefault();
              setCursor(undefined);
              setQuery(
                String(new FormData(event.currentTarget).get("q") ?? "").trim(),
              );
            }}
          >
            <label className="search-field">
              <span className="visually-hidden">Поиск по названию</span>
              <input name="q" placeholder="Поиск по названию" />
            </label>
            <button type="submit" className="quiet-button">
              Найти
            </button>
            <label>
              <span className="visually-hidden">Статус вакансии</span>
              <select
                value={status}
                onChange={(event) => {
                  setCursor(undefined);
                  setStatus(event.target.value);
                }}
              >
                <option value="">Все статусы</option>
                {Object.entries(statuses).map(([key, label]) => (
                  <option key={key} value={key}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label className="archive-toggle">
              <input
                type="checkbox"
                checked={archive}
                onChange={(event) => {
                  setCursor(undefined);
                  setArchive(event.target.checked);
                }}
              />
              Архив
            </label>
            <label>
              <span className="visually-hidden">Порядок вакансий</span>
              <select
                value={sort}
                onChange={(event) => {
                  setSort(event.target.value);
                  setCursor(undefined);
                }}
              >
                <option value="created_desc">Сначала новые</option>
                <option value="created_asc">Сначала ранние</option>
                <option value="title_asc">По названию</option>
              </select>
            </label>
          </form>
          <ListActions
            key={JSON.stringify(listQuery)}
            kind="vacancies"
            query={listQuery}
            list={page}
            archived={archive}
            onChange={() => {
              setSelected(undefined);
              refresh();
            }}
          />
          {(problem || listError) && (
            <p role="alert" className="problem">
              {problem || listError}
            </p>
          )}
          {!page && !problem && !listError && (
            <p className="empty-state">Загружаем вакансии…</p>
          )}
          {page?.items.length === 0 && (
            <p className="empty-state">
              {archive
                ? "В архиве пока нет вакансий."
                : "Вакансий по выбранным условиям нет."}
            </p>
          )}
          <ul>
            {page?.items.map((record) => (
              <li key={record.id}>
                <button
                  type="button"
                  className={`vacancy-row ${selected?.id === record.id ? "is-selected" : ""}`}
                  onClick={() => {
                    setSelected(record);
                    setEditor(undefined);
                  }}
                >
                  <div>
                    <strong>{record.title}</strong>
                    <span>
                      {[record.role_family, record.location]
                        .filter(Boolean)
                        .join(" · ")}
                    </span>
                  </div>
                  <span className={`status-label ${record.status}`}>
                    {record.archived_at ? "В архиве" : statuses[record.status]}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {(cursor || page?.next_cursor) && (
            <div className="job-pagination">
              {cursor && (
                <button
                  className="quiet-button"
                  onClick={() => setCursor(undefined)}
                >
                  К первым
                </button>
              )}
              {page?.next_cursor && (
                <button
                  className="quiet-button"
                  onClick={() => setCursor(page.next_cursor ?? undefined)}
                >
                  Далее
                </button>
              )}
            </div>
          )}
        </section>
        {editor ? (
          <VacancyForm
            key={editor === "new" ? "new" : selected?.id}
            record={editor === "edit" ? selected : undefined}
            close={() => setEditor(undefined)}
            saved={saved}
          />
        ) : (
          selected && (
            <div className="workspace-stack" key={selected.id}>
              <VacancyDetails
                record={selected}
                edit={() => setEditor("edit")}
                saved={saved}
              />
              <VacancyCharts
                vacancyId={selected.id}
                openApplication={openApplication}
              />
              <div className="editor-actions">
                {openAnalytics && (
                  <button
                    className="quiet-button"
                    onClick={() => openAnalytics(selected.id)}
                  >
                    Все отчёты по вакансии
                  </button>
                )}
                {openMarket && (
                  <button
                    type="button"
                    className="quiet-button"
                    onClick={() => openMarket(selected.id)}
                  >
                    Сравнить с рынком
                  </button>
                )}
              </div>
              <VacancyFinance vacancy={selected} />
              <Applications scope={{ vacancy: selected }} inline />
              <Tasks scope={{ vacancy: selected }} inline />
            </div>
          )
        )}
      </div>
    </>
  );
}
