import { invoke } from "@tauri-apps/api/core";
import { useEffect, useRef, useState } from "react";
import type { components } from "../../../packages/contracts/api.generated";
import Applications from "./Applications";
import Analytics from "./Analytics";
import BackgroundJobs from "./BackgroundJobs";
import Candidates from "./Candidates";
import Imports from "./Imports";
import Market from "./Market";
import Overview from "./Overview";
import Settings, { type TextScale } from "./Settings";
import Tasks from "./Tasks";
import Vacancies from "./Vacancies";
import "./App.css";

type Readiness = components["schemas"]["Readiness"];
const textScaleKey = "prism.text-scale";

function savedTextScale(): TextScale {
  try {
    const saved = localStorage.getItem(textScaleKey);
    if (saved === "125" || saved === "150") return saved;
  } catch {
    // The preference remains usable for the current session.
  }
  return "100";
}

const apiVersion: Readiness["api_version"] = "1.0.0";
const featureSchema: Readiness["feature_schema_version"] = "features-v1";
const sections = {
  overview: { label: "Обзор", Component: Overview },
  vacancies: { label: "Вакансии", Component: Vacancies },
  candidates: { label: "Кандидаты", Component: Candidates },
  applications: { label: "Заявки", Component: Applications },
  tasks: { label: "Задачи", Component: Tasks },
  analytics: { label: "Графики", Component: Analytics },
  market: { label: "Рынок вакансий", Component: Market },
  imports: { label: "Импорт", Component: Imports },
  settings: { label: "Настройки", Component: Settings },
  jobs: { label: "Фоновые задания", Component: BackgroundJobs },
};

export default function App() {
  const [message, setMessage] = useState("Проверяем локальное хранилище…");
  const [ready, setReady] = useState(false);
  const [section, setSection] = useState<keyof typeof sections>("overview");
  const [recordId, setRecordId] = useState<string>();
  const [textScale, setTextScale] = useState(savedTextScale);
  const main = useRef<HTMLElement>(null);
  const focusAfterNavigation = useRef(false);

  useEffect(() => {
    document.documentElement.dataset.textScale = textScale;
    try {
      localStorage.setItem(textScaleKey, textScale);
    } catch {
      // The preference remains usable for the current session.
    }
  }, [textScale]);

  function open(next: keyof typeof sections, id?: string) {
    if (next === section && id === recordId) {
      main.current?.focus();
      return;
    }
    focusAfterNavigation.current = true;
    setRecordId(id);
    setSection(next);
  }

  useEffect(() => {
    if (focusAfterNavigation.current) {
      focusAfterNavigation.current = false;
      main.current?.focus();
    }
  }, [section, recordId]);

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
      <button className="skip-navigation" onClick={() => main.current?.focus()}>
        Перейти к содержимому
      </button>
      <aside className="app-sidebar">
        <div className="app-brand">
          <img src="/prism-ai-mark.png" alt="" width="34" height="34" />
          <strong>PRISM-AI</strong>
        </div>
        <nav aria-label="Разделы приложения">
          {(Object.keys(sections) as (keyof typeof sections)[]).map((id) => (
            <button
              key={id}
              aria-current={section === id ? "page" : undefined}
              onClick={() => open(id)}
            >
              {sections[id].label}
            </button>
          ))}
        </nav>
      </aside>
      <main
        className="workspace"
        aria-label={sections[section].label}
        tabIndex={-1}
        ref={main}
      >
        {section === "overview" ? (
          <Overview open={open} />
        ) : section === "imports" ? (
          <Imports
            key={recordId ?? "list"}
            initialId={recordId}
            openRecord={open}
          />
        ) : section === "market" ? (
          <Market
            key={recordId ?? "market"}
            initialVacancyId={recordId}
            open={open}
          />
        ) : section === "vacancies" ? (
          <Vacancies
            key={recordId ?? "list"}
            initialId={recordId}
            openAnalytics={(id) => open("analytics", id)}
            openMarket={(id) => open("market", id)}
            openApplication={(id) => open("applications", id)}
          />
        ) : section === "candidates" ? (
          <Candidates key={recordId ?? "list"} initialId={recordId} />
        ) : section === "applications" ? (
          <Applications key={recordId ?? "list"} initialId={recordId} />
        ) : section === "analytics" ? (
          <Analytics
            key={recordId ?? "reports"}
            initialVacancyId={recordId}
            openRecord={open}
          />
        ) : section === "tasks" ? (
          <Tasks />
        ) : section === "settings" ? (
          <Settings textScale={textScale} onTextScale={setTextScale} />
        ) : (
          <BackgroundJobs />
        )}
      </main>
    </div>
  );
}
