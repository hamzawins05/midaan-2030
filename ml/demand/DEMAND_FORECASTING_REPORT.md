# MIDAAN 2030 — Phase 4 Ticket Demand Forecasting & Audit Report

## 1. Dataset & Target-Generation Process (`simulated_demo`)
- **Source file:** `ml/datasets/synthetic/demand_history_sim.csv` (`648` rows across `24` demo matches; **unmodified** during audit).
- **Target variable:** `simulated_ticket_demand`, computed as `max(0, round(capacity_share * stage_multiplier * popularity_proxy * (0.22 + 0.98 * exp(-days_before_match / 50)) * weekend_boost * normal_noise))`.
- **Leakage & Scientific Caveat:** `demo_match_id`, `team_home_demo`, `team_away_demo`, `is_demo`, and `data_origin` are excluded from model features. However, because the target comes from a synthetic formula on `simulated_demo` data, high `R²` reflects learnability of that simulation—not real 2030 ticketing demand or historical spectator attendance.

## 2. Split Methodology & Intended Prediction Scope
- **Grouping by `demo_match_id`:** Prevents rows from the same match from appearing across train and evaluation splits (`overlap_groups = 0` on split).
- **Intended scope:** Targets **unseen match demand** across match stages, cities, categories, and lead times rather than within-match time-series extrapolation.

## 3. Original vs. Audited GroupKFold Evaluation (`RandomForestRegressor`)
- **Prior reported test metrics:** MAE = `2366.0904`, RMSE = `3789.7821`, R² = `0.9047`.
- **Audited 6-fold `GroupKFold` out-of-fold metrics:** MAE = `2276.834`, RMSE = `4450.7437`, R² = `0.8916`.

### Fold-by-Fold `GroupKFold` Results
| Fold | Val Match Groups | Val Rows | MAE | RMSE | R² |
|---:|---:|---:|---:|---:|---:|
| 1 | 4 | 108 | 1996.976 | 3084.1231 | 0.947 |
| 2 | 4 | 108 | 1289.5334 | 1995.7014 | 0.976 |
| 3 | 4 | 108 | 1171.7167 | 1866.3864 | 0.9657 |
| 4 | 4 | 108 | 1269.5762 | 2226.6377 | 0.9532 |
| 5 | 4 | 108 | 1072.4156 | 1978.4619 | 0.9705 |
| 6 | 4 | 108 | 6860.786 | 9643.8815 | 0.734 |

## 4. Permutation Importance & Capacity vs. Potential Demand
| Feature | Mean RMSE Increase When Permuted |
|---|---:|
| `days_before_match` | 7967.8003 |
| `ticket_category` | 4996.1605 |
| `price_usd_demo` | 4432.3754 |
| `popularity_proxy` | 1908.1949 |
| `is_weekend` | 75.8156 |
| `host_city` | -0.0 |
| `reported_net_capacity` | -0.0 |
| `match_stage` | -0.0 |

- **Potential demand vs. capacity:** `simulated_ticket_demand` estimates potential demand, not remaining seat inventory (`14/648` out-of-fold predictions exceed `reported_net_capacity`, highlighting sell-out/oversubscription pressure).

## 5. Limitations & Pre-Integration Status
- Synthetic/simulated assumptions only; do not treat as official FIFA/2030 demand or live booking logs.
- FastAPI integration remains held until you review and approve the audit output.
## 6. Final Pre-Integration Audit Findings (`simulated_demo`)
- **Formula & Leakage:** `simulated_ticket_demand` is generated synthetically from `capacity_share`, `STAGE_MULTIPLIER`, `popularity_proxy`, `exp(-days_before_match / 50)`, `weekend_boost`, and multiplicative Gaussian noise (`sigma=0.07`). No target or post-booking columns are leaked, though `price_usd_demo` and `host_city`/`reported_net_capacity` are structurally coupled.
- **Preprocessing & Splits:** `Pipeline` preprocessing (`SimpleImputer`, `StandardScaler`, `OneHotEncoder`) is fitted strictly inside each `GroupKFold` training fold (`demo_match_id`), with zero group overlap across splits.
- **Fold 6 Variance & Feature Importance:** Overall OOF metrics (`MAE=2276.834`, `RMSE=4450.7437`, `R?=0.8916`) mask higher error in Fold 6 (`MAE=6860.786`, `RMSE=9643.8815`, `R?=0.734`) due to tree leaf saturation on unseen high-demand/large-capacity match combinations and small per-fold match count (`4` matches). Near-zero permutation importance on `host_city`, `reported_net_capacity`, or `match_stage` reflects collinear/redundant encoding with other features rather than zero conceptual relevance.
- **Integration Status:** Suitable only as a clearly labeled **demonstration (`simulated_demo`)** potential-demand estimator alongside separate `available_capacity` inventory?never as a real-world 2030 demand forecast.
