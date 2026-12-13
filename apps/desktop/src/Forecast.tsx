import { useState } from "react";
import type { components } from "../../../packages/contracts/api.generated";
import ComparisonChart from "./ComparisonChart";
import { useJob } from "./Imports";
import ForecastCloud from "./ForecastCloud";
import { dateTime, useLocalWrite, useResource } from "./workspace";

type S = components["schemas"];
const stageLabels: Record<S["ForecastStage"], string> = {
  match: "Сопоставление",
  screening: "Первичный отбор",
  assessment: "Тестирование",
  interview: "Интервью",
  offer: "Оффер",
};
const labels = {
  P: "Ожидаемая результативность",
  R12: "Вероятность удержания 12 месяцев",
  A: "Вероятность успешной адаптации",
  V: "Ожидаемая скорость выхода на рабочий уровень",
};
const factors: Record<string, string> = {
  vacancy_family: "Профиль вакансии",
  vacancy_seniority: "Уровень вакансии",
  vacancy_headcount: "Число позиций",
  total_experience_months: "Общий опыт",
  relevant_experience_months: "Релевантный опыт",
  skill_score: "Навыки",
  experience_score: "Соответствие по опыту",
  qualification_score: "Квалификации",
  text_score: "Смысловое сходство",
  match_score: "Итог сопоставления",
  mandatory_evidence: "Обязательные требования",
  resume_text: "Профессиональные сведения резюме",
  vacancy_text: "Профессиональные сведения вакансии",
  application_channel: "Канал заявки",
  screening_result: "Результат первичного отбора",
  assessment_score: "Оценка тестирования",
  assessment_evidence: "Доступность тестирования",
  interview_score: "Оценка интервью",
  interview_evidence: "Доступность интервью",
  offer_to_vacancy_midpoint: "Уровень суммы предложения",
};
const percentage = (value: number | null | undefined) =>
  value == null
    ? "—"
    : (value * 100).toLocaleString("ru-RU", { maximumFractionDigits: 1 }) + "%";
const plotValue = (value?: number | null) =>
  value == null ? null : value * 100;
const days = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 1 });
const rubles = new Intl.NumberFormat("ru-RU", {
  style: "currency",
  currency: "RUB",
  maximumFractionDigits: 0,
});

function StaffingProjection({
  estimate,
}: {
  estimate?: S["StaffingEstimate"] | null;
}) {
  if (!estimate) return null;
  const referenceLabels = {
    family_level: "то же должностное семейство и уровень",
    family: "то же должностное семейство",
    overall: "все должностные семейства",
  };
  return (
    <div className="editor">
      <h5>Сценарий заполнения вакансии</h5>
      <dl>
        <div>
          <dt>Прогноз затрат</dt>
          <dd>{rubles.format(estimate.cost_rub)}</dd>
        </div>
        <div>
          <dt>Прогноз срока до принятия оффера</dt>
          <dd>{days.format(estimate.days)} дн.</dd>
        </div>
        <div>
          <dt>Индекс эффективности E</dt>
          <dd>{percentage(estimate.score)}</dd>
        </div>
      </dl>
      {estimate.reference ? (
        <p>
          Сопоставимая база за 12 месяцев ·{" "}
          {referenceLabels[estimate.reference.level]} ·{" "}
          {estimate.reference.records} вакансий · медианы{" "}
          {rubles.format(estimate.reference.cost_rub)} и{" "}
          {days.format(estimate.reference.days)} дн.
        </p>
      ) : (
        <p>
          Для расчёта E нужны полные сведения о сроках и затратах по 30
          сопоставимым вакансиям за предыдущие 12 месяцев.
        </p>
      )}
    </div>
  );
}

function ForecastProvenance({
  provenance,
}: {
  provenance: S["ForecastProvenance"];
}) {
  return (
    <details>
      <summary>Происхождение расчёта</summary>
      <dl>
        <div>
          <dt>Версия набора данных</dt>
          <dd>{provenance.dataset}</dd>
        </div>
        <div>
          <dt>Версия схемы признаков</dt>
          <dd>{provenance.feature_schema}</dd>
        </div>
        <div>
          <dt>Снимок сопоставления</dt>
          <dd>{provenance.match_snapshot_id ?? "Не указан"}</dd>
        </div>
        <div>
          <dt>Контрольная сумма манифеста модели</dt>
          <dd style={{ overflowWrap: "anywhere" }}>
            {provenance.manifest_sha256}
          </dd>
        </div>
      </dl>
    </details>
  );
}

