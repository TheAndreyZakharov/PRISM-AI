import { useState } from "react";
import type { components } from "../../../packages/contracts/api.generated";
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
const percentage = (value: number | undefined) =>
  value == null
    ? "—"
    : (value * 100).toLocaleString("ru-RU", { maximumFractionDigits: 1 }) + "%";

export default function Forecast({
  application,
  revision,
}: {
  application: S["Application"];
  revision: string;
}) {
  const path = `/v1/applications/${application.id}/forecast` as const;
  const [jobId, setJobId] = useState<string>();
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
      {token && !application.archived_at && (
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
          <ForecastCloud
            key={forecast.id}
            forecast={forecast}
            applicationId={application.id}
            enabled={state.data?.cloudflare_available ?? false}
          />
          <p>
            Оценка проверена на синтетических данных. Решение о найме принимает
            специалист.
          </p>
        </div>
      )}
    </section>
  );
}
