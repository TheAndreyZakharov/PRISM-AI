import { useState, type FormEvent } from "react";
import { invoke } from "@tauri-apps/api/core";
import type { components } from "../../../packages/contracts/api.generated";
import EntityPicker from "./EntityPicker";
import ListActions from "./ListActions";
import { ApplicationMatching, MatchComparison } from "./Matching";
import Forecast from "./Forecast";
import { PostHire } from "./RecruitmentObservations";
import {
  applicationDates,
  dateTime,
  formValue,
  localTimeInput,
  minorUnitFactor,
  newRequestKey,
  useLocalWrite,
  useResource,
} from "./workspace";

type S = components["schemas"];
type Application = S["Application"];
type Stage = S["Stage"];
type Page<T> = { items: T[]; next_cursor: string | null };
type Scope = { candidate?: S["Candidate"]; vacancy?: S["Vacancy"] };

export const stageLabels: Record<Stage, string> = {
  new: "Новая",
  screening: "Первичный отбор",
  assessment: "Тестирование",
  interview: "Интервью",
  offer: "Оффер",
  hired: "Принят на работу",
  rejected: "Отказ",
  withdrawn: "Отозвана",
};
const eventLabels: Record<S["StageEvent"]["event_type"], string> = {
  created: "Отклик",
  transition: "Смена этапа",
  offer_accepted: "Оффер принят",
  offer_revoked: "Принятие отозвано",
  correction: "Исправление",
  requirements_changed: "Требования обновлены",
};
const stagePath: Stage[] = [
  "new",
  "screening",
  "assessment",
  "interview",
  "offer",
  "hired",
];
const evaluationStages: S["AssessmentStage"][] = [
  "screening",
  "assessment",
  "interview",
];
const isAssessment = (stage: Stage): stage is S["AssessmentStage"] =>
  evaluationStages.includes(stage as S["AssessmentStage"]);
const terminal = (stage: Stage) =>
  ["hired", "rejected", "withdrawn"].includes(stage);

export function ApplicationItem({
  application,
  scope,
  choose,
}: {
  application: Application;
  scope: Scope;
  choose: () => void;
}) {
  const vacancy = scope.vacancy ? undefined : application.vacancy_title;
  const candidate = scope.candidate
    ? undefined
    : application.candidate_display_name;
  return (
    <button type="button" className="vacancy-row" onClick={choose}>
      <div>
        <strong>{vacancy ?? candidate ?? "Заявка"}</strong>
        <span>
          {vacancy && candidate ? `${candidate} · ` : ""}
          {dateTime(application.applied_at)}
        </span>
      </div>
      <span className="status-label">
        {application.archived_at ? "В архиве" : stageLabels[application.stage]}
      </span>
    </button>
  );
}

function CandidateApplicationForecast({
  application,
}: {
  application: Application;
}) {
  const [visible, setVisible] = useState(false);
  return (
    <details
      className="editor"
      onToggle={(event) => setVisible(event.currentTarget.open)}
    >
      <summary>Прогноз по этой заявке</summary>
      {visible && (
        <Forecast
          application={application}
          revision={String(application.revision)}
          readOnly
        />
      )}
    </details>
  );
}

