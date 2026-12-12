import type { components } from "../../../packages/contracts/api.generated";
import { stageLabels } from "./Applications";
import { dateTime, useResource } from "./workspace";

type S = components["schemas"];
type Destination =
  "vacancies" | "candidates" | "applications" | "tasks" | "imports";

export default function Overview({
  open,
}: {
  open: (section: Destination) => void;
}) {
  const { data, error, refresh } = useResource<S["Overview"]>("/v1/overview");
  const funnel = (Object.keys(stageLabels) as S["Stage"][]).map((stage) => ({
    stage,
    count:
      data?.applications_by_stage.find((row) => row.stage === stage)?.count ??
      0,
  }));
  const maximum = Math.max(1, ...funnel.map((row) => row.count));
  return (
    <div className="workspace-stack">
      <header className="page-heading">
        <div>
          <h1>Обзор</h1>
          {data && <p>Состояние на {dateTime(data.generated_at)}</p>}
        </div>
        <button className="quiet-button" onClick={refresh}>
          Обновить
        </button>
      </header>
      {error && (
        <p className="problem" role="alert">
          {error}
        </p>
      )}
      {!data && !error && <p role="status">Загружаем обзор…</p>}
      {data && (
        <>
          <div className="overview-counts">
            <button
              onClick={() => open("vacancies")}
              className="workspace-card"
            >
              <span>Открытые вакансии</span>
              <strong>{data.open_vacancies}</strong>
            </button>
            <button
              onClick={() => open("candidates")}
              className="workspace-card"
            >
              <span>Уникальные кандидаты</span>
              <strong>{data.unique_candidates}</strong>
            </button>
            <button
              onClick={() => open("applications")}
              className="workspace-card"
            >
              <span>Заявки вне архива</span>
              <strong>
                {funnel.reduce((count, row) => count + row.count, 0)}
              </strong>
            </button>
          </div>
          {data.unique_candidates === 0 && data.open_vacancies === 0 && (
            <section className="workspace-card editor">
              <h2>Начните с вакансии или кандидата</h2>
              <div className="editor-actions">
                <button
                  className="primary-button"
                  onClick={() => open("vacancies")}
                >
                  Открыть вакансии
                </button>
                <button
                  className="quiet-button"
                  onClick={() => open("imports")}
                >
                  Импортировать резюме
                </button>
              </div>
            </section>
          )}
          <section
            className="workspace-card editor"
            aria-labelledby="overview-funnel"
          >
            <header className="panel-heading">
              <h2 id="overview-funnel">Воронка подбора</h2>
              <button
                className="quiet-button"
                onClick={() => open("applications")}
              >
                Открыть заявки
              </button>
            </header>
            <dl className="overview-funnel">
              {funnel.map(({ stage, count }) => (
                <div key={stage}>
                  <dt>{stageLabels[stage]}</dt>
                  <dd>
                    <meter
                      aria-label={stageLabels[stage]}
                      min={0}
                      max={maximum}
                      value={count}
                    />
                    <strong>{count}</strong>
                  </dd>
                </div>
              ))}
            </dl>
          </section>
          <div className="overview-activity">
            <section className="workspace-card editor">
              <header className="panel-heading">
                <h2>Ближайшие задачи</h2>
                <button className="quiet-button" onClick={() => open("tasks")}>
                  Все задачи
                </button>
              </header>
              <p>Просроченные и со сроком до {dateTime(data.tasks_through)}</p>
              {data.tasks.length === 0 && <p>Срочных задач пока нет.</p>}
              <ul className="record-list">
                {data.tasks.map((task) => (
                  <li key={task.id}>
                    <strong>{task.title}</strong>
                    <small>Срок: {dateTime(task.due_at)}</small>
                  </li>
                ))}
              </ul>
            </section>
            <section className="workspace-card editor">
              <header className="panel-heading">
                <h2>Последние контакты</h2>
                <button
                  className="quiet-button"
                  onClick={() => open("candidates")}
                >
                  Кандидаты
                </button>
              </header>
              <p>С {dateTime(data.contacts_from)}</p>
              {data.contacts.length === 0 && (
                <p>За этот период контактов нет.</p>
              )}
              <ul className="record-list">
                {data.contacts.map((contact) => (
                  <li key={contact.id}>
                    <strong>{contact.display_name}</strong>
                    <small>
                      {contact.kind} · {contact.channel} ·{" "}
                      {dateTime(contact.occurred_at)}
                    </small>
                  </li>
                ))}
              </ul>
            </section>
          </div>
        </>
      )}
    </div>
  );
}
