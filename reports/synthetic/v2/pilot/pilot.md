# Synthetic-v2 generator signal pilot

This small multi-seed pilot checks learnable associations under the synthetic scenario. It is not a real-world validity claim and its validation scores are not final model results.

| Release | Seed | Target | Model | Train n | Validation n | Metrics |
|---|---:|---|---|---:|---:|---|
| synthetic-v2-pilot | 20261214 | potential_Q | dummy | 8400 | 900 | mae=0.1842, r2=-0.1493 |
| synthetic-v2-pilot | 20261214 | potential_Q | linear | 8400 | 900 | mae=0.1567, r2=0.2872 |
| synthetic-v2-pilot | 20261214 | potential_Q | tabular | 8400 | 900 | mae=0.1422, r2=0.4195 |
| synthetic-v2-pilot | 20261214 | potential_A | dummy | 8400 | 900 | roc_auc=0.5000, pr_auc=0.8589, brier=0.1212, positive_rate=0.8589 |
| synthetic-v2-pilot | 20261214 | potential_A | linear | 8400 | 900 | roc_auc=0.6626, pr_auc=0.9172, brier=0.1179, positive_rate=0.8589 |
| synthetic-v2-pilot | 20261214 | potential_A | tabular | 8400 | 900 | roc_auc=0.6922, pr_auc=0.9264, brier=0.1116, positive_rate=0.8589 |
| synthetic-v2-pilot | 20261214 | potential_R12 | dummy | 8400 | 900 | roc_auc=0.5000, pr_auc=0.7744, brier=0.1751, positive_rate=0.7744 |
| synthetic-v2-pilot | 20261214 | potential_R12 | linear | 8400 | 900 | roc_auc=0.5785, pr_auc=0.8195, brier=0.1729, positive_rate=0.7744 |
| synthetic-v2-pilot | 20261214 | potential_R12 | tabular | 8400 | 900 | roc_auc=0.5813, pr_auc=0.8160, brier=0.1734, positive_rate=0.7744 |
| synthetic-v2-pilot | 20261215 | potential_Q | dummy | 8400 | 900 | mae=0.1733, r2=-0.1038 |
| synthetic-v2-pilot | 20261215 | potential_Q | linear | 8400 | 900 | mae=0.1412, r2=0.3509 |
| synthetic-v2-pilot | 20261215 | potential_Q | tabular | 8400 | 900 | mae=0.1276, r2=0.4784 |
| synthetic-v2-pilot | 20261215 | potential_A | dummy | 8400 | 900 | roc_auc=0.5000, pr_auc=0.8422, brier=0.1329, positive_rate=0.8422 |
| synthetic-v2-pilot | 20261215 | potential_A | linear | 8400 | 900 | roc_auc=0.6684, pr_auc=0.9035, brier=0.1269, positive_rate=0.8422 |
| synthetic-v2-pilot | 20261215 | potential_A | tabular | 8400 | 900 | roc_auc=0.6702, pr_auc=0.8982, brier=0.1251, positive_rate=0.8422 |
| synthetic-v2-pilot | 20261215 | potential_R12 | dummy | 8400 | 900 | roc_auc=0.5000, pr_auc=0.8044, brier=0.1574, positive_rate=0.8044 |
| synthetic-v2-pilot | 20261215 | potential_R12 | linear | 8400 | 900 | roc_auc=0.5855, pr_auc=0.8329, brier=0.1546, positive_rate=0.8044 |
| synthetic-v2-pilot | 20261215 | potential_R12 | tabular | 8400 | 900 | roc_auc=0.5957, pr_auc=0.8448, brier=0.1557, positive_rate=0.8044 |
| synthetic-v2-pilot | 20261216 | potential_Q | dummy | 8400 | 900 | mae=0.1687, r2=-0.1029 |
| synthetic-v2-pilot | 20261216 | potential_Q | linear | 8400 | 900 | mae=0.1451, r2=0.3016 |
| synthetic-v2-pilot | 20261216 | potential_Q | tabular | 8400 | 900 | mae=0.1334, r2=0.4092 |
| synthetic-v2-pilot | 20261216 | potential_A | dummy | 8400 | 900 | roc_auc=0.5000, pr_auc=0.8656, brier=0.1165, positive_rate=0.8656 |
| synthetic-v2-pilot | 20261216 | potential_A | linear | 8400 | 900 | roc_auc=0.6847, pr_auc=0.9285, brier=0.1104, positive_rate=0.8656 |
| synthetic-v2-pilot | 20261216 | potential_A | tabular | 8400 | 900 | roc_auc=0.6873, pr_auc=0.9240, brier=0.1111, positive_rate=0.8656 |
| synthetic-v2-pilot | 20261216 | potential_R12 | dummy | 8400 | 900 | roc_auc=0.5000, pr_auc=0.8167, brier=0.1504, positive_rate=0.8167 |
| synthetic-v2-pilot | 20261216 | potential_R12 | linear | 8400 | 900 | roc_auc=0.6010, pr_auc=0.8592, brier=0.1484, positive_rate=0.8167 |
| synthetic-v2-pilot | 20261216 | potential_R12 | tabular | 8400 | 900 | roc_auc=0.6182, pr_auc=0.8662, brier=0.1502, positive_rate=0.8167 |
| synthetic-v1-reference | 20261214 | potential_Q | dummy | 8400 | 900 | mae=0.1728, r2=-0.0539 |
| synthetic-v1-reference | 20261214 | potential_Q | linear | 8400 | 900 | mae=0.1715, r2=0.0367 |
| synthetic-v1-reference | 20261214 | potential_Q | tabular | 8400 | 900 | mae=0.1723, r2=0.0328 |
| synthetic-v1-reference | 20261214 | potential_A | dummy | 8400 | 900 | roc_auc=0.5000, pr_auc=0.8056, brier=0.1566, positive_rate=0.8056 |
| synthetic-v1-reference | 20261214 | potential_A | linear | 8400 | 900 | roc_auc=0.5457, pr_auc=0.8321, brier=0.1566, positive_rate=0.8056 |
| synthetic-v1-reference | 20261214 | potential_A | tabular | 8400 | 900 | roc_auc=0.5246, pr_auc=0.8195, brier=0.1595, positive_rate=0.8056 |
| synthetic-v1-reference | 20261214 | potential_R12 | dummy | 8400 | 900 | roc_auc=0.5000, pr_auc=0.7222, brier=0.2012, positive_rate=0.7222 |
| synthetic-v1-reference | 20261214 | potential_R12 | linear | 8400 | 900 | roc_auc=0.5259, pr_auc=0.7393, brier=0.2009, positive_rate=0.7222 |
| synthetic-v1-reference | 20261214 | potential_R12 | tabular | 8400 | 900 | roc_auc=0.5070, pr_auc=0.7222, brier=0.2030, positive_rate=0.7222 |

The compared inputs are match-stage skill, experience and qualification evidence plus role family and seniority. Latent fit and future outcomes are excluded from predictors. The v1 reference uses a fixed-size sample of its original train and validation-selection cohorts for a like-sized comparison.
