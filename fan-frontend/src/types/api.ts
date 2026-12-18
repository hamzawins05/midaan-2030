export interface TeamSummary {
  id: number;
  code: string;
  name: string;
  data_origin: string;
}

export interface StadiumSummary {
  id: number;
  name: string;
  city: string;
  reported_net_capacity: number;
  data_origin: string;
  is_demo_data?: boolean;
  capacity_disclaimer?: string;
}

export interface StadiumListResponse {
  items: StadiumSummary[];
  total: number;
  limit: number;
  offset: number;
  is_demo_data?: boolean;
}

export interface MatchSummary {
  id: number;
  match_code: string;
  stage: string;
  kickoff_at: string;
  is_high_demand_demo: boolean;
  data_origin: string;
  is_demo_data?: boolean;
  demo_notice?: string;
  stadium: StadiumSummary;
  home_team: TeamSummary;
  away_team: TeamSummary;
}

export interface MatchListResponse {
  items: MatchSummary[];
  total: number;
  limit: number;
  offset: number;
  is_demo_data?: boolean;
}

export interface CategoryInventoryItem {
  category_id: number;
  category_code: string;
  demo_price_usd: string | number;
  currency: string;
  available_count: number;
  total_allocatable: number;
  data_origin: string;
}

export interface MatchInventoryResponse {
  match_id: number;
  match_code: string;
  data_origin: string;
  is_demo_data?: boolean;
  categories: CategoryInventoryItem[];
  data_distinction_note?: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: "bearer" | string;
  expires_in_minutes?: number;
}

export interface UserProfileResponse {
  id: number;
  email: string;
  role: string;
  is_active: boolean;
  created_at?: string;
  display_name?: string | null;
  nationality_code?: string | null;
  demo_data_notice?: string;
}

export interface HealthResponse {
  status: string;
}
