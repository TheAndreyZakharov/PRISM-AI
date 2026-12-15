# PRISM AI model synthetic-v2-20261215

The model estimates synthetic potential recruitment outcomes by confirmed checkpoint.
The hiring decision remains with the recruiter.
Performance on actual applicants has not been established.

- Training release — synthetic-v2
- Feature schema — stage_features_v1
- Training comparison — synthetic-v2-full
- Final evaluation — synthetic held-out test
- Context — supported engineering and technical roles with professional evidence
- Explanation — local grouped Shapley values relative to a neutral reference

| Stage | Seed | Q MAE | Q range coverage | A Brier | R12 Brier |
| --- | ---: | ---: | ---: | ---: | ---: |
| assessment | 20261031 | 0.0849 | 90.6% | 0.0964 | 0.0959 |
| interview | 20261102 | 0.0819 | 89.7% | 0.0882 | 0.0916 |
| match | 20261030 | 0.0862 | 90.2% | 0.1000 | 0.0993 |
| offer | 20261031 | 0.0786 | 89.7% | 0.0833 | 0.0878 |
| screening | 20261101 | 0.0859 | 90.4% | 0.1002 | 0.0989 |
