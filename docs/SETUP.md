# Запуск и проверка на macOS

Из корня репозитория установите зависимости через `bash scripts/setup_dev.sh`, проверьте окружение через `bash scripts/check_env.sh` и запустите `bash scripts/dev.sh`. Для разработки сохраняйте зависимости в проектном окружении. Готовую локально подписанную сборку открывайте из `dist/PRISM-AI.app`.

## Cloudflare

При необходимости включите Workers AI в панели Cloudflare, создайте AI Gateway и запишите идентификаторы аккаунта и gateway. Для создания gateway через API используйте временный токен с AI Gateway Read, AI Gateway Edit и Workers AI Read. Для штатных REST-запросов приложения используйте отдельный токен Workers AI Read для выбранного аккаунта. Отключите логирование запросов и ответов и кэш в gateway. [Настройка AI Gateway](https://developers.cloudflare.com/ai-gateway/get-started/) · [REST API](https://developers.cloudflare.com/ai-gateway/usage/rest-api/)

Укажите данные в разделе внешних сервисов и запустите проверку соединения. Для разработки заполните игнорируемый `.env.local` по [.env.example](../.env.example) и запустите `bash scripts/dev.sh --cloudflare-env`. Модель по умолчанию — `@cf/google/gemma-4-26b-a4b-it`.

## Проверка перед выпуском

- Выполните `./scripts/check.sh` и `./.venv/bin/python -m ml validate --profile release`.
- Выполните `./scripts/build_macos.sh --help` и соберите локально подписанный пакет по параметрам команды. Проверьте подпись через `codesign --verify --deep --strict dist/PRISM-AI.app`.
- Создайте новые тестовые файлы командой `./.venv/bin/python scripts/acceptance_inputs.py local-review`. Проверьте пакет командой `./.venv/bin/python scripts/verify_macos_bundle.py dist/PRISM-AI.app local-review .local/acceptance/local-review/inputs/resume-confirmed-scan.pdf --check-cache`. Выбирайте новый ID для каждого прогона. Сверьте импорт, прогноз, резервную копию и восстановление.
- Сверьте отчёт приёмки с активной сборкой. [Последний протокол](../reports/acceptance/prism-v1-observation-export.json)

## Хранение сборок

Держите одну рабочую `.app` по пути `dist/PRISM-AI.app`. После проверки нового выпуска запустите `./.venv/bin/python -m scripts.prune_macos_apps` для просмотра списка старых сгенерированных пакетов. Добавьте `--apply` для их удаления. Команда сначала проверяет подпись активной сборки, а манифесты, результаты приёмки и профили остаются доступны. Для восстановления старой версии пересоберите нужный коммит с артефактами, перечисленными в манифесте.
