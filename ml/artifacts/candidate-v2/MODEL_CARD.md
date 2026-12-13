# PRISM AI model candidate-v2

The model estimates synthetic potential recruitment outcomes by confirmed checkpoint.
The hiring decision remains with the recruiter.
Performance on actual applicants has not been established.

- Training release — synthetic-v1
- Feature schema — stage_features_v1
- Training comparison — fresh-v1
- Final evaluation — synthetic held-out test
- Context — supported engineering and technical roles with professional evidence
- Explanation — local grouped Shapley values relative to a neutral reference

| Stage | Seed | Q MAE | Q range coverage | A Brier | R12 Brier |
| --- | ---: | ---: | ---: | ---: | ---: |
| assessment | 20261030 | 0.1499 | 89.8% | 0.1477 | 0.1817 |
| interview | 20261030 | 0.1428 | 89.7% | 0.1339 | 0.1782 |
| match | 20261030 | 0.1659 | 90.2% | 0.1580 | 0.1876 |
| offer | 20261030 | 0.1429 | 89.9% | 0.1252 | 0.1685 |
| screening | 20261030 | 0.1659 | 90.3% | 0.1578 | 0.1880 |
