export type Dataset = "demo" | "live";
export type Direction = "bullish" | "bearish" | "neutral";
export type Exchange = "HKEX" | "KRX";
export type Range = "24h" | "3d" | "7d" | "10d";

export interface Meta {
  dataset: Dataset;
  is_sample_data: boolean;
  generated_at: string;
  disclaimer: string;
}

export interface Envelope<T> {
  meta: Meta;
  data: T;
}

export interface Paged<T> extends Envelope<T[]> {
  page: number;
  page_size: number;
  total: number;
}

export interface TestMetrics {
  mae: number;
  rmse: number;
  mape: number;
  directional_accuracy: number | null;
  directional_n: number;
  n: number;
  mae_skill_vs_baseline: number | null;
}

export interface Forecast {
  model: string;
  as_of_date: string;
  target_date: string;
  base_close: number;
  predicted_close: number;
  predicted_return: number;
  direction: Direction;
  confidence: number | null;
  created_at: string;
  test_metrics: TestMetrics;
  beats_baseline: boolean;
}

export interface AssetSnapshot {
  ticker: string;
  name: string;
  name_local: string;
  exchange: Exchange;
  currency: string;
  sector: string;
  price: number | null;
  price_date: string | null;
  change_pct: number | null;
  mentions: number;
  news_count: number;
  social_sentiment: number | null;
  engagement_weighted_sentiment: number | null;
  news_sentiment: number | null;
  overall_sentiment: number | null;
  bullish: number;
  bearish: number;
  neutral: number;
  direction: Direction | null;
  mention_change_pct: number | null;
  sentiment_momentum: number | null;
  divergence: number | null;
  prediction: Forecast | null;
}

export interface Overview {
  kpis: {
    assets_monitored: number;
    social_mentions: number;
    news_articles: number;
    overall_sentiment: number | null;
    overall_direction: Direction | null;
    bullish_posts: number;
    bearish_posts: number;
    bull_bear_ratio: number | null;
    model_directional_accuracy: number | null;
    model_mae_skill_vs_baseline: number | null;
    models_evaluated: number;
    last_ingestion_at: string | null;
  };
  sentiment_distribution: Record<"positive" | "negative" | "neutral", number>;
  sentiment_distribution_by_type: Record<string, Record<string, number>>;
  timeline: Array<Record<string, number | string | null> & { t: string }>;
  news_vs_social: { ticker: string; name: string; social: number | null; news: number | null }[];
  exchanges: (Omit<AssetSnapshot, "ticker"> & { exchange: Exchange })[];
  assets: AssetSnapshot[];
}

export interface Evidence {
  type: "social" | "news" | "unknown";
  id?: number;
  url?: string | null;
  platform?: string;
  author?: string | null;
  title?: string;
  posted_at?: string;
  doc_id: string;
  quote?: string | null;
}

export interface Signal {
  id: number;
  value: number | null;
  text: string | null;
  attributes: Record<string, number | string | null>;
  evidence: Evidence[];
  extractor: string;
  created_at: string;
}

export interface AssetDetail extends AssetSnapshot {
  local_code: string;
  timezone: string;
  close_time_utc: string;
  aliases: string[];
  extractor: string | null;
  signals: Partial<
    Record<
      | "direction"
      | "summary"
      | "support"
      | "resistance"
      | "position"
      | "bullish_argument"
      | "bearish_argument"
      | "key_event",
      Signal[]
    >
  >;
}

export interface SocialPost {
  id: number;
  ticker: string;
  asset_name: string;
  exchange: Exchange;
  source_platform: string;
  author: string | null;
  text: string;
  url: string | null;
  language: string | null;
  posted_at: string;
  likes: number;
  reposts: number;
  replies: number;
  views: number;
  follower_count: number | null;
  sentiment_label: string | null;
  sentiment_score: number | null;
  sentiment_model: string | null;
  engagement_weight: number | null;
}

export interface NewsArticle {
  id: number;
  ticker: string;
  asset_name: string;
  title: string;
  url: string;
  source_domain: string | null;
  author: string | null;
  published_at: string;
  excerpt: string | null;
  ai_summary: string | null;
  events: string[];
  sentiment_label: string | null;
  sentiment_score: number | null;
  sentiment_model: string | null;
}

export interface PredictionPoint {
  as_of_date: string;
  target_date: string;
  model: string;
  base_close: number;
  predicted_close: number;
  predicted_return: number;
  direction: Direction;
  confidence: number | null;
  created_at: string;
  actual_close: number | null;
  error: number | null;
  pct_error: number | null;
  direction_correct: boolean | null;
}

export interface ModelInfo {
  model: string;
  selected: boolean;
  metrics: { validation: TestMetrics; test: TestMetrics; sentiment_rows: number };
  params: Record<string, number>;
  feature_importance: Record<string, number>;
  notes: string | null;
  split: { train: [string, string]; validation: [string, string]; test: [string, string] };
  n_train: number;
  n_val: number;
  n_test: number;
  trained_at: string;
}

export interface AssetPredictions {
  selected_model: string;
  latest_forecast: PredictionPoint | null;
  forecasts_by_model: Record<string, { predicted_close: number; predicted_return: number; direction: Direction; confidence: number | null } | null>;
  forecast_history: PredictionPoint[];
  backtest: PredictionPoint[];
  models: ModelInfo[];
}

export interface PriceBar {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface Status {
  dataset: Dataset;
  integrations: { name: string; configured: boolean; status: string; detail: string }[];
  pipeline: { running: boolean; run_id: string | null; stage: string | null; started_at: string | null };
  freshness: {
    last_price_date: string;
    last_post_at: string | null;
    last_news_at: string | null;
    posts: number;
    articles: number;
  };
  last_run: {
    run_id: string;
    status: string;
    started_at: string;
    finished_at: string | null;
    message: string | null;
    results: Record<string, { status: string; message: string }> | null;
  } | null;
}