function CreateApplication({
  scope,
  saved,
  cancel,
}: {
  scope: Scope;
  saved: (application: Application) => void;
  cancel: () => void;
}) {
  const [candidateId, setCandidateId] = useState(scope.candidate?.id ?? "");
  const [vacancyId, setVacancyId] = useState(scope.vacancy?.id ?? "");
  const [when] = useState(() => localTimeInput());
  const { busy, error, write } = useLocalWrite();
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    void write<Application>(
      "POST",
      "/v1/applications",
      {
        candidate_id: candidateId,
        vacancy_id: vacancyId,
        source: formValue(data, "source"),
        applied_at: new Date(formValue(data, "applied_at")).toISOString(),
      } satisfies S["ApplicationInput"],
      saved,
    );
  }
  return (
    <form className="workspace-card editor" onSubmit={submit}>
      <h3>Новая заявка</h3>
      {!scope.candidate && (
        <EntityPicker
          kind="candidates"
          label="Кандидат"
          value={candidateId}
          onChange={setCandidateId}
          required
        />
      )}
      {!scope.vacancy && (
        <EntityPicker
          kind="vacancies"
          label="Вакансия"
          value={vacancyId}
          onChange={setVacancyId}
          required
          openOnly
        />
      )}
      <div className="form-grid">
        <label>
          Источник отклика
          <input
            name="source"
            required
            defaultValue={scope.candidate?.source ?? ""}
          />
        </label>
        <label>
          Дата отклика
          <input
            name="applied_at"
            type="datetime-local"
            step="1"
            defaultValue={when}
            required
          />
        </label>
      </div>
      {error && (
        <p className="problem" role="alert">
          {error}
        </p>
      )}
      <div className="editor-actions">
        <button className="primary-button" disabled={busy}>
          Сохранить заявку
        </button>
        <button type="button" className="quiet-button" onClick={cancel}>
          Отмена
        </button>
      </div>
    </form>
  );
}

function StageForm({
  application,
  requirement,
  events,
  onSaved,
  cancel,
}: {
  application: Application;
  requirement?: S["Requirements"];
  events: S["StageEvent"][];
  onSaved: () => void;
  cancel: () => void;
}) {
  const [mode, setMode] = useState<S["StageCommand"]["action"]>(
    terminal(application.stage) ? "correction" : "transition",
  );
  const [when] = useState(() => localTimeInput());
  const { busy, error, write } = useLocalWrite();
  const previous = [...events]
    .reverse()
    .find(
      (event) =>
        event.event_type === "transition" ||
        event.event_type === "correction" ||
        event.event_type === "offer_accepted" ||
        event.event_type === "offer_revoked",
    );
  const correction =
    previous?.event_type === "transition" ? previous : undefined;
  const base =
    mode === "correction" ? correction?.from_stage : application.stage;
  const following =
    base &&
    stagePath
      .slice(stagePath.indexOf(base) + 1)
      .find(
        (stage) =>
          !isAssessment(stage) ||
          requirement?.applicable_stages.includes(stage),
      );
  let targets: Stage[] = mode === "transition" ? ["rejected", "withdrawn"] : [];
  if (following && base && !terminal(base)) targets = [following, ...targets];
  if (mode === "correction" && base && base !== application.stage)
    targets = [
      ...new Set([base, "rejected" as const, "withdrawn" as const, ...targets]),
    ];
  const hasAccepted =
    [...events]
      .reverse()
      .find(
        (event) =>
          event.event_type === "offer_accepted" ||
          event.event_type === "offer_revoked",
      )?.event_type === "offer_accepted";
  const targetRequired = mode === "transition" || mode === "correction";

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const body: S["StageCommand"] = {
      action: mode,
      expected_revision: application.revision,
      occurred_at: new Date(formValue(data, "occurred_at")).toISOString(),
      reason: formValue(data, "reason"),
      ...(targetRequired
        ? { to_stage: formValue(data, "stage") as Stage }
        : {}),
      ...(mode === "correction"
        ? { corrects_sequence: correction?.sequence }
        : {}),
    };
    void write<S["StageEvent"]>(
      "POST",
      `/v1/applications/${application.id}/events`,
      body,
      onSaved,
    );
  }

  return (
    <form className="editor inset-editor" onSubmit={submit}>
      <div className="form-grid">
        <label>
          Действие
          <select
            value={mode}
            onChange={(event) => setMode(event.target.value as typeof mode)}
          >
            {!terminal(application.stage) && (
              <option value="transition">Записать решение по этапу</option>
            )}
            {application.stage === "offer" &&
              (!hasAccepted ? (
                <option value="offer_accepted">
                  Подтвердить принятие оффера
                </option>
              ) : (
                <option value="offer_revoked">Отозвать принятие оффера</option>
              ))}
            {correction && (
              <option value="correction">Исправить последний переход</option>
            )}
          </select>
        </label>
        {targetRequired && (
          <label>
            Этап
            <select
              required
              name="stage"
              key={mode}
              defaultValue={targets[0] ?? ""}
            >
              {targets.length === 0 && (
                <option value="">Нет доступных переходов</option>
              )}
              {targets.map((stage) => (
                <option key={stage} value={stage}>
                  {stageLabels[stage]}
                </option>
              ))}
            </select>
          </label>
        )}
        <label>
          Дата события
          <input
            name="occurred_at"
            type="datetime-local"
            step="1"
            required
            defaultValue={when}
          />
        </label>
        <label>
          Причина решения
          <input name="reason" required maxLength={10000} />
        </label>
      </div>
      {error && (
        <p className="problem" role="alert">
          {error}
        </p>
      )}
      <div className="editor-actions">
        <button
          className="primary-button"
          disabled={
            busy ||
            (targetRequired && targets.length === 0) ||
            (mode === "correction" && !correction)
          }
        >
          Сохранить событие
        </button>
        <button type="button" className="quiet-button" onClick={cancel}>
          Отмена
        </button>
      </div>
    </form>
  );
}

