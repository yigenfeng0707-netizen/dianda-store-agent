export type Mode = 'demo' | 'live' | 'unknown';
export type KnowledgeStatus = 'published' | 'draft' | 'archived';

export interface Store {
  id?: string;
  name?: string;
  store_name?: string;
  description?: string;
  address?: string;
  phone?: string;
  business_hours?: string;
  version?: number | string;
  knowledge_version?: number | string;
  published_version?: number | string;
  draft_version?: number | string;
  mode?: string;
  [key: string]: unknown;
}

export interface StoreSummary {
  id: string;
  name: string;
  description?: string;
  is_demo?: boolean;
  [key: string]: unknown;
}

export interface Knowledge {
  id: string | number;
  title: string;
  content: string;
  snippet?: string;
  category?: string;
  status?: KnowledgeStatus;
  version?: number;
  expires_at?: string | null;
  conflict_key?: string | null;
  updated_at?: string;
  created_at?: string;
  [key: string]: unknown;
}

export interface Citation {
  id: string | number;
  title: string;
  snippet: string;
}

export type ChatStatus = 'answered' | 'needs_human' | 'blocked' | 'error' | string;

export interface ChatResponse {
  answer: string;
  status: ChatStatus;
  citations: Citation[];
  needs_human: boolean;
  mode: Mode | string;
  session_id?: string;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  time: string;
  response?: ChatResponse;
  failed?: boolean;
}

export interface Conversation {
  id: string | number;
  session_id?: string;
  created_at?: string;
  updated_at?: string;
  message_count?: number;
  messages?: Array<{ role?: string; content?: string; message?: string; created_at?: string }>;
  title?: string;
  question?: string;
  answer?: string;
  answer_mode?: string;
  needs_human?: boolean;
  status?: string;
  [key: string]: unknown;
}

export interface Correction {
  id: string | number;
  conversation_id?: string | number;
  question?: string;
  original_answer?: string;
  correction?: string;
  corrected_answer?: string;
  status?: string;
  created_at?: string;
  [key: string]: unknown;
}

export interface Privacy {
  title?: string;
  is_demo?: boolean;
  data_stored?: string[];
  purpose?: string;
  retention?: string;
  deletion?: string;
  external_model?: { enabled?: boolean; description?: string; variables?: string[] };
  commitments?: string[];
  [key: string]: unknown;
}

export interface Brief {
  title?: string;
  period?: string;
  data_source?: string;
  disclaimer?: string;
  is_demo?: boolean;
  metrics?: Record<string, number | string>;
  top_questions?: Array<{ category?: string; count?: number }>;
  action_items?: string[];
  [key: string]: unknown;
}

export interface Health {
  status?: string;
  mode?: string;
  version?: string;
  [key: string]: unknown;
}

export interface KnowledgeHealth {
  score?: number;
  health_score?: number;
  total?: number;
  published?: number;
  draft?: number;
  expired?: number;
  expiring_soon?: number;
  missing_expiry?: number;
  conflicts?: number;
  conflict_count?: number;
  issues?: KnowledgeHealthIssue[];
  summary?: string;
  is_demo?: boolean;
  mode?: string;
  [key: string]: unknown;
}

export interface KnowledgeHealthIssue {
  id?: string | number;
  knowledge_id?: string | number;
  title?: string;
  type?: string;
  severity?: string;
  message?: string;
  conflict_key?: string | null;
}

export interface BusinessImportError {
  row?: number;
  line?: number;
  field?: string;
  message?: string;
  error?: string;
  [key: string]: unknown;
}

export interface BusinessImportResult {
  ok?: boolean;
  success?: boolean;
  imported?: number;
  imported_rows?: number;
  row_count?: number;
  rejected?: number;
  errors?: Array<string | BusinessImportError>;
  message?: string;
  is_demo?: boolean;
  [key: string]: unknown;
}

export interface BusinessInsight {
  answer?: string;
  summary?: string;
  status?: string;
  data_source?: string;
  is_demo?: boolean;
  mode?: string;
  citations?: Array<{ id?: string | number; title?: string; snippet?: string }>;
  metrics?: Record<string, number | string>;
  [key: string]: unknown;
}

export interface ImpactAssumptions {
  daily_questions: number;
  minutes_per_question: number;
  automation_rate: number;
  review_minutes: number;
  working_days: number;
}

export interface ImpactEstimate {
  monthly_questions?: number;
  automated_questions?: number;
  minutes_saved?: number;
  hours_saved?: number;
  assumptions?: ImpactAssumptions;
  is_demo?: boolean;
  disclaimer?: string;
  [key: string]: unknown;
}
