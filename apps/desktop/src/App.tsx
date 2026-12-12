import { invoke } from "@tauri-apps/api/core";
import { useEffect, useState } from "react";
import type { components } from "../../../packages/contracts/api.generated";
import BackgroundJobs from "./BackgroundJobs";
import Vacancies from "./Vacancies";
import "./App.css";

type Readiness = components["schemas"]["Readiness"];
const apiVersion: Readiness["api_version"] = "1.0.0";
const featureSchema: Readiness["feature_schema_version"] = "features-v1";

export default function App() {
  const [message, setMessage] = useState("Проверяем локальное хранилище…");
  const [ready, setReady] = useState(false);
  const [section, setSection] = useState<"vacancies" | "jobs">("vacancies");

  useEffect(() => {
    let cancelled = false;
    invoke<Readiness>("get_readiness")
      .then((readiness) => {
        if (cancelled) return;
        if (
          readiness.status !== "ready" ||
          readiness.api_version !== apiVersion ||
          readiness.feature_schema_version !== featureSchema ||
          !readiness.database_revision ||
          readiness.database_revision !== readiness.expected_database_revision
        ) {
          setMessage(
            "Не удалось подтвердить совместимость локального хранилища.",
          );
          return;
        }
        setMessage("Локальное хранилище готово.");
        setReady(true);
      })
      .catch(() => {
        if (!cancelled) setMessage("Локальный сервис недоступен.");
      });

    return () => {
      cancelled = true;
    };
  }, []);

  if (!ready)
    return (
      <main className="startup">
        <img
          className="brand-mark"
          src="/prism-ai-mark.png"
          alt=""
          width="88"
          height="88"
        />
        <h1>PRISM-AI</h1>
        <p role="status">{message}</p>
      </main>
    );
  return (
    <div className="recruiter-shell">
      <aside className="app-sidebar">
        <div className="app-brand">
          <img src="/prism-ai-mark.png" alt="" width="34" height="34" />
          <strong>PRISM-AI</strong>
        </div>
        <nav aria-label="Разделы приложения">
          <button
            aria-current={section === "vacancies" ? "page" : undefined}
            onClick={() => setSection("vacancies")}
          >
            Вакансии
          </button>
          <button
            aria-current={section === "jobs" ? "page" : undefined}
            onClick={() => setSection("jobs")}
          >
            Фоновые задания
          </button>
        </nav>
      </aside>
      <main className="workspace">
        {section === "vacancies" ? <Vacancies /> : <BackgroundJobs />}
      </main>
    </div>
  );
}