function ForecastHistory({
  applicationId,
  revision,
}: {
  applicationId: string;
  revision: string;
}) {
  const [cursor, setCursor] = useState<string>();
  const history = useResource<{
    items: S["ForecastHistoryItem"][];
    next_cursor: string | null;
  }>(
    `/v1/applications/${applicationId}/forecast/history`,
    { cursor },
    revision,
  );
  const rows = history.data?.items.slice().reverse() ?? [];
  const components = Object.entries(labels);
  return (
    <div className="editor">
      {history.error && (
        <p role="alert" className="problem">
          {history.error}
        </p>
      )}
      {!history.data && !history.error && (
        <p role="status">Загружаем историю прогнозов…</p>
      )}
      {history.data && (
        <>
          <ComparisonChart
            title="Качество найма по этапам"
            unit="%"
            max={100}
            trend
            series={[
              { label: "Качество Q", color: "#28715a" },
              { label: "Нижняя граница", color: "#9d7943" },
              { label: "Верхняя граница", color: "#506ca0" },
            ]}
            rows={rows.map((item) => ({
              id: item.id,
              label: stageLabels[item.stage],
              values: [
                plotValue(item.outputs.Q),
                plotValue(item.outputs.Q_lower),
                plotValue(item.outputs.Q_upper),
              ],
              note: `${dateTime(item.cutoff)} · ${item.version} · ${item.dataset} · требования ${item.requirements_version}`,
            }))}
            note="Границы получены при калибровке на синтетических данных. Каждая точка соответствует сохранённому расчёту."
          />
          <ComparisonChart
            title="Компоненты прогноза по этапам"
            unit="%"
            max={100}
            trend
            series={components.map(([, label]) => ({ label }))}
            rows={rows.map((item) => ({
              id: item.id,
              label: stageLabels[item.stage],
              values: components.map(([key]) => plotValue(item.outputs[key])),
              note: dateTime(item.cutoff),
            }))}
          />
          {rows.some((item) => item.staffing_estimate?.score != null) && (
            <ComparisonChart
              title="Ожидаемая эффективность заполнения вакансии"
              unit="%"
              max={100}
              trend
              series={[{ label: "Индекс E" }]}
              rows={rows.map((item) => ({
                id: item.id,
                label: stageLabels[item.stage],
                values: [plotValue(item.staffing_estimate?.score)],
                note: dateTime(item.cutoff),
              }))}
            />
          )}
          <ul className="record-list">
            {rows.map((item) => (
              <li key={item.id}>
                <details>
                  <summary>
                    {stageLabels[item.stage]} · {dateTime(item.cutoff)}
                  </summary>
                  <p>
                    Модель {item.version} · {item.dataset}
                  </p>
                  {Object.keys(item.key_factors ?? {}).length > 0 && (
                    <p>
                      Ключевые факторы ·{" "}
                      {Object.keys(item.key_factors ?? {})
                        .map((key) => factors[key] ?? key)
                        .join(", ")}
                    </p>
                  )}
                  <StaffingProjection estimate={item.staffing_estimate} />
                  <ForecastProvenance provenance={item.provenance} />
                </details>
              </li>
            ))}
          </ul>
          {(cursor || history.data.next_cursor) && (
            <div className="editor-actions">
              {cursor && (
                <button
                  type="button"
                  className="quiet-button"
                  onClick={() => setCursor(undefined)}
                >
                  К последним
                </button>
              )}
              {history.data.next_cursor && (
                <button
                  type="button"
                  className="quiet-button"
                  onClick={() =>
                    setCursor(history.data?.next_cursor ?? undefined)
                  }
                >
                  Более ранние
                </button>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}

function ForecastModelMetrics({ forecast }: { forecast: S["Forecast"] }) {
  const model = useResource<S["ApprovedModel"]>("/v1/model");
  const measured =
    model.data?.version === forecast.version
      ? model.data?.metrics[forecast.stage]
      : undefined;
  return (
    <div className="editor">
      {model.error && (
        <p className="problem" role="alert">
          {model.error}
        </p>
      )}
      {!model.error && !model.data && (
        <p role="status">Загружаем метрики модели…</p>
      )}
      {model.data && measured && (
        <>
          <p>
            Модель {model.data.version} · итоговая тестовая выборка{" "}
            {model.data.dataset} · {stageLabels[forecast.stage]}
          </p>
          <dl>
            <div>
              <dt>Средняя абсолютная ошибка Q</dt>
              <dd>{percentage(measured.q_mae)}</dd>
            </div>
            <div>
              <dt>Покрытие диапазона Q</dt>
              <dd>{percentage(measured.interval_coverage)}</dd>
            </div>
            <div>
              <dt>Ошибка калибровки удержания</dt>
              <dd>{percentage(measured.r12_calibration_error)}</dd>
            </div>
            <div>
              <dt>Ошибка калибровки адаптации</dt>
              <dd>{percentage(measured.a_calibration_error)}</dd>
            </div>
          </dl>
        </>
      )}
      {model.data && !measured && (
        <p>
          Метрики для этой сохранённой версии модели недоступны в текущей
          сборке.
        </p>
      )}
    </div>
  );
}

export default function Forecast({
  application,
  revision,
  readOnly = false,
}: {
  application: S["Application"];
  revision: string;
  readOnly?: boolean;
}) {
  const path = `/v1/applications/${application.id}/forecast` as const;
  const [jobId, setJobId] = useState<string>();
  const [historyOpen, setHistoryOpen] = useState(false);
  const [metricsOpen, setMetricsOpen] = useState(false);
  const job = useJob(jobId);
  const completed = job.job?.state === "completed" ? job.job.id : "";
  const busy =
    jobId != null &&
    !job.error &&
    (!job.job || ["queued", "running"].includes(job.job.state));
  const state = useResource<S["ForecastStatus"]>(
    path,
    {},
    `${revision}:${completed}`,
  );
  const write = useLocalWrite();
  const token = state.data?.checkpoint_token;
  const forecast = state.data?.latest;
  const message =
    state.error || write.error || job.error || job.job?.error?.message;
  return (
    <section className="inset-editor editor">
      <h4>Прогноз качества найма</h4>
      {state.data?.stage && state.data.cutoff && (
        <p>
          Доступный этап {stageLabels[state.data.stage]} ·{" "}
          {dateTime(state.data.cutoff)}
        </p>
      )}
      {state.data?.unavailable && <p>{state.data.unavailable}</p>}
      {token && !application.archived_at && !readOnly && (
        <button
          className="quiet-button"
          disabled={busy || write.busy}
          onClick={() =>
            void write.write<S["Job"]>(
              "POST",
              path,
              { checkpoint_token: token },
              (response) => setJobId(response.id),
            )
          }
        >
          {busy ? "Рассчитываем прогноз…" : "Рассчитать локальный прогноз"}
        </button>
      )}
      {message && (
        <p className="problem" role="alert">
          {message}
        </p>
      )}
      {forecast && (
        <div className="editor">
          <p>
            {stageLabels[forecast.stage]} · {dateTime(forecast.cutoff)} · модель{" "}
            {forecast.version} · требования версии{" "}
            {forecast.requirements_version}
          </p>
          <p>
            <span className="status-label">
              Модель обучена на синтетическом учебном наборе
            </span>
          </p>
          <p>
            <strong>Качество найма {percentage(forecast.outputs.Q)}</strong>
            {" · "}Ориентировочный диапазон{" "}
            {percentage(forecast.outputs.Q_lower)}
            {" – "}
            {percentage(forecast.outputs.Q_upper)}
          </p>
          <dl>
            {Object.entries(labels).map(([key, label]) => (
              <div key={key}>
                <dt>{label}</dt>
                <dd>{percentage(forecast.outputs[key])}</dd>
              </div>
            ))}
          </dl>
          <StaffingProjection estimate={forecast.staffing_estimate} />
          <ForecastProvenance provenance={forecast.provenance} />
          <details>
            <summary>Пояснение рассчитано по вкладам признаков</summary>
            <p>{forecast.explanation.local.summary}</p>
            <ul>
              {Object.entries(forecast.explanation.attribution.contributions)
                .filter(([, value]) => Math.abs(value) >= 0.002)
                .sort(([, a], [, b]) => Math.abs(b) - Math.abs(a))
                .slice(0, 5)
                .map(([key, value]) => (
                  <li key={key}>
                    {factors[key] ?? key} ·{" "}
                    {(value * 100).toLocaleString("ru-RU", {
                      maximumFractionDigits: 1,
                      signDisplay: "always",
                    })}{" "}
                    п. п.
                  </li>
                ))}
            </ul>
            <p>{forecast.explanation.local.caveat}</p>
          </details>
          {!readOnly && (
            <ForecastCloud
              key={forecast.id}
              forecast={forecast}
              applicationId={application.id}
              enabled={state.data?.cloudflare_available ?? false}
            />
          )}
          <details
            onToggle={(event) => setHistoryOpen(event.currentTarget.open)}
          >
            <summary>История прогнозов по этапам</summary>
            {historyOpen && (
              <ForecastHistory
                applicationId={application.id}
                revision={`${revision}:${completed}`}
              />
            )}
          </details>
          <details
            onToggle={(event) => setMetricsOpen(event.currentTarget.open)}
          >
            <summary>Метрики этой модели</summary>
            {metricsOpen && <ForecastModelMetrics forecast={forecast} />}
          </details>
          <p>
            Оценка проверена на синтетических данных. Решение о найме принимает
            специалист.
          </p>
        </div>
      )}
    </section>
  );
}
