# MIDAAN 2030 — Phase 3 Fraud & Bot Detection Report

## 1. Dataset & Data Origin
- **Source file:** `ml\datasets\synthetic\fraud_transactions_50k.csv` (`data_origin: synthetic_demo`).
- **Important limitation:** Trained on synthetic data; performance does not represent real-world 2030 ticketing fraud.
- **Rows / Columns:** 50000 / 12 | **Exact duplicates:** 0 | **Duplicate tx_id:** 0
- **Target (`is_suspicious`) counts:** {'0': 45492, '1': 4508} | **Proportions:** {'0': 0.90984, '1': 0.09016}

## 2. Leakage Prevention & Split Strategy
- Excluded `['tx_id', 'data_origin']` from features; fit all preprocessing inside a `Pipeline` strictly on the training split.
- Stratified split (`seed=2030`): Train=35000, Val=7500, Test=7500.

## 3. Model Comparison (Test Set)
| Model | Precision | Recall | F1 | PR-AUC | ROC-AUC | Confusion Matrix (TN, FP, FN, TP) |
|---|---:|---:|---:|---:|---:|---|
| LogisticRegression | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | (6824, 0, 0, 676) |
| RandomForest | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | (6824, 0, 0, 676) |
| IsolationForest_AnomalyBaseline | 0.3008 | 1.0 | 0.4625 | 0.9931 | 0.9993 | (5253, 1571, 0, 676) |

## 4. Selected Best Model: `LogisticRegression`
- Selected by validation `PR-AUC` (and `F1`), avoiding accuracy-only selection under class imbalance.
- **Governance rule:** High-risk predictions recommend **"Flag for administrative review"** and never auto-ban accounts.

## 5. Explainability & Limitations
- **Method:** `model_feature_importance_fallback`
- **Key limitations:** Synthetic generation assumptions, potential behavioral drift in live traffic, and avoiding IP/device-only fraud verdicts.