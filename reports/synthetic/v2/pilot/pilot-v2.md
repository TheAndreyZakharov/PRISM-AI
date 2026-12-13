# Synthetic-v2 generator signal pilot

This small multi-seed pilot checks learnable associations under the synthetic scenario. It is not a real-world validity claim and its validation scores are not final model results.

For binary targets, ROC AUC measures ranking quality. A classification threshold is selected only on `validation_calibration` to maximize balanced accuracy, then accuracy and balanced accuracy are reported on the separate `validation_select` cohort; this avoids using the test split for threshold tuning. Positive-class rate is included because the outcomes are imbalanced. For the continuous Q target, `within_0_10` is the share of predictions within 0.10 on the normalized 0–1 scale.

| Release | Seed | Target | Model | Train n | Validation n | Metrics |
|---|---:|---|---|---:|---:|---|
| synthetic-v2-pilot-signal-v3 | 20261226 | potential_P | dummy | 8400 | 900 | mae=0.2308, r2=-0.3695, within_0_10=0.6944 |
| synthetic-v2-pilot-signal-v3 | 20261226 | potential_P | linear | 8400 | 900 | mae=0.1952, r2=0.6225, within_0_10=0.2167 |
| synthetic-v2-pilot-signal-v3 | 20261226 | potential_P | tabular | 8400 | 900 | mae=0.0477, r2=0.9325, within_0_10=0.8222 |
| synthetic-v2-pilot-signal-v3 | 20261226 | potential_R12 | dummy | 8400 | 900 | roc_auc=0.5000, pr_auc=0.8056, brier=0.1566, accuracy_at_0.500=0.8056, balanced_accuracy_at_0.500=0.5000, positive_rate=0.8056 |
| synthetic-v2-pilot-signal-v3 | 20261226 | potential_R12 | linear | 8400 | 900 | threshold=0.835, calibration balanced accuracy=0.7545; roc_auc=0.8343, pr_auc=0.9348, brier=0.1084, accuracy_at_0.835=0.7633, balanced_accuracy_at_0.835=0.7751, positive_rate=0.8056 |
| synthetic-v2-pilot-signal-v3 | 20261226 | potential_R12 | tabular | 8400 | 900 | threshold=0.825, calibration balanced accuracy=0.7561; roc_auc=0.8678, pr_auc=0.9550, brier=0.0975, accuracy_at_0.825=0.7967, balanced_accuracy_at_0.825=0.7936, positive_rate=0.8056 |
| synthetic-v2-pilot-signal-v3 | 20261226 | potential_A | dummy | 8400 | 900 | roc_auc=0.5000, pr_auc=0.8289, brier=0.1421, accuracy_at_0.500=0.8289, balanced_accuracy_at_0.500=0.5000, positive_rate=0.8289 |
| synthetic-v2-pilot-signal-v3 | 20261226 | potential_A | linear | 8400 | 900 | threshold=0.840, calibration balanced accuracy=0.7938; roc_auc=0.8328, pr_auc=0.9478, brier=0.0982, accuracy_at_0.840=0.7667, balanced_accuracy_at_0.840=0.7716, positive_rate=0.8289 |
| synthetic-v2-pilot-signal-v3 | 20261226 | potential_A | tabular | 8400 | 900 | threshold=0.830, calibration balanced accuracy=0.7939; roc_auc=0.8680, pr_auc=0.9626, brier=0.0888, accuracy_at_0.830=0.7856, balanced_accuracy_at_0.830=0.7908, positive_rate=0.8289 |
| synthetic-v2-pilot-signal-v3 | 20261226 | potential_V | dummy | 8400 | 900 | mae=0.1334, r2=-0.0597, within_0_10=0.5633 |
| synthetic-v2-pilot-signal-v3 | 20261226 | potential_V | linear | 8400 | 900 | mae=0.0968, r2=0.4023, within_0_10=0.7133 |
| synthetic-v2-pilot-signal-v3 | 20261226 | potential_V | tabular | 8400 | 900 | mae=0.0872, r2=0.4867, within_0_10=0.7456 |
| synthetic-v2-pilot-signal-v3 | 20261226 | potential_Q | dummy | 8400 | 900 | mae=0.1963, r2=-0.3597, within_0_10=0.6400 |
| synthetic-v2-pilot-signal-v3 | 20261226 | potential_Q | linear | 8400 | 900 | mae=0.1646, r2=0.5484, within_0_10=0.2967 |
| synthetic-v2-pilot-signal-v3 | 20261226 | potential_Q | tabular | 8400 | 900 | mae=0.0884, r2=0.8173, within_0_10=0.7044 |
| synthetic-v2-pilot-signal-v3 | 20261227 | potential_P | dummy | 8400 | 900 | mae=0.2006, r2=-0.3267, within_0_10=0.7067 |
| synthetic-v2-pilot-signal-v3 | 20261227 | potential_P | linear | 8400 | 900 | mae=0.1908, r2=0.5671, within_0_10=0.2033 |
| synthetic-v2-pilot-signal-v3 | 20261227 | potential_P | tabular | 8400 | 900 | mae=0.0509, r2=0.9070, within_0_10=0.8267 |
| synthetic-v2-pilot-signal-v3 | 20261227 | potential_R12 | dummy | 8400 | 900 | roc_auc=0.5000, pr_auc=0.8211, brier=0.1469, accuracy_at_0.500=0.8211, balanced_accuracy_at_0.500=0.5000, positive_rate=0.8211 |
| synthetic-v2-pilot-signal-v3 | 20261227 | potential_R12 | linear | 8400 | 900 | threshold=0.810, calibration balanced accuracy=0.7610; roc_auc=0.7836, pr_auc=0.9273, brier=0.1100, accuracy_at_0.810=0.7711, balanced_accuracy_at_0.810=0.7222, positive_rate=0.8211 |
| synthetic-v2-pilot-signal-v3 | 20261227 | potential_R12 | tabular | 8400 | 900 | threshold=0.740, calibration balanced accuracy=0.7616; roc_auc=0.8208, pr_auc=0.9429, brier=0.1010, accuracy_at_0.740=0.8144, balanced_accuracy_at_0.740=0.7364, positive_rate=0.8211 |
| synthetic-v2-pilot-signal-v3 | 20261227 | potential_A | dummy | 8400 | 900 | roc_auc=0.5000, pr_auc=0.8400, brier=0.1351, accuracy_at_0.500=0.8400, balanced_accuracy_at_0.500=0.5000, positive_rate=0.8400 |
| synthetic-v2-pilot-signal-v3 | 20261227 | potential_A | linear | 8400 | 900 | threshold=0.825, calibration balanced accuracy=0.7705; roc_auc=0.8302, pr_auc=0.9505, brier=0.0963, accuracy_at_0.825=0.7900, balanced_accuracy_at_0.825=0.7907, positive_rate=0.8400 |
| synthetic-v2-pilot-signal-v3 | 20261227 | potential_A | tabular | 8400 | 900 | threshold=0.690, calibration balanced accuracy=0.7700; roc_auc=0.8568, pr_auc=0.9586, brier=0.0892, accuracy_at_0.690=0.8444, balanced_accuracy_at_0.690=0.7612, positive_rate=0.8400 |
| synthetic-v2-pilot-signal-v3 | 20261227 | potential_V | dummy | 8400 | 900 | mae=0.1251, r2=-0.0481, within_0_10=0.5856 |
| synthetic-v2-pilot-signal-v3 | 20261227 | potential_V | linear | 8400 | 900 | mae=0.0982, r2=0.2971, within_0_10=0.6956 |
| synthetic-v2-pilot-signal-v3 | 20261227 | potential_V | tabular | 8400 | 900 | mae=0.0885, r2=0.3914, within_0_10=0.7611 |
| synthetic-v2-pilot-signal-v3 | 20261227 | potential_Q | dummy | 8400 | 900 | mae=0.1762, r2=-0.3341, within_0_10=0.6478 |
| synthetic-v2-pilot-signal-v3 | 20261227 | potential_Q | linear | 8400 | 900 | mae=0.1628, r2=0.4833, within_0_10=0.3122 |
| synthetic-v2-pilot-signal-v3 | 20261227 | potential_Q | tabular | 8400 | 900 | mae=0.0897, r2=0.7723, within_0_10=0.6900 |
| synthetic-v2-pilot-signal-v3 | 20261228 | potential_P | dummy | 8400 | 900 | mae=0.1921, r2=-0.3071, within_0_10=0.7189 |
| synthetic-v2-pilot-signal-v3 | 20261228 | potential_P | linear | 8400 | 900 | mae=0.1972, r2=0.5270, within_0_10=0.2011 |
| synthetic-v2-pilot-signal-v3 | 20261228 | potential_P | tabular | 8400 | 900 | mae=0.0504, r2=0.9008, within_0_10=0.8244 |
| synthetic-v2-pilot-signal-v3 | 20261228 | potential_R12 | dummy | 8400 | 900 | roc_auc=0.5000, pr_auc=0.8400, brier=0.1353, accuracy_at_0.500=0.8400, balanced_accuracy_at_0.500=0.5000, positive_rate=0.8400 |
| synthetic-v2-pilot-signal-v3 | 20261228 | potential_R12 | linear | 8400 | 900 | threshold=0.750, calibration balanced accuracy=0.7881; roc_auc=0.8110, pr_auc=0.9457, brier=0.1034, accuracy_at_0.750=0.8144, balanced_accuracy_at_0.750=0.7659, positive_rate=0.8400 |
| synthetic-v2-pilot-signal-v3 | 20261228 | potential_R12 | tabular | 8400 | 900 | threshold=0.740, calibration balanced accuracy=0.7929; roc_auc=0.8232, pr_auc=0.9475, brier=0.0933, accuracy_at_0.740=0.8289, balanced_accuracy_at_0.740=0.7464, positive_rate=0.8400 |
| synthetic-v2-pilot-signal-v3 | 20261228 | potential_A | dummy | 8400 | 900 | roc_auc=0.5000, pr_auc=0.8267, brier=0.1436, accuracy_at_0.500=0.8267, balanced_accuracy_at_0.500=0.5000, positive_rate=0.8267 |
| synthetic-v2-pilot-signal-v3 | 20261228 | potential_A | linear | 8400 | 900 | threshold=0.775, calibration balanced accuracy=0.7976; roc_auc=0.8530, pr_auc=0.9562, brier=0.0984, accuracy_at_0.775=0.8189, balanced_accuracy_at_0.775=0.7739, positive_rate=0.8267 |
| synthetic-v2-pilot-signal-v3 | 20261228 | potential_A | tabular | 8400 | 900 | threshold=0.795, calibration balanced accuracy=0.8058; roc_auc=0.8553, pr_auc=0.9563, brier=0.0970, accuracy_at_0.795=0.8011, balanced_accuracy_at_0.795=0.7657, positive_rate=0.8267 |
| synthetic-v2-pilot-signal-v3 | 20261228 | potential_V | dummy | 8400 | 900 | mae=0.1335, r2=-0.0363, within_0_10=0.5611 |
| synthetic-v2-pilot-signal-v3 | 20261228 | potential_V | linear | 8400 | 900 | mae=0.1026, r2=0.3283, within_0_10=0.6744 |
| synthetic-v2-pilot-signal-v3 | 20261228 | potential_V | tabular | 8400 | 900 | mae=0.0901, r2=0.4246, within_0_10=0.7389 |
| synthetic-v2-pilot-signal-v3 | 20261228 | potential_Q | dummy | 8400 | 900 | mae=0.1710, r2=-0.3180, within_0_10=0.6544 |
| synthetic-v2-pilot-signal-v3 | 20261228 | potential_Q | linear | 8400 | 900 | mae=0.1598, r2=0.4778, within_0_10=0.3256 |
| synthetic-v2-pilot-signal-v3 | 20261228 | potential_Q | tabular | 8400 | 900 | mae=0.0866, r2=0.7755, within_0_10=0.7178 |
| synthetic-v2-pilot-retention-0.55 | 20261214 | potential_Q | dummy | 8400 | 900 | mae=0.1842, r2=-0.1493 |
| synthetic-v2-pilot-retention-0.55 | 20261214 | potential_Q | linear | 8400 | 900 | mae=0.1567, r2=0.2872 |
| synthetic-v2-pilot-retention-0.55 | 20261214 | potential_Q | tabular | 8400 | 900 | mae=0.1422, r2=0.4195 |
| synthetic-v2-pilot-retention-0.55 | 20261214 | potential_A | dummy | 8400 | 900 | brier=0.1212, positive_rate=0.8589, pr_auc=0.8589, roc_auc=0.5000 |
| synthetic-v2-pilot-retention-0.55 | 20261214 | potential_A | linear | 8400 | 900 | brier=0.1179, positive_rate=0.8589, pr_auc=0.9172, roc_auc=0.6626 |
| synthetic-v2-pilot-retention-0.55 | 20261214 | potential_A | tabular | 8400 | 900 | brier=0.1116, positive_rate=0.8589, pr_auc=0.9264, roc_auc=0.6922 |
| synthetic-v2-pilot-retention-0.55 | 20261214 | potential_R12 | dummy | 8400 | 900 | brier=0.1751, positive_rate=0.7744, pr_auc=0.7744, roc_auc=0.5000 |
| synthetic-v2-pilot-retention-0.55 | 20261214 | potential_R12 | linear | 8400 | 900 | brier=0.1729, positive_rate=0.7744, pr_auc=0.8195, roc_auc=0.5785 |
| synthetic-v2-pilot-retention-0.55 | 20261214 | potential_R12 | tabular | 8400 | 900 | brier=0.1734, positive_rate=0.7744, pr_auc=0.8160, roc_auc=0.5813 |
| synthetic-v2-pilot-retention-0.55 | 20261215 | potential_Q | dummy | 8400 | 900 | mae=0.1733, r2=-0.1038 |
| synthetic-v2-pilot-retention-0.55 | 20261215 | potential_Q | linear | 8400 | 900 | mae=0.1412, r2=0.3509 |
| synthetic-v2-pilot-retention-0.55 | 20261215 | potential_Q | tabular | 8400 | 900 | mae=0.1276, r2=0.4784 |
| synthetic-v2-pilot-retention-0.55 | 20261215 | potential_A | dummy | 8400 | 900 | brier=0.1329, positive_rate=0.8422, pr_auc=0.8422, roc_auc=0.5000 |
| synthetic-v2-pilot-retention-0.55 | 20261215 | potential_A | linear | 8400 | 900 | brier=0.1269, positive_rate=0.8422, pr_auc=0.9035, roc_auc=0.6684 |
| synthetic-v2-pilot-retention-0.55 | 20261215 | potential_A | tabular | 8400 | 900 | brier=0.1251, positive_rate=0.8422, pr_auc=0.8982, roc_auc=0.6702 |
| synthetic-v2-pilot-retention-0.55 | 20261215 | potential_R12 | dummy | 8400 | 900 | brier=0.1574, positive_rate=0.8044, pr_auc=0.8044, roc_auc=0.5000 |
| synthetic-v2-pilot-retention-0.55 | 20261215 | potential_R12 | linear | 8400 | 900 | brier=0.1546, positive_rate=0.8044, pr_auc=0.8329, roc_auc=0.5855 |
| synthetic-v2-pilot-retention-0.55 | 20261215 | potential_R12 | tabular | 8400 | 900 | brier=0.1557, positive_rate=0.8044, pr_auc=0.8448, roc_auc=0.5957 |
| synthetic-v2-pilot-retention-0.55 | 20261216 | potential_Q | dummy | 8400 | 900 | mae=0.1687, r2=-0.1029 |
| synthetic-v2-pilot-retention-0.55 | 20261216 | potential_Q | linear | 8400 | 900 | mae=0.1451, r2=0.3016 |
| synthetic-v2-pilot-retention-0.55 | 20261216 | potential_Q | tabular | 8400 | 900 | mae=0.1334, r2=0.4092 |
| synthetic-v2-pilot-retention-0.55 | 20261216 | potential_A | dummy | 8400 | 900 | brier=0.1165, positive_rate=0.8656, pr_auc=0.8656, roc_auc=0.5000 |
| synthetic-v2-pilot-retention-0.55 | 20261216 | potential_A | linear | 8400 | 900 | brier=0.1104, positive_rate=0.8656, pr_auc=0.9285, roc_auc=0.6847 |
| synthetic-v2-pilot-retention-0.55 | 20261216 | potential_A | tabular | 8400 | 900 | brier=0.1111, positive_rate=0.8656, pr_auc=0.9240, roc_auc=0.6873 |
| synthetic-v2-pilot-retention-0.55 | 20261216 | potential_R12 | dummy | 8400 | 900 | brier=0.1504, positive_rate=0.8167, pr_auc=0.8167, roc_auc=0.5000 |
| synthetic-v2-pilot-retention-0.55 | 20261216 | potential_R12 | linear | 8400 | 900 | brier=0.1484, positive_rate=0.8167, pr_auc=0.8592, roc_auc=0.6010 |
| synthetic-v2-pilot-retention-0.55 | 20261216 | potential_R12 | tabular | 8400 | 900 | brier=0.1502, positive_rate=0.8167, pr_auc=0.8662, roc_auc=0.6182 |
| synthetic-v1-reference | 20261226 | potential_P | dummy | 8400 | 900 | mae=0.2048, r2=-0.0000, within_0_10=0.3044 |
| synthetic-v1-reference | 20261226 | potential_P | linear | 8400 | 900 | mae=0.1956, r2=0.0719, within_0_10=0.3056 |
| synthetic-v1-reference | 20261226 | potential_P | tabular | 8400 | 900 | mae=0.1941, r2=0.0825, within_0_10=0.3244 |
| synthetic-v1-reference | 20261226 | potential_R12 | dummy | 8400 | 900 | roc_auc=0.5000, pr_auc=0.7522, brier=0.1864, accuracy_at_0.500=0.7522, balanced_accuracy_at_0.500=0.5000, positive_rate=0.7522 |
| synthetic-v1-reference | 20261226 | potential_R12 | linear | 8400 | 900 | threshold=0.760, calibration balanced accuracy=0.5172; roc_auc=0.5140, pr_auc=0.7624, brier=0.1863, accuracy_at_0.760=0.3978, balanced_accuracy_at_0.760=0.5020, positive_rate=0.7522 |
| synthetic-v1-reference | 20261226 | potential_R12 | tabular | 8400 | 900 | threshold=0.755, calibration balanced accuracy=0.5090; roc_auc=0.5335, pr_auc=0.7799, brier=0.1865, accuracy_at_0.755=0.5000, balanced_accuracy_at_0.755=0.5143, positive_rate=0.7522 |
| synthetic-v1-reference | 20261226 | potential_A | dummy | 8400 | 900 | roc_auc=0.5000, pr_auc=0.7900, brier=0.1659, accuracy_at_0.500=0.7900, balanced_accuracy_at_0.500=0.5000, positive_rate=0.7900 |
| synthetic-v1-reference | 20261226 | potential_A | linear | 8400 | 900 | threshold=0.795, calibration balanced accuracy=0.5471; roc_auc=0.5974, pr_auc=0.8455, brier=0.1630, accuracy_at_0.795=0.4900, balanced_accuracy_at_0.795=0.5568, positive_rate=0.7900 |
| synthetic-v1-reference | 20261226 | potential_A | tabular | 8400 | 900 | threshold=0.815, calibration balanced accuracy=0.5486; roc_auc=0.5959, pr_auc=0.8403, brier=0.1636, accuracy_at_0.815=0.4489, balanced_accuracy_at_0.815=0.5657, positive_rate=0.7900 |
| synthetic-v1-reference | 20261226 | potential_V | dummy | 8400 | 900 | mae=0.2322, r2=-0.0109, within_0_10=0.2511 |
| synthetic-v1-reference | 20261226 | potential_V | linear | 8400 | 900 | mae=0.2191, r2=0.0856, within_0_10=0.2733 |
| synthetic-v1-reference | 20261226 | potential_V | tabular | 8400 | 900 | mae=0.2198, r2=0.0775, within_0_10=0.2800 |
| synthetic-v1-reference | 20261226 | potential_Q | dummy | 8400 | 900 | mae=0.1690, r2=-0.0246, within_0_10=0.3433 |
| synthetic-v1-reference | 20261226 | potential_Q | linear | 8400 | 900 | mae=0.1685, r2=0.0371, within_0_10=0.3267 |
| synthetic-v1-reference | 20261226 | potential_Q | tabular | 8400 | 900 | mae=0.1680, r2=0.0456, within_0_10=0.3333 |

Per-role validation metrics are recorded in `pilot-v2.json` by vacancy family. The compared inputs are match-stage skill, experience and qualification evidence plus candidate/vacancy role family and seniority. Latent fit and future outcomes are excluded from predictors. The v1 reference uses a fixed-size sample of its original train and validation-selection cohorts for a like-sized comparison.

Observed post-hire outcome counts by partition and pilot seed are in `pilot-v2.json`; v2 uses a four-year synthetic recruitment window so more outcomes have enough follow-up, while outcomes still missing or censored at the cutoff remain unknown.
