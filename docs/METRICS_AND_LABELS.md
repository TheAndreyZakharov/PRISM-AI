# Метрики и метки

P отражает результативность, R12 — удержание к 365-му дню, A — адаптацию, V — скорость выхода на продуктивность. Q = 0,40 × P + 0,30 × R12 + 0,20 × A + 0,10 × V. Например, при P = 0,8, R12 = 1, A = 1 и V = 0,6 получается Q = 0,88. Для наблюдаемого удержания уход до 365-го дня даёт 0, работа на контрольный день даёт 1, открытое окно даёт null. Если человек не вышел, наблюдаемое качество отсутствует.

- Для P, V и Q использовать MAE, RMSE и R². Например, при фактическом Q 0,8 и прогнозе 0,7 абсолютная ошибка равна 0,1.
- Для A и R12 использовать ROC-AUC, PR-AUC, log loss, Brier и диагностику калибровки.
- Сравнивать модели с базовыми методами на одинаковом этапе и разбиении. Операционные затраты и сроки анализировать отдельно. Для сравнения сценариев фиксировать период и знаменатель.

[Формулы, веса и окна](DEVELOPMENT_PLAN.md#6-формулы-и-целевые-переменные) · [Контрольные расчёты](../reports/evaluation/c2/calculation_cases.md) · [Протокол baseline](../reports/models/baseline/v1/protocol.md) · [Проверка synthetic-v2](../ml/artifacts/synthetic-v2-20261215/final-evaluation.json) · [Архив synthetic-v1](../ml/artifacts/candidate-v2/final-evaluation.json)

## Когорты в отчётах

| Отчёт | Набор и роль данных | Выпуск генератора | Цели |
| --- | --- | --- | --- |
| Сравнение моделей D3 | synthetic-v1, обучение train и сравнение validation_select | synthetic-v1 | P, R12, A, V, Q. Срок и затраты оцениваются на заполнившихся вакансиях |
| Итоговая оценка в приложении | synthetic-v1, неизменяемый test | synthetic-v1 | P, R12, A, V, Q по этапу. Срез по роли использует соответствующую часть того же test |
| Подбор ширины интервала Q и калибровка | synthetic-v1, validation_calibration | synthetic-v1 | Ошибка Q, вероятности A и R12 |
| Внешняя диагностика | Отложенная test-часть каждого исходного набора после фиксированного разбиения. Для AI Fair Recruitment используется метка Hiring_Decision | Выпуск синтетического генератора PRISM-AI к исходным наборам неприменим | Цель каждого набора указана в его карточке. Сравнение относится к этой цели |
| Локальная аналитика | Записи выбранного профиля в указанном периоде и на дату среза | Для записей профиля используется их собственное происхождение | Воронка, затраты, сроки и наблюдаемые исходы по определению выбранного отчёта |

[Карточки моделей по этапам и целям](MODEL_CARDS.md) · [Исходные наборы и их цели](../reports/index.md#b4--b4-v4) · [Проверка происхождения в PDF](../reports/acceptance/prism-v1-report-provenance.json)

## Цели независимых исходных наборов

В таблице ниже test — отложенная часть конкретного исходного набора. Все четыре объёма приведены в порядке train, validation_select, validation_calibration, test. Генератор PRISM-AI здесь неприменим. Полный идентификатор исходной версии доступен в манифесте каждого профиля.

| Набор и таблица | Версия | Целевая переменная | Train / отбор / калибровка / test |
| --- | --- | --- | ---: |
| [ai-fair-recruitment / fair-selection](../reports/models/source-diagnostic/b4-v4-fair-selection/evaluation.json) | `v1` | `Hiring_Decision` | 84840 / 9090 / 9090 / 18180 |
| [ai-recruitment-pipeline / pipeline](../reports/models/source-diagnostic/b4-v4-pipeline/evaluation.json) | `v1` | `decision` | 7122 / 763 / 763 / 1526 |
| [attrition-leadership / attrition](../reports/models/source-diagnostic/b4-v4-attrition/evaluation.json) | `v1` | `EmploymentStatus` | 35000 / 3750 / 3750 / 7500 |
| [hrmd-recruitment / hrmd](../reports/models/source-diagnostic/b4-v4-hrmd/evaluation.json) | `cdf938000a8f` | `Recruitment Cost` | 350 / 38 / 37 / 75 |
| [huebner-v13 / huebner](../reports/models/source-diagnostic/b4-v4-huebner/evaluation.json) | `71f24acc8c48` | `Termd` | 218 / 23 / 23 / 46 |
| [resume-ranking / ranking](../reports/models/source-diagnostic/b4-v4-ranking/evaluation.json) | `v1` | `matched_score` | 6817 / 682 / 681 / 1364 |
| [resume-screening-200k / screening-200k](../reports/models/source-diagnostic/b4-v4-screening-200k/evaluation.json) | `v1` | `hired` | 140000 / 15000 / 15000 / 30000 |
| [skillspan / skillspan](../reports/models/source-diagnostic/b4-v4-skillspan/evaluation.json) | `4fa40df6be23` | `source_skill_token_label` | 14066 / 3727 / 3612 / 42786 |
| [synthetic-employee-records / employees](../reports/models/source-diagnostic/b4-v4-employees/evaluation.json) | `v2` | `Performance Score` | 2100 / 225 / 225 / 450 |
| [synthetic-employee-records / surveys](../reports/models/source-diagnostic/b4-v4-surveys/evaluation.json) | `v2` | `Engagement Score` | 2100 / 225 / 225 / 450 |
| [synthetic-employee-records / training](../reports/models/source-diagnostic/b4-v4-training/evaluation.json) | `v2` | `Training Outcome` | 2100 / 225 / 225 / 450 |
| [synthetic-employee-records / employee-source-applicants](../reports/models/source-diagnostic/b4-v4-employee-source-applicants/evaluation.json) | `v2` | `Status` | 2100 / 225 / 225 / 450 |
