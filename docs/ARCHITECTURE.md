# Архитектура PRISM-AI

```mermaid
flowchart LR
  UI[React и Tauri] -->|loopback| API[Локальный API]
  API --> DB[(SQLite и вложения профиля)]
  API --> ML[Локальные модели]
  API --> Jobs[Очередь задач]
  Jobs --> Market[Работа России]
  Jobs -->|подтверждённые агрегаты| AI[Cloudflare Workers AI]
  Jobs -->|выбранные записи| HR[Horilla]
  DB --> Backup[Зашифрованная копия]
```

Tauri запускает локальный сервис и управляет нативными диалогами. Сервис проверяет запросы, сохраняет записи и ведёт фоновые операции. Импорт проходит предпросмотр и подтверждение. Модель использует снимок доступных на этапе признаков. Текст Cloudflare дополняет сохранённый прогноз. Смена активного комплекта проходит проверку манифеста и оценки. [API](LOCAL_API_CONTRACT.md) · [Хранилище](RECRUITMENT_STORAGE.md) · [Проверка отката](RESULTS.md#r123--model-rollback-verified-in-an-isolated-registry)