function AssessmentForm({
  application,
  onSaved,
  cancel,
}: {
  application: Application;
  onSaved: () => void;
  cancel: () => void;
}) {
  const [when] = useState(() => localTimeInput());
  const { busy, error, write } = useLocalWrite();
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!isAssessment(application.stage)) return;
    const data = new FormData(event.currentTarget);
    void write<S["Assessment"]>(
      "POST",
      `/v1/applications/${application.id}/assessments`,
      {
        stage: application.stage,
        score_basis_points: Math.round(Number(formValue(data, "score")) * 100),
        author: formValue(data, "author"),
        source: formValue(data, "source"),
        comment: formValue(data, "comment"),
        occurred_at: new Date(formValue(data, "occurred_at")).toISOString(),
      } satisfies S["AssessmentInput"],
      onSaved,
    );
  }
  return (
    <form className="editor inset-editor" onSubmit={submit}>
      <div className="form-grid">
        <label>
          Оценка, %
          <input
            required
            name="score"
            type="number"
            min="0"
            max="100"
            step="0.01"
          />
        </label>
        <label>
          Кто оценил
          <input required name="author" />
        </label>
        <label>
          Источник оценки
          <input required name="source" />
        </label>
        <label>
          Дата оценки
          <input
            required
            name="occurred_at"
            type="datetime-local"
            step="1"
            defaultValue={when}
          />
        </label>
      </div>
      <label>
        Комментарий
        <textarea name="comment" rows={3} />
      </label>
      {error && (
        <p className="problem" role="alert">
          {error}
        </p>
      )}
      <div className="editor-actions">
        <button className="primary-button" disabled={busy}>
          Сохранить оценку
        </button>
        <button type="button" className="quiet-button" onClick={cancel}>
          Отмена
        </button>
      </div>
    </form>
  );
}

