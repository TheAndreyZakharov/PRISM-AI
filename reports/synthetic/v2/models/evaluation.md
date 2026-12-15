# Synthetic v2 model evaluation

## Outcome

The frozen v2 candidate **passed** the configured final release gates on its held-out test fold. The report contains no gate failures: `[]`.

The final test fold was opened after model selection and calibration. The cross-version comparison below is descriptive: v1 and v2 have distinct synthetic releases, generation assumptions, and test cohorts.

## v1 to v2 test comparison

Values are unweighted means of the five stage-specific metrics. Percentage reduction is `(v1 − v2) / v1`; positive values mean lower error in v2. These are not real-world accuracy estimates.

| Target | Metric | v1 mean | v2 mean | Error reduction |
| --- | --- | ---: | ---: | ---: |
| P | mae | 0.1651 | 0.0427 | 74.1% |
| R12 | brier | 0.1808 | 0.0947 | 47.6% |
| A | brier | 0.1445 | 0.0936 | 35.2% |
| V | mae | 0.2171 | 0.0886 | 59.2% |
| Q | mae | 0.1535 | 0.0835 | 45.6% |

For ranking quality, mean ROC-AUC increased from 0.563 to 0.823 for R12 (+26.0 percentage points), and from 0.622 to 0.841 for A (+21.9 percentage points).

## v2 stage metrics and paired baseline intervals

The tables below show test metrics for all stages. For each target, the reported 95% paired bootstrap interval is the improvement over the linear baseline (baseline error minus model error for MAE/Brier; positive is better).

| Stage | n | P MAE | V MAE | Q MAE | R12 Brier | R12 AUC | A Brier | A AUC |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| match | 59,956 | 0.0443 | 0.0900 | 0.0862 | 0.0993 | 0.847 | 0.1000 | 0.857 |
| screening | 58,638 | 0.0428 | 0.0930 | 0.0859 | 0.0989 | 0.848 | 0.1002 | 0.857 |
| assessment | 14,477 | 0.0435 | 0.0898 | 0.0849 | 0.0959 | 0.837 | 0.0964 | 0.846 |
| interview | 13,286 | 0.0406 | 0.0884 | 0.0819 | 0.0916 | 0.800 | 0.0882 | 0.823 |
| offer | 5,283 | 0.0424 | 0.0818 | 0.0786 | 0.0878 | 0.783 | 0.0833 | 0.821 |

### Linear-baseline paired bootstrap, 95% intervals

Each cell is `improvement [lower, upper]`; a wholly positive interval favors the candidate. The intervals compare predictions on the same test applications within each stage.

| Stage | P MAE | V MAE | Q MAE | R12 Brier | A Brier |
| --- | --- | --- | --- | --- | --- |
| match | 0.0993 [0.0983, 0.1004] | 0.0071 [0.0066, 0.0076] | 0.0058 [0.0052, 0.0063] | 0.0124 [0.0120, 0.0128] | 0.0553 [0.0545, 0.0561] |
| screening | 0.1007 [0.0997, 0.1018] | 0.0072 [0.0067, 0.0078] | 0.0058 [0.0052, 0.0064] | 0.0095 [0.0090, 0.0099] | 0.0555 [0.0546, 0.0564] |
| assessment | 0.0878 [0.0859, 0.0897] | 0.0049 [0.0041, 0.0057] | 0.0036 [0.0028, 0.0045] | 0.0091 [0.0083, 0.0099] | 0.0464 [0.0448, 0.0478] |
| interview | 0.0761 [0.0743, 0.0781] | 0.0040 [0.0031, 0.0048] | 0.0038 [0.0030, 0.0046] | 0.0039 [0.0032, 0.0045] | 0.0375 [0.0360, 0.0390] |
| offer | 0.0670 [0.0640, 0.0699] | 0.0033 [0.0021, 0.0046] | 0.0037 [0.0024, 0.0051] | 0.0048 [0.0038, 0.0059] | 0.0326 [0.0305, 0.0348] |

### Q MAE by role family

| Role family | match | screening | assessment | interview | offer |
| --- | ---: | ---: | ---: | ---: | ---: |
| equipment_selection | 0.0869 | 0.0867 | 0.0850 | 0.0815 | 0.0793 |
| installation | 0.0822 | 0.0830 | 0.0817 | 0.0759 | 0.0706 |
| service_commissioning | 0.0871 | 0.0871 | 0.0840 | 0.0797 | 0.0813 |
| system_design | 0.0875 | 0.0865 | 0.0909 | 0.0848 | 0.0805 |
| technical_procurement | 0.0873 | 0.0865 | 0.0850 | 0.0844 | 0.0771 |
| technical_sales | 0.0858 | 0.0857 | 0.0836 | 0.0838 | 0.0823 |

## Calibration and threshold selection

A and R12 calibration parameters and working cutoffs were fitted from `validation_calibration` only. Each stage/target cutoff maximizes balanced accuracy; ties choose the threshold closest to 0.50, then the lower threshold. The test fold did not affect cutoff selection.

| Stage | R12 cutoff | R12 test accuracy | R12 balanced accuracy | A cutoff | A test accuracy | A balanced accuracy |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| match | 0.7843 | 0.801 | 0.772 | 0.8020 | 0.797 | 0.782 |
| screening | 0.8066 | 0.797 | 0.774 | 0.8212 | 0.795 | 0.782 |
| assessment | 0.8445 | 0.782 | 0.769 | 0.8419 | 0.784 | 0.774 |
| interview | 0.8699 | 0.764 | 0.737 | 0.8424 | 0.803 | 0.750 |
| offer | 0.8798 | 0.742 | 0.722 | 0.8791 | 0.774 | 0.752 |

Accuracy is affected by the high positive prevalence in this synthetic release; balanced accuracy, sensitivity, specificity and probability metrics should be read together. The frozen test metrics also include the default 0.50 diagnostic cutoff in `final-evaluation.json`.

## Fairness diagnostic and release gate

Counterfactual age-line audit: 1,200 paired profiles, 402 unique projected profiles, and 0 professional-text projection differences. Stage gates: assessment pass, interview pass, match pass, offer pass, screening pass. This controlled synthetic audit does not establish fairness on real applicants or for untested attributes.

## Limitations

- Both versions are synthetic; these metrics do not establish real-world hiring accuracy.
- The v1 and v2 test folds are separate generated cohorts with different sizes and label-generation settings; cross-version percentages are descriptive, not paired significance tests.
- The cross-version summary uses the unweighted mean of the five stage metrics so each recruitment checkpoint has equal influence.
- The sealed v2 test was used only after the candidate and calibration were frozen; no model or threshold was tuned against it.

## Reproducibility artifacts

- Frozen D3 run: `.local/d3/training-runs/synthetic-v2-full/` (local, ignored by Git).
- Calibrated D4 candidate: `.local/d4/synthetic-v2-candidate/` (local, ignored by Git).
- Export and one-time final test evaluation: `.local/d5/synthetic-v2-candidate/` (local, ignored by Git).
- This report, aggregate metrics, notebook and vector figures are reproducible summaries; no direct identifiers are included.
