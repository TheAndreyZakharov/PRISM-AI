import { useState } from "react";
import type { components } from "../../../packages/contracts/api.generated";
import ComparisonChart from "./ComparisonChart";
import {
  dateTime,
  formValue,
  minorUnitFactor,
  useLocalWrite,
  useResource,
} from "./workspace";

type S = components["schemas"];
type Application = S["Application"];
type Criterion = S["MatchCriterion"];
type Component = keyof S["MatchWeightValues"];
const componentLabels: Record<Component, string> = {
  skill: "Навыки",
  experience: "Опыт",
  qualification: "Квалификация",
  text: "Текстовое сходство",
};
const statusLabels: Record<S["MatchStatus"], string> = {
  confirmed: "Подтверждено",
  partial: "Частично подтверждено",
  unmet: "Не соответствует",
  unknown: "Нужно проверить",
};
const reasonLabels: Record<string, string> = {
  no_weighted_requirements: "Критерии отсутствуют",
  evidence_needs_verification: "Есть непроверенные критерии",
  no_experience_threshold: "Порог опыта отсутствует",
  experience_needs_verification: "Нужны проверенные периоды работы",
  no_vacancy_text: "Описание вакансии отсутствует",
  missing_text_evidence: "Недостаточно профессионального текста",
  text_encoder_unavailable: "Локальный текстовый индекс недоступен",
  no_weighted_components: "Нет применимых компонентов с положительным весом",
  missing_weighted_component:
    "Недостаточно подтверждённых данных для итоговой оценки",
};
const percent = (value?: number | null) =>
  value == null
    ? "—"
    : `${(value * 100).toLocaleString("ru-RU", { maximumFractionDigits: 1 })}%`;