function ChangeApplication({
  application,
  versions,
  onSaved,
}: {
  application: Application;
  versions: S["Requirements"][];
  onSaved: () => void;
}) {
  const { busy, error, write } = useLocalWrite();
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const target = formValue(values, "change");
    const change =
      target === "archive" || target === "restore"
        ? { archived: target === "archive" }
        : { requirements_version: Number(target) };
    await write<Application>(
      "PATCH",
      `/v1/applications/${application.id}`,
      {
        ...change,
        expected_revision: application.revision,
        reason: formValue(values, "reason"),
      } satisfies S["ApplicationUpdate"],
      onSaved,
    );
  }
  return (
    <form
      className="editor inset-editor"
      onSubmit={(event) => void submit(event)}
    >
      <label>
        Действие
        <select name="change" required>
          <option value={application.archived_at ? "restore" : "archive"}>
            {application.archived_at
              ? "Восстановить из архива"
              : "Архивировать заявку"}
          </option>
          {!application.archived_at &&
            versions
              .filter(
                (version) =>
                  version.version !== application.requirements_version,
              )
              .map((version) => (
                <option key={version.version} value={version.version}>
                  Перейти на требования версии {version.version}
                </option>
              ))}
        </select>
      </label>
      <label>
        Причина
        <input name="reason" required />
      </label>
      {error && (
        <p className="problem" role="alert">
          {error}
        </p>
      )}
      <button className="primary-button" disabled={busy}>
        Подтвердить
      </button>
    </form>
  );
}

function ApplicationPay({ application }: { application: Application }) {
  const path = `/v1/applications/${application.id}/pay-expectation` as const;
  const resource = useResource<S["ApplicationPayExpectation"]>(path);
  const write = useLocalWrite();
  const value = resource.data;
  const current = value?.expectation;
  const currency = current?.currency ?? "RUB";
  const amount = current
    ? current.amount_minor / minorUnitFactor(currency)
    : null;
  return (
    <details className="inset-editor editor">
      <summary>
        Зарплатные ожидания
        {amount != null
          ? ` · ${amount.toLocaleString("ru-RU")} ${currency} в месяц`
          : ""}
      </summary>
      {(resource.error || write.error) && (
        <p role="alert" className="problem">
          {write.error || resource.error}
        </p>
      )}
      {!value && !resource.error && <p role="status">Загружаем ожидания…</p>}
      {value && !application.archived_at && (
        <form
          key={value.revision}
          className="editor"
          onSubmit={(event) => {
            event.preventDefault();
            const form = new FormData(event.currentTarget);
            const code = formValue(form, "currency").toUpperCase();
            const amountMinor = Math.round(
              Number(formValue(form, "amount")) * minorUnitFactor(code),
            );
            void write.write(
              "PATCH",
              path,
              {
                expected_revision: value.revision,
                expectation: { amount_minor: amountMinor, currency: code },
              },
              resource.refresh,
            );
          }}
        >
          <div className="form-grid">
            <label>
              Сумма в месяц
              <input
                name="amount"
                type="number"
                min={0}
                step="any"
                defaultValue={amount ?? undefined}
                required
              />
            </label>
            <label>
              Код валюты
              <input
                name="currency"
                pattern="[A-Za-z]{3}"
                maxLength={3}
                defaultValue={currency}
                required
              />
            </label>
          </div>
          <div className="editor-actions">
            <button className="quiet-button" disabled={write.busy}>
              Сохранить ожидания
            </button>
            {current && (
              <button
                type="button"
                className="quiet-button"
                disabled={write.busy}
                onClick={() =>
                  void write.write(
                    "PATCH",
                    path,
                    { expected_revision: value.revision, expectation: null },
                    resource.refresh,
                  )
                }
              >
                Очистить ожидания
              </button>
            )}
          </div>
        </form>
      )}
    </details>
  );
}

