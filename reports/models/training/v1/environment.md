# Локальное окружение эксперимента D3

На macOS 27.0.1 arm64 проверены импорты и запуск PyTorch 2.15.0, XGBoost 3.4.1, LightGBM 4.7.0, CatBoost 1.2.10, Optuna 5.1.0 и Transformers 5.27.1. XGBoost, LightGBM и CatBoost обучились на короткой числовой проверке. Optuna сохранила два испытания в SQLite и открыла исследование повторно. PyTorch выполнил прямые и обратные вычисления для MLP, FT-Transformer и многоцелевой версии на CPU и Apple Metal.

XGBoost и LightGBM используют локальный LLVM OpenMP 23.1.7 из проверенного архива. После проверки SHA-256 из архива извлечена библиотека в `.local/native/openmp/`. Оболочка проекта указывает на этот каталог. [Манифест OpenMP](openmp.json) · [Исходный пакет](https://formulae.brew.sh/formula/libomp)

Для текста используется зафиксированная ревизия `intfloat/multilingual-e5-base`. Локально скачаны веса Safetensors и пять файлов конфигурации и токенизатора. Проверка offline дала нормированные векторы размерности 768 с префиксами `query:` для вакансии и `passage:` для резюме. В контрольном примере косинус для резюме по подбору насосов составил 0,8567, для резюме по вентиляции — 0,8264. Это проверка подключения и нормализации модели. [Ревизия E5](https://huggingface.co/intfloat/multilingual-e5-base/tree/d13f1b27baf31030b7fd040960d60d909913633f) · [Файлы и хеши](e5-acquisition.json) · [Проверка E5](e5-smoke.json)

Для пяти этапов выпущены десять локальных матриц. Они содержат train и validation selection, рассчитанные с параметрами D1. Исходы разделены на потенциальные и наблюдаемые. Идентификаторы нужны для групповых проверок, а матрицы числовых и категориальных признаков хранятся отдельно. Текст представлен ключами локального кэша E5. [Манифест входов D3](stage-inputs.json)

Полный кэш разработки содержит 52 677 уникальных векторов резюме и 432 вектора вакансий размерности 768. Проверены хеши всех 27 частей и разрешение текстовых ключей во всех десяти матрицах. Кэш и входы находятся в локальных каталогах `.local/d3/e5-cache-v1` и `.local/d3/stage-data-v1`. [Манифест кэша](e5-development-cache.json)

На полных train и validation selection рассчитаны все 50 базовых моделей для заявок. Ridge для Q получил MAE 0,1703 на сопоставлении и 0,1400 на оффере. Эти результаты относятся к разным когортам этапов. Сравнение на общей когорте входит в следующий прогон. [Метрики полных базовых моделей](full-baselines.json)

## Воспроизведение окружения

```bash
source scripts/project_env.sh
uv sync --locked --group analysis --group generator-comparison --group model-training --managed-python --python "$(cat .python-version)"
.venv/bin/python -m ml.native_runtime
source scripts/project_env.sh
.venv/bin/python -m ml.text.embeddings acquire
HF_HUB_OFFLINE=1 .venv/bin/python -m ml.text.embeddings smoke --device mps
.venv/bin/python -m ml.modeling.stage_data --output .local/d3/stage-data-new \
  --preprocessors .local/d1/preprocessing-v1-final/preprocessors.json
HF_HUB_OFFLINE=1 .venv/bin/python -m ml.text.cache \
  --device mps --output .local/d3/e5-cache-new
```

Команда построения кэша принимает `--resume` для ранее начатого каталога с той же конфигурацией. Источники и кэши остаются в локальном репозитории.

## Команды обучения D3

Из корня проекта `.venv/bin/python -m ml train classical` запускает одно исследование Optuna по указанным стадии, цели и библиотеке. `.venv/bin/python -m ml train neural` обучает одну конфигурацию для заданных стадии, архитектуры, типа исходов, seed и устройства. Входы и выходы передаются путями внутри `.local/d3/`. При повторном запуске с тем же каталогом обучение продолжается по сохранённым результатам и сверяет параметры с первым запуском.

```bash
source scripts/project_env.sh
.venv/bin/python -m ml train classical --help
.venv/bin/python -m ml train neural --help
.venv/bin/python -m ml evaluate --help
```

Полные очереди запускаются через `scripts/train_classical.sh`, `scripts/train_neural.sh` и `scripts/train_mlp.sh` в уже подготовленном окружении проекта. Команда `evaluate` собирает графики и публикует полный отчёт по готовой сетке. [Порядок формирования отчёта](development_checks.md#графики-и-проверка-завершённости-сравнения)
