export interface AiStatusResponse {
  fraud_loaded: boolean;
  demand_loaded: boolean;
  fraud_model_version: string | null;
  demand_model_version: string | null;
  [key: string]: unknown;
}

export interface FraudPredictRequest {
  tx_count_1h: number;
  tx_count_24h: number;
  failed_payments_24h: number;
  avg_seconds_between_tx: number;
  account_age_days: number;
  ticket_qty: number;
  shared_signal_accounts: number;
  category_tier: string;
  is_high_demand_match: number;
}

export interface RiskIndicatorItem {
  feature: string;
  transformed_value: number;
  contribution: number;
  direction: "increases_risk" | "decreases_risk" | string;
}

export interface FraudPredictResponse {
  predicted_class: number;
  suspicious_probability: number;
  risk_category: "Low" | "Medium" | "High" | string;
  model_version: string;
  data_origin: string;
  human_review_recommendation: string;
  risk_indicators?: RiskIndicatorItem[];
}

export interface DemandForecastRequest {
  host_city: string;
  reported_net_capacity: number;
  match_stage: string;
  ticket_category: string;
  price_usd_demo: number;
  days_before_match: number;
  is_weekend: number;
  popularity_proxy: number;
}

export interface DemandForecastResponse {
  predicted_potential_demand: number;
  reported_stadium_capacity: number;
  capacity_pressure_ratio: number | null;
  estimated_unmet_demand: number | null;
  model_version: string;
  data_origin: string;
  synthetic_data_disclaimer: string;
  demand_type_note: string;
}