export function ApplicationDetail({
  id,
  onChanged,
  back,
}: {
  id: string;
  onChanged: () => void;
  back: () => void;
}) {
  const [panel, setPanel] = useState<"stage" | "assessment" | "change">();
  const [eventCursor, setEventCursor] = useState<string>();
  const [revision, setRevision] = useState(0);
  const [planeKind, setPlaneKind] =
    useState<S["PlaneWorkItemInput"]["task_kind"]>("screening_followup");
  const [planeDate, setPlaneDate] = useState("");
  const [planeBusy, setPlaneBusy] = useState(false);
  const [planeMessage, setPlaneMessage] = useState("");
  const [planeProblem, setPlaneProblem] = useState("");
  const path = `/v1/applications/${id}` as const;
  const detail = useResource<Application>(path, {}, revision);
  const { data: application } = detail;
  const vacancy = useResource<S["Vacancy"]>(
    application ? `/v1/vacancies/${application.vacancy_id}` : undefined,
  );
  const candidate = useResource<S["Candidate"]>(
    application ? `/v1/candidates/${application.candidate_id}` : undefined,
  );
  const requirements = useResource<S["Requirements"][]>(
    application
      ? `/v1/vacancies/${application.vacancy_id}/requirements`
      : undefined,
  );
  const events = useResource<Page<S["StageEvent"]>>(
    `${path}/events`,
    { limit: 100, cursor: eventCursor },
    revision,
  );
  const assessments = useResource<S["Assessment"][]>(
    `${path}/assessments`,
    {},
    revision,
  );
  const planeLinks = useResource<{ items: S["PlaneWorkItemLink"][] }>(
    application ? `/v1/integrations/plane/work-items/${id}` : undefined,
    {},
    revision,
  );
  const active = !application?.archived_at;
  const problem =
    detail.error ||
    vacancy.error ||
    candidate.error ||
    requirements.error ||
    events.error ||
    assessments.error ||
    planeLinks.error;
  const currentEvents = events.data?.items ?? [];
  const stageActions = !events.data?.next_cursor && events.data;

  function saved() {
    setPanel(undefined);
    setRevision((value) => value + 1);
    onChanged();
  }
  return (
    <article className="workspace-card editor">
      <header className="panel-heading">
        <h3>{vacancy.data?.title ?? "Заявка"}</h3>
        <button className="quiet-button" onClick={back}>
          К списку
        </button>
      </header>
      {problem && (
        <p className="problem" role="alert">
          {problem}
        </p>
      )}
      {!application && !detail.error && <p>Загружаем заявку…</p>}
      {application && (
        <>
          <p>
            {candidate.data?.display_name} · {stageLabels[application.stage]}
            {application.archived_at ? " · В архиве" : ""}
          </p>
          <p>
            Отклик {dateTime(application.applied_at)} · {application.source} ·
            Требования версии {application.requirements_version}
          </p>
          <ApplicationMatching application={application} onSnapshot={saved} />
          <ApplicationPay application={application} />
          <section className="workspace-card editor" aria-label="Задачи Plane">
            <h4>Задачи команды в Plane</h4>
            <p>
              Создаётся только общая задача и технический ID заявки. Имя,
              контакты, резюме, заметки, оценки и прогнозы не отправляются.
            </p>
            <div className="editor-actions">
              <label>
                Тип задачи
                <select
                  value={planeKind}
                  onChange={(event) =>
                    setPlaneKind(
                      event.target
                        .value as S["PlaneWorkItemInput"]["task_kind"],
                    )
                  }
                >
                  <option value="screening_followup">
                    Проверить результат отбора
                  </option>
                  <option value="interview_feedback">
                    Собрать отзывы по интервью
                  </option>
                  <option value="offer_coordination">
                    Согласовать подготовку предложения
                  </option>
                </select>
              </label>
              <label>
                Срок, если нужен
                <input
                  type="date"
                  value={planeDate}
                  onChange={(event) => setPlaneDate(event.target.value)}
                />
              </label>
              <button
                type="button"
                className="quiet-button"
                disabled={!active || planeBusy}
                onClick={() => {
                  setPlaneBusy(true);
                  setPlaneMessage("");
                  setPlaneProblem("");
                  void invoke<{
                    status: number;
                    body: S["PlaneWorkItemLink"] | S["Error"];
                  }>("create_plane_work_item", {
                    body: {
                      application_id: id,
                      task_kind: planeKind,
                      ...(planeDate ? { target_date: planeDate } : {}),
                    },
                    idempotencyKey: newRequestKey(),
                  })
                    .then(
                      (response) => {
                        if ("message" in response.body) {
                          setPlaneProblem(response.body.message);
                        } else {
                          setPlaneMessage(
                            "Задача Plane создана или обновлена.",
                          );
                          setRevision((value) => value + 1);
                        }
                      },
                      (error: unknown) =>
                        setPlaneProblem(
                          error instanceof Error
                            ? error.message
                            : "Не удалось связаться с Plane.",
                        ),
                    )
                    .finally(() => setPlaneBusy(false));
                }}
              >
                {planeBusy ? "Отправляем…" : "Создать задачу в Plane"}
              </button>
            </div>
            {planeMessage && <p role="status">{planeMessage}</p>}
            {planeProblem && (
              <p role="alert" className="problem">
                {planeProblem}
              </p>
            )}
            <ul className="record-list">
              {planeLinks.data?.items.map((item) => (
                <li key={`${item.task_kind}:${item.identifier}`}>
                  <a href={item.url} target="_blank" rel="noreferrer">
                    {item.identifier} · {item.task_kind}
                  </a>
                  <small>Состояние Plane: {item.state ?? "не указано"}</small>
                </li>
              ))}
            </ul>
          </section>
          <Forecast
            key={application.id}
            application={application}
            revision={`${revision}:${application.revision}`}
          />
          {application.stage === "hired" && (
            <PostHire application={application} />
          )}
          <div className="editor-actions">
            {active &&
              stageActions &&
              (!terminal(application.stage) ||
                [...currentEvents]
                  .reverse()
                  .find(
                    (event) =>
                      event.event_type === "transition" ||
                      event.event_type === "correction" ||
                      event.event_type === "offer_revoked" ||
                      event.event_type === "offer_accepted",
                  )?.event_type === "transition") && (
                <button
                  className="quiet-button"
                  onClick={() =>
                    setPanel(panel === "stage" ? undefined : "stage")
                  }
                >
                  Этап и решение
                </button>
              )}
            {active && isAssessment(application.stage) && (
              <button
                className="quiet-button"
                onClick={() =>
                  setPanel(panel === "assessment" ? undefined : "assessment")
                }
              >
                Добавить оценку
              </button>
            )}
            <button
              className="quiet-button"
              onClick={() =>
                setPanel(panel === "change" ? undefined : "change")
              }
            >
              {active ? "Архив и требования" : "Восстановить заявку"}
            </button>
          </div>
          {panel === "stage" && stageActions && (
            <StageForm
              application={application}
              requirement={requirements.data?.find(
                (version) =>
                  version.version === application.requirements_version,
              )}
              events={currentEvents}
              onSaved={saved}
              cancel={() => setPanel(undefined)}
            />
          )}
          {panel === "assessment" && (
            <AssessmentForm
              application={application}
              onSaved={saved}
              cancel={() => setPanel(undefined)}
            />
          )}
          {panel === "change" && (
            <ChangeApplication
              application={application}
              versions={requirements.data ?? []}
              onSaved={saved}
            />
          )}
          <section>
            <h4>Хронология этапов</h4>
            <ol className="record-list stage-timeline">
              {currentEvents.map((event) => (
                <li key={event.id}>
                  <strong>
                    {eventLabels[event.event_type]} ·{" "}
                    {stageLabels[event.to_stage]}
                  </strong>
                  <small>
                    {dateTime(event.occurred_at)} · {event.operator}
                    {event.corrects_sequence
                      ? ` · Исправление события ${event.corrects_sequence}`
                      : ""}
                  </small>
                  <p>{event.reason}</p>
                  {event.skipped_stages.length > 0 && (
                    <small>
                      Пропущено по требованиям:{" "}
                      {event.skipped_stages
                        .map((stage) => stageLabels[stage])
                        .join(", ")}
                    </small>
                  )}
                </li>
              ))}
            </ol>
            {(eventCursor || events.data?.next_cursor) && (
              <div className="job-pagination">
                {eventCursor && (
                  <button
                    className="quiet-button"
                    onClick={() => setEventCursor(undefined)}
                  >
                    К первым
                  </button>
                )}
                {events.data?.next_cursor && (
                  <button
                    className="quiet-button"
                    onClick={() =>
                      setEventCursor(events.data?.next_cursor ?? undefined)
                    }
                  >
                    Далее
                  </button>
                )}
              </div>
            )}
          </section>
          <section>
            <h4>Оценки специалистов</h4>
            {assessments.data?.length === 0 && <p>Оценок пока нет.</p>}
            <ul className="record-list">
              {assessments.data?.map((assessment) => (
                <li key={assessment.id}>
                  <strong>
                    {stageLabels[assessment.stage]} ·{" "}
                    {new Intl.NumberFormat("ru-RU", {
                      style: "percent",
                      maximumFractionDigits: 2,
                    }).format(assessment.score_basis_points / 10000)}
                  </strong>
                  <small>
                    {assessment.author} · {assessment.source} ·{" "}
                    {dateTime(assessment.occurred_at)}
                  </small>
                  {assessment.comment && <p>{assessment.comment}</p>}
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </article>
  );
}

export default function Applications({
  scope = {},
  inline = false,
  initialId,
}: {
  scope?: Scope;
  inline?: boolean;
  initialId?: string;
}) {
  const [selected, setSelected] = useState(initialId);
  const [creating, setCreating] = useState(false);
  const [archived, setArchived] = useState(false);
  const [stage, setStage] = useState("");
  const [vacancyFilter, setVacancyFilter] = useState("");
  const [candidateFilter, setCandidateFilter] = useState("");
  const [filters, setFilters] = useState<Record<string, string | undefined>>(
    {},
  );
  const [cursor, setCursor] = useState<string>();
  const [compareIds, setCompareIds] = useState<string[]>([]);
  const [compared, setCompared] = useState<string[]>([]);
  const listQuery = {
    ...filters,
    candidate_id: scope.candidate?.id ?? filters.candidate_id,
    vacancy_id: scope.vacancy?.id ?? filters.vacancy_id,
    archived: archived ? "only" : "exclude",
    stage: stage || undefined,
  };
  const list = useResource<Page<Application>>("/v1/applications", {
    ...listQuery,
    cursor,
  });
  const canCreate =
    !scope.candidate?.archived_at &&
    (!scope.vacancy ||
      (scope.vacancy.status === "open" && !scope.vacancy.archived_at));
  const canCompare = !!scope.vacancy && !archived;

  return (
    <section
      className={inline ? "linked-workspace" : "workspace-stack"}
      aria-label="Заявки"
    >
      <header className={inline ? "panel-heading" : "page-heading"}>
        {inline ? <h3>Заявки</h3> : <h1>Заявки</h1>}
        {canCreate && (
          <button
            className={inline ? "quiet-button" : "primary-button"}
            onClick={() => {
              setCreating(true);
              setSelected(undefined);
            }}
          >
            Добавить заявку
          </button>
        )}
      </header>
      <section
        className="workspace-card vacancy-list"
        aria-label="Список заявок"
      >
        <div className="vacancy-filters">
          <label>
            <span className="visually-hidden">Этап</span>
            <select
              value={stage}
              onChange={(event) => {
                setStage(event.target.value);
                setCursor(undefined);
              }}
            >
              <option value="">Все этапы</option>
              {Object.entries(stageLabels).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label className="archive-toggle">
            <input
              type="checkbox"
              checked={archived}
              onChange={(event) => {
                setArchived(event.target.checked);
                setCursor(undefined);
                setCompareIds([]);
                setCompared([]);
              }}
            />
            Архив
          </label>
          <details className="advanced-filters">
            <summary>Фильтры и сортировка</summary>
            <form
              className="editor"
              onSubmit={(event) => {
                event.preventDefault();
                const form = new FormData(event.currentTarget);
                setFilters({
                  candidate_id: candidateFilter || undefined,
                  vacancy_id: vacancyFilter || undefined,
                  source: formValue(form, "source") || undefined,
                  q: formValue(form, "q") || undefined,
                  skill: formValue(form, "skill") || undefined,
                  sort: formValue(form, "sort"),
                  ...applicationDates(form),
                });
                setCursor(undefined);
              }}
            >
              {!scope.vacancy && (
                <EntityPicker
                  kind="vacancies"
                  label="Вакансия"
                  value={vacancyFilter}
                  onChange={setVacancyFilter}
                />
              )}
              {!scope.candidate && (
                <EntityPicker
                  kind="candidates"
                  label="Кандидат"
                  value={candidateFilter}
                  onChange={setCandidateFilter}
                />
              )}
              <div className="form-grid">
                <label>
                  Поиск по кандидату или вакансии
                  <input name="q" maxLength={200} />
                </label>
                <label>
                  Источник отклика
                  <input name="source" />
                </label>
                <label>
                  Ключ подтверждённого навыка
                  <input name="skill" />
                </label>
                <label>
                  Отклики с<input type="date" name="applied_from" />
                </label>
                <label>
                  До даты (не включая)
                  <input type="date" name="applied_until" />
                </label>
                <label>
                  Порядок
                  <select name="sort">
                    <option value="applied_desc">Сначала новые</option>
                    <option value="applied_asc">Сначала ранние</option>
                    <option value="stage_asc">По этапу</option>
                  </select>
                </label>
              </div>
              <button className="quiet-button">Применить</button>
            </form>
          </details>
        </div>
        {list.error && (
          <p role="alert" className="problem">
            {list.error}
          </p>
        )}
        <ListActions
          key={JSON.stringify(listQuery)}
          kind="applications"
          query={listQuery}
          list={list.data}
          archived={archived}
          onChange={list.refresh}
        />
        {list.data?.items.length === 0 && (
          <p className="empty-state">По этим условиям заявок нет.</p>
        )}
        <ul>
          {list.data?.items.map((application) => (
            <li
              key={application.id}
              className={canCompare ? "import-row" : undefined}
            >
              {canCompare && (
                <input
                  type="checkbox"
                  aria-label={`Сравнить заявку ${application.candidate_display_name || application.id}`}
                  checked={compareIds.includes(application.id)}
                  disabled={
                    compareIds.length >= 5 &&
                    !compareIds.includes(application.id)
                  }
                  onChange={(event) =>
                    setCompareIds((current) =>
                      event.target.checked
                        ? [...current, application.id]
                        : current.filter((id) => id !== application.id),
                    )
                  }
                />
              )}
              <ApplicationItem
                application={application}
                scope={scope}
                choose={() => {
                  setSelected(application.id);
                  setCreating(false);
                }}
              />
              {scope.candidate && (
                <CandidateApplicationForecast application={application} />
              )}
            </li>
          ))}
        </ul>
        {canCompare && compareIds.length > 0 && (
          <div className="editor-actions comparison-actions">
            <button
              className="quiet-button"
              disabled={compareIds.length < 2}
              onClick={() => setCompared([...compareIds])}
            >
              Сравнить заявки · {compareIds.length}
            </button>
            <button
              className="quiet-button"
              onClick={() => {
                setCompareIds([]);
                setCompared([]);
              }}
            >
              Сбросить выбор
            </button>
          </div>
        )}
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
      {canCompare && scope.vacancy && compared.length >= 2 && (
        <MatchComparison vacancyId={scope.vacancy.id} ids={compared} />
      )}
      {creating && (
        <CreateApplication
          scope={scope}
          cancel={() => setCreating(false)}
          saved={(record) => {
            setCreating(false);
            setSelected(record.id);
            list.refresh();
          }}
        />
      )}
      {selected && (
        <ApplicationDetail
          key={selected}
          id={selected}
          onChanged={list.refresh}
          back={() => setSelected(undefined)}
        />
      )}
    </section>
  );
}
