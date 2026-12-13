import { invoke } from "@tauri-apps/api/core";
import { useState } from "react";
import type { components } from "../../../packages/contracts/api.generated";
import { dateTime, newRequestKey } from "./workspace";

type S = components["schemas"];
const failures: Record<string, string> = {
  credential_rejected:
    "Cloudflare отклонил токен. Проверьте подключение в настройках.",
  gateway_unavailable: "Cloudflare недоступен. Можно повторить запрос позже.",
  invalid_gateway_response:
    "Ответ не прошёл проверку допустимых фактов. Доступно локальное пояснение.",
  gateway_cache_hit:
    "Шлюз вернул ответ из кэша. Проверьте параметры AI Gateway.",
};

export default function ForecastCloud({
  forecast,
  applicationId,
  enabled,
}: {
  forecast: S["Forecast"];
  applicationId: string;
  enabled: boolean;
}) {
  const [preview, setPreview] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [answer, setAnswer] = useState(forecast.explanation.cloudflare);

  async function explain() {
    setBusy(true);
    setProblem("");
    try {
      const response = await invoke<{
        status: number;
        body: S["CloudflareExplanation"] | S["Error"];
      }>("explain_cloudflare_forecast", {
        applicationId,
        forecastId: forecast.id,
        idempotencyKey: newRequestKey(),
      });
      if ("message" in response.body) throw new Error(response.body.message);
      if (response.body.forecast_id !== forecast.id)
        throw new Error("Ответ относится к другому прогнозу.");
      if (response.body.source === "local") {
        setProblem(
          failures[response.body.fallback_reason ?? ""] ??
            failures.gateway_unavailable,
        );
      } else {
        setAnswer(response.body);
        setPreview(false);
      }
    } catch (error) {
      setProblem(
        error instanceof Error
          ? error.message
          : "Проверьте подключение Cloudflare и токен в настройках.",
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="editor">
      {enabled && (
        <button
          className="quiet-button"
          type="button"
          onClick={() => setPreview(!preview)}
          disabled={busy}
        >
          {preview
            ? "Закрыть предпросмотр"
            : answer
              ? "Повторить пояснение Cloudflare"
              : "Пояснить с Cloudflare"}
        </button>
      )}
      {enabled && preview && (
        <section className="inset-editor editor">
          <h5>Данные, которые будут отправлены</h5>
          <pre style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>
            {JSON.stringify(forecast.explanation.preview, null, 2)}
          </pre>
          <button
            className="quiet-button"
            type="button"
            disabled={busy}
            onClick={() => void explain()}
          >
            {busy ? "Ожидаем пояснение…" : "Подтвердить отправку"}
          </button>
        </section>
      )}
      {problem && (
        <p className="problem" role="alert">
          {problem}
        </p>
      )}
      {answer && (
        <details>
          <summary>
            Текст сформирован языковой моделью по результатам прогноза
          </summary>
          <p>
            {answer.model} · {dateTime(answer.generated_at)}
          </p>
          <p>{answer.explanation.summary}</p>
          <ul>
            {[
              ...answer.explanation.positive_evidence,
              ...answer.explanation.concerns,
            ].map((item, i) => (
              <li key={i}>
                {item.text} · {item.evidence_ids.join(", ")}
              </li>
            ))}
            {answer.explanation.missing_information.map((value, i) => (
              <li key={`missing-${i}`}>{value}</li>
            ))}
          </ul>
          <p>{answer.explanation.caveat}</p>
        </details>
      )}
    </div>
  );
}
