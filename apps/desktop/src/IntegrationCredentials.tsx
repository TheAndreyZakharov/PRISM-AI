import { invoke } from "@tauri-apps/api/core";
import { useEffect, useState } from "react";
import type { components } from "../../../packages/contracts/api.generated";

type S = components["schemas"];
type Provider = "cloudflare" | "horilla" | "plane";
const messages: Record<string, string> = {
  integration_keychain_unavailable: "macOS не предоставила доступ к Keychain.",
  integration_invalid_keychain_entry:
    "Запись Keychain недоступна. Сохраните токен заново.",
  integration_config_required: "Сначала сохраните параметры сервиса.",
  integration_secret_required: "Сначала сохраните токен в Keychain.", // pragma: allowlist secret
  integration_invalid_token: "Введите токен без пробелов.",
  integration_open_failed: "Не удалось открыть страницу Cloudflare.",
};

export default function IntegrationCredentials({
  provider,
  target,
}: {
  provider: Provider;
  target?: string;
}) {
  const [status, setStatus] = useState<{
    target: string;
    stored: boolean;
  }>();
  const stored = status?.target === target ? status?.stored : undefined;
  const checking = !!target && stored === undefined;
  const [busy, setBusy] = useState(false);
  const [confirmPrivacy, setConfirmPrivacy] = useState(false);
  const [message, setMessage] = useState("");
  const [problem, setProblem] = useState("");
  const title =
    provider === "cloudflare"
      ? "Cloudflare"
      : provider === "horilla"
        ? "Horilla"
        : "Plane";

  useEffect(() => {
    if (!target) return;
    let closed = false;
    void invoke<boolean>("integration_secret_status", { provider }).then(
      (value) => {
        if (!closed) setStatus({ target, stored: value });
      },
      (error: unknown) => {
        if (!closed) {
          setStatus({ target, stored: false });
          setProblem(
            messages[String(error)] ?? "Не удалось проверить запись Keychain.",
          );
        }
      },
    );
    return () => {
      closed = true;
    };
  }, [provider, target]);

  async function act(action: () => Promise<void>) {
    setBusy(true);
    setProblem("");
    setMessage("");
    try {
      await action();
    } catch (error) {
      setProblem(
        error instanceof Error
          ? error.message
          : (messages[String(error)] ?? "Не удалось выполнить действие."),
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="workspace-card editor">
      <h3>{title}</h3>
      <p>
        {checking
          ? "Проверяем наличие токена в Keychain…"
          : stored
            ? "Токен для текущего подключения сохранён в Keychain."
            : target
              ? "Для текущего подключения сохранённого токена пока нет."
              : "Сначала сохраните параметры сервиса."}
      </p>
      <form
        className="field-actions"
        onSubmit={(event) => {
          event.preventDefault();
          if (!target || checking || busy) return;
          const form = event.currentTarget;
          const token = String(new FormData(form).get("token") ?? "").trim();
          void act(async () => {
            await invoke("store_integration_secret", { provider, token });
            form.reset();
            setStatus({ target, stored: true });
            setMessage("Токен сохранён.");
          });
        }}
      >
        <label>
          Токен {title}
          <input
            name="token"
            type="password"
            autoComplete="new-password"
            minLength={8}
            maxLength={8192}
            required
            disabled={busy}
            spellCheck={false}
            autoCapitalize="none"
          />
        </label>
        <button disabled={!target || checking || busy}>
          Сохранить в Keychain
        </button>
      </form>
      {provider === "cloudflare" && (
        <label>
          <input
            type="checkbox"
            checked={confirmPrivacy}
            disabled={!target || busy}
            onChange={(event) => setConfirmPrivacy(event.currentTarget.checked)}
          />
          В настройках этого AI Gateway отключены запись тел запросов и ответов
          и кэш. Подтвердить при проверке соединения.
        </label>
      )}
      <div className="field-actions">
        <button
          type="button"
          disabled={!stored || busy}
          onClick={() =>
            void act(async () => {
              const result = await invoke<{
                status: number;
                body: S["IntegrationConnection"] | S["Error"];
              }>("check_integration_connection", {
                provider,
                confirmGatewayPrivacy:
                  provider === "cloudflare" && confirmPrivacy,
              });
              if ("message" in result.body)
                throw new Error(result.body.message);
              setMessage(
                result.body.model
                  ? `Соединение с моделью ${result.body.model} проверено.${confirmPrivacy ? " Настройки конфиденциальности подтверждены." : ""}`
                  : "Соединение проверено.",
              );
            })
          }
        >
          Проверить соединение
        </button>
        <button
          type="button"
          disabled={checking || busy}
          onClick={() =>
            void act(async () => {
              await invoke("remove_integration_secret", { provider });
              setStatus(target ? { target, stored: false } : undefined);
              setMessage("Запись удалена из Keychain.");
            })
          }
        >
          Удалить токен
        </button>
        {provider === "cloudflare" && (
          <>
            <button
              type="button"
              className="quiet-button"
              disabled={busy}
              onClick={() =>
                void act(() =>
                  invoke("open_cloudflare_page", { page: "gateway" }),
                )
              }
            >
              Открыть AI Gateway
            </button>
            <button
              type="button"
              className="quiet-button"
              disabled={busy}
              onClick={() =>
                void act(() =>
                  invoke("open_cloudflare_page", { page: "logging" }),
                )
              }
            >
              Настройки логов AI Gateway
            </button>
          </>
        )}
      </div>
      {provider === "cloudflare" && (
        <p>
          Проверка доступна при выключенных облачных пояснениях. Она отправляет
          короткий синтетический запрос без кадровых данных.
        </p>
      )}
      {problem && (
        <p role="alert" className="problem">
          {problem}
        </p>
      )}
      {message && <p role="status">{message}</p>}
    </div>
  );
}
