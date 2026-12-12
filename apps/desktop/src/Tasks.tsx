import { useState, type FormEvent } from "react";
import type { components } from "../../../packages/contracts/api.generated";
import EntityPicker from "./EntityPicker";
import ListActions from "./ListActions";
import {
  dateTime,
  formValue,
  localTimeInput,
  useLocalWrite,
  useResource,
} from "./workspace";

type S = components["schemas"];
type Task = S["Task"];
type Scope = { candidate?: S["Candidate"]; vacancy?: S["Vacancy"] };
type Page = { items: Task[]; next_cursor: string | null };

const statusLabels: Record<S["TaskStatus"], string> = {
  open: "Открыта",
  in_progress: "В работе",
  done: "Выполнена",
  cancelled: "Отменена",
};
const priorityLabels = {
  low: "Низкий",
  normal: "Обычный",
  high: "Высокий",
} as const;

function TaskForm({
  record,
  scope,
  cancel,
  saved,
}: {
  record?: Task;
  scope: Scope;
  cancel: () => void;
  saved: () => void;
}) {
  const [candidateId, setCandidateId] = useState(
    scope.candidate?.id ?? record?.candidate_id ?? "",
  );
  const [vacancyId, setVacancyId] = useState(
    scope.vacancy?.id ?? record?.vacancy_id ?? "",
  );
  const { busy, error, write } = useLocalWrite();

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const due = formValue(values, "due_at");
    const body: S["TaskInput"] = {
      title: formValue(values, "title"),
      candidate_id: candidateId || null,
      vacancy_id: vacancyId || null,
      assignee: formValue(values, "assignee") || null,
      status: formValue(values, "status") as S["TaskStatus"],
      priority: formValue(values, "priority") as keyof typeof priorityLabels,
      due_at: due ? new Date(due).toISOString() : null,
    };
    if (record) {
      const changes = { ...body } as S["TaskUpdate"];
      if (body.candidate_id === record.candidate_id)
        delete changes.candidate_id;
      if (body.vacancy_id === record.vacancy_id) delete changes.vacancy_id;
      void write<Task>("PATCH", `/v1/tasks/${record.id}`, changes, saved);
    } else {
      void write<Task>("POST", "/v1/tasks", body, saved);
    }
  }
  return (
    <form className="workspace-card editor" onSubmit={submit}>
      <h3>{record ? "Редактирование задачи" : "Новая задача"}</h3>
      <label>
        Что нужно сделать
        <input name="title" required defaultValue={record?.title} />
      </label>
      <div className="form-grid">
        <label>
          Исполнитель
          <input name="assignee" defaultValue={record?.assignee ?? ""} />
        </label>
        <label>
          Срок
          <input
            name="due_at"
            type="datetime-local"
            step="1"
            defaultValue={
              record?.due_at ? localTimeInput(new Date(record.due_at)) : ""
            }
          />
        </label>
        <label>
          Приоритет
          <select name="priority" defaultValue={record?.priority ?? "normal"}>
            {Object.entries(priorityLabels).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Статус
          <select name="status" defaultValue={record?.status ?? "open"}>
            {Object.entries(statusLabels).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </div>
      {!scope.candidate && (
        <EntityPicker
          kind="candidates"
          label="Кандидат"
          value={candidateId}
          onChange={setCandidateId}
        />
      )}
      {!scope.vacancy && (
        <EntityPicker
          kind="vacancies"
          label="Вакансия"
          value={vacancyId}
          onChange={setVacancyId}
        />
      )}
      {error && (
        <p className="problem" role="alert">
          {error}
        </p>
      )}
      <div className="editor-actions">
        <button className="primary-button" disabled={busy}>
          Сохранить задачу
        </button>
        <button className="quiet-button" type="button" onClick={cancel}>
          Отмена
        </button>
      </div>
    </form>
  );
}

export default function Tasks({
  scope = {},
  inline = false,
}: {
  scope?: Scope;
  inline?: boolean;
}) {
  const [editor, setEditor] = useState<Task | "new">();
  const [status, setStatus] = useState("");
  const [cursor, setCursor] = useState<string>();
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState("due_asc");
  const listQuery = {
    candidate_id: scope.candidate?.id,
    vacancy_id: scope.vacancy?.id,
    status: status || undefined,
    q: query || undefined,
    sort,
  };
  const tasks = useResource<Page>("/v1/tasks", { ...listQuery, cursor });
  const { busy, error, write } = useLocalWrite();
  const canCreate =
    !scope.candidate?.archived_at && !scope.vacancy?.archived_at;
  function saved() {
    setEditor(undefined);
    tasks.refresh();
  }
  return (
    <section
      className={inline ? "linked-workspace" : "workspace-stack"}
      aria-label="Задачи"
    >
      <header className={inline ? "panel-heading" : "page-heading"}>
        {inline ? <h3>Задачи</h3> : <h1>Задачи</h1>}
        {canCreate && (
          <button
            className={inline ? "quiet-button" : "primary-button"}
            onClick={() => setEditor("new")}
          >
            Создать задачу
          </button>
        )}
      </header>
      {editor && (
        <TaskForm
          key={editor === "new" ? "new" : editor.id}
          record={editor === "new" ? undefined : editor}
          scope={scope}
          cancel={() => setEditor(undefined)}
          saved={saved}
        />
      )}
      <section
        className="workspace-card vacancy-list"
        aria-label="Список задач"
      >
        <form
          className="vacancy-filters"
          onSubmit={(event) => {
            event.preventDefault();
            setQuery(formValue(new FormData(event.currentTarget), "q"));
            setCursor(undefined);
          }}
        >
          <label className="search-field">
            <span className="visually-hidden">Поиск по задачам</span>
            <input name="q" maxLength={200} placeholder="Поиск по задачам" />
          </label>
          <button className="quiet-button" type="submit">
            Найти
          </button>
          <label>
            <span className="visually-hidden">Статус задачи</span>
            <select
              value={status}
              onChange={(event) => {
                setStatus(event.target.value);
                setCursor(undefined);
              }}
            >
              <option value="">Все статусы</option>
              {Object.entries(statusLabels).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span className="visually-hidden">Порядок задач</span>
            <select
              value={sort}
              onChange={(event) => {
                setSort(event.target.value);
                setCursor(undefined);
              }}
            >
              <option value="due_asc">Ближайший срок</option>
              <option value="created_desc">Сначала новые</option>
            </select>
          </label>
        </form>
        <ListActions
          key={JSON.stringify(listQuery)}
          kind="tasks"
          query={listQuery}
          list={tasks.data}
          onChange={tasks.refresh}
        />
        {(tasks.error || error) && (
          <p role="alert" className="problem">
            {tasks.error || error}
          </p>
        )}
        {tasks.data?.items.length === 0 && (
          <p className="empty-state">Задач по этим условиям нет.</p>
        )}
        <ul>
          {tasks.data?.items.map((task) => (
            <li key={task.id} className="task-row">
              <div>
                <strong>{task.title}</strong>
                <small>
                  {statusLabels[task.status ?? "open"]} ·{" "}
                  {priorityLabels[task.priority ?? "normal"]}
                  {task.due_at ? ` · до ${dateTime(task.due_at)}` : ""}
                  {task.assignee ? ` · ${task.assignee}` : ""}
                </small>
              </div>
              <div className="editor-actions">
                <button
                  className="quiet-button"
                  onClick={() => setEditor(task)}
                >
                  Изменить
                </button>
                {(task.status === "open" || task.status === "in_progress") && (
                  <button
                    className="quiet-button"
                    disabled={busy}
                    onClick={() =>
                      void write<Task>(
                        "PATCH",
                        `/v1/tasks/${task.id}`,
                        { status: "done" },
                        tasks.refresh,
                      )
                    }
                  >
                    Выполнено
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
        {(cursor || tasks.data?.next_cursor) && (
          <div className="job-pagination">
            {cursor && (
              <button
                className="quiet-button"
                onClick={() => setCursor(undefined)}
              >
                К первым
              </button>
            )}
            {tasks.data?.next_cursor && (
              <button
                className="quiet-button"
                onClick={() => setCursor(tasks.data?.next_cursor ?? undefined)}
              >
                Далее
              </button>
            )}
          </div>
        )}
      </section>
    </section>
  );
}
