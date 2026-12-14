# Synthetic-v2 dataset analysis

- Dataset manifest SHA-256: `sha256:fa5f43d694a8f60c5e67782c925e3a21bd31fcc859a41ea8e25923eacec7d185`
- Seed: `20261214`; operation cutoff: `2026-11-30T23:59:59.999999+03:00`
- Total Parquet bytes: 418,847,485
- Application partitions: train 280,000, validation_select 30,000, validation_calibration 30,000, test 60,000
- File schemas, Parquet row counts, recorded SHA-256 digests and frozen application/entity quotas all verified.
- Candidate, vacancy and application identifiers are disjoint across all partitions; no identifier values are exported.
- Match-stage availability checks pass; `latent_fit` and all potential outcomes are excluded from the model feature contract.
- The test partition was not opened for target or feature analysis; only manifest quotas, schemas, row counts and file hashes were checked.

## Target support and observed outcomes

Potential targets are fully defined synthetic scenario outcomes. Observed targets are evaluated only after confirmed employment starts and may remain unknown when follow-up is incomplete.

| Split | Applications | A positive | R12 positive | P at 1.0 | Observed Q known / starts |
|---|---:|---:|---:|---:|---:|
| train | 280,000 | 81.3% | 81.0% | 66.9% | 7,705 / 12,166 |
| validation_select | 30,000 | 81.7% | 81.2% | 66.8% | 812 / 1,331 |
| validation_calibration | 30,000 | 82.0% | 81.2% | 67.2% | 859 / 1,354 |

## K3 decision

**Accepted for K4 with interpretation limits.** Structural and temporal checks passed, all six role families and both classes are represented in development, and the validation partitions have similar potential-outcome prevalence. The main caveat is the high success base rate and a ceiling-heavy P target; report balanced and ranking metrics and inspect role-specific calibration and errors.

## Target means by application-time role family (train)

| Role family | n | P | R12 | A | V | Q |
|---|---:|---:|---:|---:|---:|---:|
| equipment_selection | 67,200 | 0.760 | 0.798 | 0.804 | 0.535 | 0.758 |
| installation | 39,200 | 0.806 | 0.830 | 0.826 | 0.367 | 0.773 |
| service_commissioning | 28,000 | 0.791 | 0.817 | 0.820 | 0.504 | 0.776 |
| system_design | 39,200 | 0.756 | 0.796 | 0.800 | 0.635 | 0.765 |
| technical_procurement | 44,800 | 0.798 | 0.821 | 0.819 | 0.568 | 0.786 |
| technical_sales | 61,600 | 0.782 | 0.809 | 0.815 | 0.517 | 0.770 |

## Feature signal (train only)

The values below are univariate associations, not model validation metrics. Binary AUC is direction-free in the summary (`max(AUC, 1−AUC)`).

| Feature | P ρ | R12 ρ | A ρ | V ρ | Q ρ | R12 AUC | A AUC |
|---|---:|---:|---:|---:|---:|---:|---:|
| total_experience_months | 0.249 | 0.120 | 0.130 | 0.144 | 0.231 | 0.588 | 0.596 |
| relevant_experience_months | 0.278 | 0.133 | 0.145 | 0.161 | 0.258 | 0.598 | 0.607 |
| skill_score | 0.727 | 0.314 | 0.350 | 0.367 | 0.627 | 0.749 | 0.778 |
| experience_score | 0.535 | 0.258 | 0.278 | 0.307 | 0.507 | 0.693 | 0.707 |
| qualification_score | 0.478 | 0.388 | 0.382 | 0.312 | 0.412 | 0.695 | 0.694 |
| text_score | 0.026 | 0.059 | 0.050 | -0.129 | -0.047 | 0.543 | 0.537 |
| match_score | 0.779 | 0.328 | 0.367 | 0.401 | 0.687 | 0.770 | 0.801 |

## V1 vs v2 (train potential labels)

| Target | v1 n / mean or rate | v2 n / mean or rate | Change |
|---|---:|---:|---:|
| potential_P | 140,000 / 0.584 | 280,000 / 0.780 | +0.195 |
| potential_V | 140,000 / 0.438 | 280,000 / 0.524 | +0.086 |
| potential_Q | 140,000 / 0.661 | 280,000 / 0.770 | +0.109 |
| potential_A | 140,000 / 0.795 | 280,000 / 0.813 | +0.018 |
| potential_R12 | 140,000 / 0.748 | 280,000 / 0.810 | +0.062 |

## K1 pilot model results (three seeds; validation only)

These exploratory results use like-sized 8,400-row training and 900-row validation cohorts (one v1 reference seed versus three v2 pilot seeds); they are not final models trained on the 400k release.

| Version | P MAE / within ±0.10 | V MAE / within ±0.10 | Q MAE / within ±0.10 | A ROC-AUC / Brier | R12 ROC-AUC / Brier |
|---|---:|---:|---:|---:|---:|
| synthetic-v1 | 0.194 / 32.4% | 0.220 / 28.0% | 0.168 / 33.3% | 0.596 / 0.164 | 0.533 / 0.187 |
| synthetic-v2 | 0.050 / 82.4% | 0.089 / 74.9% | 0.088 / 70.4% | 0.860 / 0.092 | 0.837 / 0.097 |

## Figures

- [PNG](figures/split_and_binary_prevalence.png) · [SVG](figures/split_and_binary_prevalence.svg)
- [PNG](figures/potential_outcomes_by_role.png) · [SVG](figures/potential_outcomes_by_role.svg)
- [PNG](figures/train_feature_target_associations.png) · [SVG](figures/train_feature_target_associations.svg)
- [PNG](figures/observed_label_coverage.png) · [SVG](figures/observed_label_coverage.svg)
- [PNG](figures/experience_by_role.png) · [SVG](figures/experience_by_role.svg)

## Scope and limitations

The profile and associations describe the synthetic scenario and do not establish real-world predictive validity. Engineering source materials inform role vocabulary and experience shapes; they do not empirically validate the outcome-generating coefficients. No synthetic-v2 test targets were opened or used to tune the generator. See the multi-seed pilot for train/validation-only reference-model results.