function CriteriaEditor({
  criterion,
  application,
  onSaved,
  onClose,
}: {
  criterion: Criterion;
  application: Application;
  onSaved: () => void;
  onClose: () => void;
}) {
  const evidence = criterion.evidence;
  const [status, setStatus] = useState(evidence?.status ?? "unknown");
  const [periods, setPeriods] = useState<S["MatchPeriod"][]>(
    evidence?.periods ?? [],
  );
  const [documentId, setDocumentId] = useState(evidence?.document_id ?? "");
  const documents = useResource<S["Document"][]>(
    `/v1/candidates/${application.candidate_id}/documents`,
  );
  const write = useLocalWrite();
  const timed =
    criterion.kind === "experience" && (criterion.minimum_months ?? 0) > 0;
  const showPeriods = timed && (status === "confirmed" || status === "partial");
  return (
    <form
      className="workspace-card editor"
      onSubmit={(event) => {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        const body: S["MatchEvidenceInput"] = {
          expected_revision: application.revision,
          expected_evidence_id: evidence?.id,
          criterion_key: criterion.criterion_key,
          status,
          periods: showPeriods ? periods : [],
          author: formValue(form, "author"),
          source: formValue(form, "source"),
          basis: formValue(form, "basis"),
          document_id: documentId || undefined,
          excerpt: documentId ? formValue(form, "excerpt") : undefined,
        };
        void write.write<S["MatchEvidence"]>(
          "POST",
          `/v1/applications/${application.id}/match/evidence`,
          body,
          onSaved,
        );
      }}
    >
      <h4>{criterion.label || criterion.criterion_key}</h4>
      <div className="form-grid">
        <label>
          Статус проверки
          <select
            value={status}
            onChange={(event) =>
              setStatus(event.target.value as S["MatchStatus"])
            }
          >
            {Object.entries(statusLabels).map(([value, label]) => (
              <option value={value} key={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Проверил
          <input
            name="author"
            defaultValue={evidence?.author}
            maxLength={200}
            required
          />
        </label>
        <label>
          Источник проверки
          <input
            name="source"
            defaultValue={evidence?.source}
            maxLength={200}
            required
          />
        </label>
        <label>
          Документ
          <select
            value={documentId}
            onChange={(event) => setDocumentId(event.target.value)}
          >
            <option value="">Запись специалиста</option>
            {documents.data
              ?.filter((item) => item.review_state === "confirmed")
              .map((item) => (
                <option key={item.id} value={item.id}>
                  {item.original_name ?? dateTime(item.imported_at)}
                </option>
              ))}
          </select>
        </label>
      </div>
      <label>
        Основание
        <textarea
          name="basis"
          defaultValue={evidence?.basis}
          maxLength={10_000}
          rows={3}
          required
        />
      </label>
      {documentId && (
        <label>
          Точный фрагмент проверенного документа
          <textarea
            name="excerpt"
            defaultValue={evidence?.excerpt ?? ""}
            maxLength={10_000}
            rows={3}
            required
          />
        </label>
      )}
      {showPeriods && (
        <fieldset className="inset-editor">
          <legend>Подтверждённые периоды работы</legend>
          {periods.map((period, index) => (
            <div key={index} className="form-grid">
              <label>
                Начало
                <input
                  type="date"
                  required
                  value={period.start}
                  onChange={(event) =>
                    setPeriods((current) =>
                      current.map((value, i) =>
                        i === index
                          ? { ...value, start: event.target.value }
                          : value,
                      ),
                    )
                  }
                />
              </label>
              <label>
                Окончание
                <input
                  type="date"
                  required
                  value={period.end}
                  min={period.start || undefined}
                  onChange={(event) =>
                    setPeriods((current) =>
                      current.map((value, i) =>
                        i === index
                          ? { ...value, end: event.target.value }
                          : value,
                      ),
                    )
                  }
                />
              </label>
              <button
                type="button"
                className="quiet-button"
                onClick={() =>
                  setPeriods((current) => current.filter((_, i) => i !== index))
                }
              >
                Убрать
              </button>
            </div>
          ))}
          <button
            type="button"
            className="quiet-button"
            disabled={periods.length >= 50}
            onClick={() =>
              setPeriods((current) => [...current, { start: "", end: "" }])
            }
          >
            Добавить период
          </button>
          <p>Статус опыта вычисляется по длительности проверенных периодов.</p>
        </fieldset>
      )}
      {(write.error || documents.error) && (
        <p role="alert" className="problem">
          {write.error || documents.error}
        </p>
      )}
      <div className="editor-actions">
        <button
          className="primary-button"
          disabled={write.busy || (showPeriods && !periods.length)}
        >
          Сохранить проверку
        </button>
        <button type="button" className="quiet-button" onClick={onClose}>
          Отмена
        </button>
      </div>
    </form>
  );
}

function WeightEditor({
  vacancyId,
  onSaved,
}: {
  vacancyId: string;
  onSaved: () => void;
}) {
  const path = `/v1/vacancies/${vacancyId}/match-weights` as const;
  const resource = useResource<S["MatchWeights"]>(path);
  const write = useLocalWrite();
  const current = resource.data;
  const [problem, setProblem] = useState("");
  return (
    <div className="inset-editor">
      <p>Веса действуют для всех вакансий организации. Сумма — 100%.</p>
      {(resource.error || write.error || problem) && (
        <p role="alert" className="problem">
          {resource.error || write.error || problem}
        </p>
      )}
      {current && (
        <form
          className="editor"
          key={current.version}
          onSubmit={(event) => {
            event.preventDefault();
            setProblem("");
            const form = new FormData(event.currentTarget);
            const weights = Object.fromEntries(
              Object.keys(componentLabels).map((key) => [
                key,
                Number(form.get(key)) / 100,
              ]),
            );
            if (
              Math.abs(
                Object.values(weights).reduce((sum, value) => sum + value, 0) -
                  1,
              ) > 1e-8
            ) {
              setProblem("Сумма весов должна составлять 100%.");
              return;
            }
            void write.write<S["MatchWeights"]>(
              "PATCH",
              path,
              { ...weights, expected_version: current.version },
              () => {
                resource.refresh();
                onSaved();
              },
            );
          }}
        >
          <div className="form-grid">
            {(Object.keys(componentLabels) as Component[]).map((key) => (
              <label key={key}>
                {componentLabels[key]}, %
                <input
                  type="number"
                  name={key}
                  min={0}
                  max={100}
                  step="0.01"
                  defaultValue={Math.round(current.weights[key] * 10_000) / 100}
                  required
                />
              </label>
            ))}
          </div>
          <button className="primary-button" disabled={write.busy}>
            Сохранить веса
          </button>
        </form>
      )}
    </div>
  );
}

export function ApplicationMatching({
  application,
  onSnapshot,
}: {
  application: Application;
  onSnapshot?: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [weightsOpen, setWeightsOpen] = useState(false);
  const [editKey, setEditKey] = useState<string>();
  const path = `/v1/applications/${application.id}/match` as const;
  const resource = useResource<S["Match"]>(
    open ? path : undefined,
    {},
    application.revision,
  );
  const history = useResource<S["MatchSnapshot"][]>(
    historyOpen ? `${path}/history` : undefined,
  );
  const write = useLocalWrite();
  const match = resource.data;
  const documents = useResource<S["Document"][]>(
    match ? `/v1/candidates/${application.candidate_id}/documents` : undefined,
  );
  const documentName = (id: string) => {
    const document = documents.data?.find((item) => item.id === id);
    return (
      document?.original_name ??
      (document ? dateTime(document.imported_at) : undefined)
    );
  };
  const edited = match?.criteria.find((item) => item.criterion_key === editKey);
  return (
    <details
      className="inset-editor match-panel"
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>Соответствие требованиям</summary>
      {resource.error && (
        <p role="alert" className="problem">
          {resource.error}
        </p>
      )}
      {open && !match && !resource.error && (
        <p role="status">Проверяем соответствие…</p>
      )}
      {match && (
        <div className="editor">
          <div className="panel-heading">
            <h4>Оценка соответствия {percent(match.score)}</h4>
            <button className="quiet-button" onClick={resource.refresh}>
              Обновить
            </button>
          </div>
          {match.missing_reason && (
            <p>
              {reasonLabels[match.missing_reason] ??
                "Данных для оценки недостаточно."}
            </p>
          )}
          <details>
            <summary>Источники расчёта соответствия</summary>
            <dl className="definition-list">
              <div>
                <dt>Исходные факты</dt>
                <dd>
                  Требования версии {match.requirements_version}
                  {match.inputs?.text_document_id && (
                    <>
                      {" "}
                      · резюме{" "}
                      {documentName(match.inputs.text_document_id) ??
                        "из профиля"}
                    </>
                  )}
                </dd>
              </div>
              <div>
                <dt>Оценки специалиста</dt>
                <dd>
                  Подтверждений по критериям:{" "}
                  {match.inputs?.evidence_ids?.length ??
                    match.criteria.filter((criterion) => criterion.evidence)
                      .length}
                  .
                </dd>
              </div>
              <div>
                <dt>Расчёт соответствия</dt>
                <dd>
                  Веса {match.weights_version ?? "по настройкам профиля"}
                  {match.encoder_version && (
                    <> · модель текста {match.encoder_version}</>
                  )}
                </dd>
              </div>
            </dl>
          </details>
          <dl className="overview-funnel">
            {(Object.keys(componentLabels) as Component[]).map((key) => {
              const value = match.components[key];
              const reason = match.component_reasons?.[key];
              return (
                <div key={key}>
                  <dt>{componentLabels[key]}</dt>
                  <dd>
                    {value != null && (
                      <meter
                        min={0}
                        max={1}
                        value={value}
                        aria-label={componentLabels[key]}
                      />
                    )}
                    <strong>{percent(value)}</strong>
                    {reason && <small>{reasonLabels[reason]}</small>}
                  </dd>
                </div>
              );
            })}
          </dl>
          <div className="table-scroll">
            <table className="workspace-table">
              <caption>
                Проверка требований версии {match.requirements_version}
              </caption>
              <thead>
                <tr>
                  <th scope="col">Критерий</th>
                  <th scope="col">Требование</th>
                  <th scope="col">Статус</th>
                  <th scope="col">Основание</th>
                  {!application.archived_at && <th scope="col">Действие</th>}
                </tr>
              </thead>
              <tbody>
                {match.criteria.map((criterion) => (
                  <tr key={criterion.criterion_key}>
                    <th scope="row">
                      {criterion.label || criterion.criterion_key}
                    </th>
                    <td>
                      {criterion.mandatory ? "Обязательный" : "Желательный"}
                    </td>
                    <td>
                      {statusLabels[criterion.status]}
                      {criterion.minimum_months != null && (
                        <small>
                          {criterion.confirmed_months ?? "—"} /{" "}
                          {criterion.minimum_months} мес.
                        </small>
                      )}
                    </td>
                    <td>
                      {criterion.evidence?.basis || "—"}
                      {criterion.evidence && (
                        <small>
                          {criterion.evidence.author} ·{" "}
                          {criterion.evidence.source} ·{" "}
                          {dateTime(criterion.evidence.created_at)}
                        </small>
                      )}
                      {criterion.evidence?.excerpt && (
                        <blockquote>{criterion.evidence.excerpt}</blockquote>
                      )}
                      {criterion.evidence?.document_id && (
                        <small>
                          Документ:{" "}
                          {documentName(criterion.evidence.document_id) ??
                            "сохранённая ссылка на резюме"}
                        </small>
                      )}
                    </td>
                    {!application.archived_at && (
                      <td>
                        <button
                          className="quiet-button"
                          onClick={() => setEditKey(criterion.criterion_key)}
                        >
                          Проверить
                        </button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!match.criteria.length && <p>В этой версии критериев пока нет.</p>}
          {edited && (
            <CriteriaEditor
              key={edited.criterion_key}
              criterion={edited}
              application={application}
              onClose={() => setEditKey(undefined)}
              onSaved={() => {
                setEditKey(undefined);
                resource.refresh();
              }}
            />
          )}
          <details
            onToggle={(event) => setWeightsOpen(event.currentTarget.open)}
          >
            <summary>Веса сопоставления</summary>
            {weightsOpen && (
              <WeightEditor
                vacancyId={application.vacancy_id}
                onSaved={resource.refresh}
              />
            )}
          </details>
          {!application.archived_at && (
            <form
              className="editor-actions"
              onSubmit={(event) => {
                event.preventDefault();
                const form = new FormData(event.currentTarget);
                void write.write<S["MatchSnapshot"]>(
                  "POST",
                  path,
                  {
                    expected_revision: application.revision,
                    reason: formValue(form, "reason"),
                  },
                  () => {
                    setHistoryOpen(true);
                    history.refresh();
                    onSnapshot?.();
                  },
                );
              }}
            >
              <label>
                Причина фиксации
                <input name="reason" maxLength={10_000} required />
              </label>
              <button className="quiet-button" disabled={write.busy}>
                Сохранить снимок
              </button>
            </form>
          )}
          <button
            className="quiet-button"
            onClick={() => setHistoryOpen(!historyOpen)}
          >
            {historyOpen ? "Скрыть историю" : "История сопоставления"}
          </button>
          {(write.error || history.error) && (
            <p role="alert" className="problem">
              {write.error || history.error}
            </p>
          )}
          {historyOpen && history.data?.length === 0 && (
            <p>Сохранённых снимков пока нет.</p>
          )}
          {historyOpen && history.data && (
            <ul className="record-list">
              {history.data.map((entry) => (
                <li key={entry.id}>
                  <strong>
                    {dateTime(entry.created_at)} · {percent(entry.match.score)}
                  </strong>
                  <small>
                    Версия требований {entry.match.requirements_version} ·{" "}
                    {entry.reason}
                  </small>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </details>
  );
}

export function MatchComparison({
  vacancyId,
  ids,
}: {
  vacancyId: string;
  ids: string[];
}) {
  const [experienceKey, setExperienceKey] = useState<string>();
  const result = useResource<S["MatchComparison"][]>(
    ids.length >= 2 ? `/v1/vacancies/${vacancyId}/compare` : undefined,
    { ids: ids.join(",") },
  );
  const matches = result.data;
  const criteria = new Map<string, Criterion>();
  for (const comparison of matches ?? [])
    for (const criterion of comparison.match.criteria)
      criteria.set(criterion.criterion_key, criterion);
  const experiences = [...criteria.values()].filter(
    (criterion) => criterion.kind === "experience",
  );
  const selectedExperience =
    experiences.find((item) => item.criterion_key === experienceKey) ??
    experiences[0];
  const statuses = Object.keys(statusLabels) as S["MatchStatus"][];
  const componentKeys = Object.keys(componentLabels) as Component[];
  const payCurrencies = [
    ...new Set(
      (matches ?? []).flatMap(({ pay_expectation }) =>
        pay_expectation ? [pay_expectation.currency] : [],
      ),
    ),
  ];
  return (
    <section className="workspace-card editor" aria-label="Сравнение заявок">
      <h4>Сравнение заявок</h4>
      {result.error && (
        <p role="alert" className="problem">
          {result.error}
        </p>
      )}
      {!result.error && !matches && <p role="status">Сопоставляем заявки…</p>}
      {matches && (
        <div className="comparison-grid">
          <ComparisonChart
            title="Компоненты соответствия"
            unit="%"
            max={100}
            series={componentKeys.map((key) => ({
              label: componentLabels[key],
            }))}
            rows={matches.map(({ candidate_name, match }) => ({
              id: match.application_id,
              label: candidate_name,
              values: componentKeys.map((key) =>
                match.components[key] == null
                  ? null
                  : match.components[key] * 100,
              ),
              note: `Требования версии ${match.requirements_version}`,
            }))}
          />
          <ComparisonChart
            title="Проверка требований"
            unit="критериев"
            stacked
            series={statuses.map((status) => ({
              label: statusLabels[status],
              color: {
                confirmed: "#28715a",
                partial: "#c29845",
                unmet: "#aa5b31",
                unknown: "#758279",
              }[status],
            }))}
            rows={matches.map(({ candidate_name, match }) => ({
              id: match.application_id,
              label: candidate_name,
              values: statuses.map(
                (status) =>
                  match.criteria.filter((item) => item.status === status)
                    .length,
              ),
            }))}
          />
          {selectedExperience && (
            <div className="editor">
              <label>
                Критерий опыта
                <select
                  value={selectedExperience.criterion_key}
                  onChange={(event) => setExperienceKey(event.target.value)}
                >
                  {experiences.map((item) => (
                    <option key={item.criterion_key} value={item.criterion_key}>
                      {item.label || item.criterion_key}
                    </option>
                  ))}
                </select>
              </label>
              <ComparisonChart
                title="Релевантный опыт"
                unit="лет"
                series={[
                  { label: "Проверенный опыт" },
                  { label: "Минимум по требованиям" },
                ]}
                rows={matches.map(({ candidate_name, match }) => {
                  const item = match.criteria.find(
                    (criterion) =>
                      criterion.criterion_key ===
                      selectedExperience.criterion_key,
                  );
                  return {
                    id: match.application_id,
                    label: candidate_name,
                    values: [
                      item?.confirmed_months == null
                        ? null
                        : item.confirmed_months / 12,
                      item?.minimum_months == null
                        ? null
                        : item.minimum_months / 12,
                    ],
                    note: item
                      ? statusLabels[item.status]
                      : "Критерий отсутствует в версии заявки",
                  };
                })}
                note="Длительность берётся из проверенных периодов именно по выбранному критерию."
              />
            </div>
          )}
          {payCurrencies.map((currency) => (
            <ComparisonChart
              key={currency}
              title={`Зарплатные ожидания · ${currency}`}
              unit={`${currency}/мес.`}
              series={[{ label: "Ожидаемая сумма" }]}
              note="Рекрутер вносит сумму в карточке заявки. Валюты показаны отдельно."
              rows={matches
                .filter(
                  ({ pay_expectation }) =>
                    !pay_expectation || pay_expectation.currency === currency,
                )
                .map(({ candidate_name, match, pay_expectation }) => ({
                  id: match.application_id,
                  label: candidate_name,
                  values: [
                    pay_expectation
                      ? pay_expectation.amount_minor / minorUnitFactor(currency)
                      : null,
                  ],
                  note: pay_expectation
                    ? undefined
                    : "Ожидания пока неизвестны",
                }))}
            />
          ))}
          {!payCurrencies.length && (
            <p className="empty-state">
              Зарплатные ожидания появятся здесь после записи в карточке заявки.
            </p>
          )}
        </div>
      )}
      {matches && (
        <div className="table-scroll">
          <table className="workspace-table">
            <thead>
              <tr>
                <th scope="col">Показатель</th>
                {matches.map(({ candidate_name, match }) => (
                  <th scope="col" key={match.application_id}>
                    {candidate_name}
                    <small>
                      Версия требований {match.requirements_version}
                    </small>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              <tr>
                <th scope="row">Соответствие</th>
                {matches.map(({ match }) => (
                  <td key={match.application_id}>{percent(match.score)}</td>
                ))}
              </tr>
              {[...criteria.values()].map((criterion) => (
                <tr key={criterion.criterion_key}>
                  <th scope="row">
                    {criterion.label || criterion.criterion_key}
                  </th>
                  {matches.map(({ match }) => {
                    const item = match.criteria.find(
                      (value) =>
                        value.criterion_key === criterion.criterion_key,
                    );
                    return (
                      <td key={match.application_id}>
                        {item ? statusLabels[item.status] : "—"}
                        {item && (
                          <small>
                            {item.mandatory ? "Обязательный" : "Желательный"}
                          </small>
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
