# Synthetic v2 factor analysis

This analysis does not train or change any model. It combines the frozen release's stored Q explanations with role-specific correlations computed from the cached synthetic-v2 training snapshots.

## Method and scope

- Frozen model weights were checksum-matched to the registered `synthetic-v2-20261215` release.
- Stage importance uses the D4 neutral-reference permutation-Shapley summaries: 128 eligible validation-calibration examples per stage and 32 permutations per example.
- Role-family associations use the match-stage training snapshots, potential Q labels and pairwise-complete Spearman correlations. No feature or model was selected from these results.
- SHAP contribution is influence on the model's composite Q prediction relative to its neutral reference. Spearman rho is a one-feature association with generated Q. Neither is a causal effect.

## Top model inputs by stage

| Stage | Top five inputs by mean absolute SHAP contribution to Q |
|---|---|
| match | `qualification_score` 0.218; `experience_score` 0.082; `skill_score` 0.078; `match_score` 0.035; `total_experience_months` 0.030 |
| screening | `qualification_score` 0.241; `experience_score` 0.101; `skill_score` 0.082; `resume_text` 0.025; `relevant_experience_months` 0.025 |
| assessment | `qualification_score` 0.170; `skill_score` 0.090; `experience_score` 0.069; `match_score` 0.026; `relevant_experience_months` 0.016 |
| interview | `qualification_score` 0.174; `experience_score` 0.069; `skill_score` 0.068; `relevant_experience_months` 0.019; `vacancy_family` 0.013 |
| offer | `qualification_score` 0.181; `skill_score` 0.104; `experience_score` 0.073; `text_score` 0.023; `relevant_experience_months` 0.021 |

## Match-stage associations by role family

| Role family | n | Strongest positive associations with generated Q |
|---|---:|---|
| equipment_selection | 67,200 | `match_score` ρ=0.717 (n=15,205); `skill_score` ρ=0.651 (n=20,645); `experience_score` ρ=0.627 (n=33,902) |
| installation | 39,200 | `match_score` ρ=0.704 (n=17,599); `skill_score` ρ=0.616 (n=23,751); `experience_score` ρ=0.449 (n=19,941) |
| service_commissioning | 28,000 | `match_score` ρ=0.733 (n=13,677); `skill_score` ρ=0.663 (n=18,489); `experience_score` ρ=0.436 (n=14,366) |
| system_design | 39,200 | `match_score` ρ=0.734 (n=8,998); `skill_score` ρ=0.680 (n=12,297); `experience_score` ρ=0.629 (n=19,922) |
| technical_procurement | 44,800 | `match_score` ρ=0.733 (n=22,015); `skill_score` ρ=0.664 (n=29,538); `experience_score` ρ=0.413 (n=22,953) |
| technical_sales | 61,600 | `match_score` ρ=0.724 (n=21,660); `skill_score` ρ=0.644 (n=29,882); `experience_score` ρ=0.476 (n=31,270) |

## Generator relationship

The synthetic-v2 outcome generator weights match evidence as skill 0.55, experience 0.30, and qualification 0.15 when creating latent fit. These are scenario design parameters, not learned coefficients or empirical effect sizes.
The frozen model's Q SHAP ranking places `qualification_score` first across stages, while the simple train association and generator design give stronger signal to combined matching/skill evidence. SHAP and marginal correlation answer different questions and the matching features overlap; this difference should be reported as a model behavior, not translated into a causal or hiring rule.

## Interpretation

- Skills, experience, qualifications and match scores are represented in the synthetic scenario and provide measurable signals. Their relative size changes by stage and role family.
- `match_score` is an aggregate of component match signals, so it overlaps with skill, experience, qualification and text features. Do not interpret their separate values as independent effects.
- Assessment and interview results are later-stage information. Their presence in later-stage model explanations does not make them available for initial screening.
- These results characterize the chosen synthetic scenario and its frozen model. They do not establish causation or claim empirical findings about real employees.

## Figures

- `figures/feature-importance-by-stage.svg` — frozen model SHAP importance by stage.
- `figures/train-factor-associations-by-role.svg` — feature-to-Q associations by role family in synthetic training data.

The notebook `notebooks/synthetic/synthetic-v2-factor-analysis.ipynb` presents the analysis tables and figures.
