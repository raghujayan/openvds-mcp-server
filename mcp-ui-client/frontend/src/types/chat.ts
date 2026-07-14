/**
 * TypeScript types for chat functionality
 */

export type MessageRole = 'user' | 'assistant';

export type ContentType = 'text' | 'image' | 'tool_use' | 'tool_result';

export interface TextContent {
  type: 'text';
  text: string;
}

export interface ImageContent {
  type: 'image';
  source: {
    type: 'base64';
    media_type: string;
    data: string;
  };
}

export interface ToolUseContent {
  type: 'tool_use';
  id: string;
  name: string;
  input: Record<string, any>;
}

export interface ToolResultContent {
  type: 'tool_result';
  tool_use_id: string;
  content: string | Array<Record<string, any>>;
  is_error?: boolean;
}

export type ContentBlock = TextContent | ImageContent | ToolUseContent | ToolResultContent;

export interface ValidationRuleOutcome {
  rule_id: string;
  passed: boolean;
  message: string;
  tier: 'CRITICAL' | 'WARNING' | 'PASS' | string;
  source?: string;
  source_url?: string | null;
}

export interface MessageValidation {
  rules: ValidationRuleOutcome[];
  belief?: number;
  plausibility?: number;
  remediation_count?: number;
  overall_tier?: string;
}

export interface Message {
  id: string;
  role: MessageRole;
  content: ContentBlock[];
  timestamp: Date;
  model?: string;
  usage?: {
    input_tokens: number;
    output_tokens: number;
    time_taken?: number;
  };
  validation?: MessageValidation;
}

export interface ChatMessage {
  role: MessageRole;
  content: string | ContentBlock[];
}

export interface ChatRequest {
  messages: ChatMessage[];
  stream?: boolean;
  use_tools?: boolean;
  system?: string;
  conversation_id?: string;
}

export interface StreamEvent {
  event: string;
  data: any;
}

export interface ClaudeEvent {
  type: 'message_start' | 'content_block_start' | 'content_block_delta' | 'content_block_stop' | 'message_delta' | 'message_stop';
  [key: string]: any;
}

export interface ToolCall {
  id: string;
  name: string;
  input: Record<string, any>;
}

export interface ToolResult {
  id: string;
  success: boolean;
  preview?: string;
  error?: string;
}

// ---------------------------------------------------------------------------
// VERITY Lineage types
// ---------------------------------------------------------------------------

export interface MassDiagnostics {
  template: string;
  inputs: Record<string, any>;
  steps: string[];
  result: string;
}

export interface LineageNode {
  id: string;
  template_id: string;
  name: string;
  parent_ids: string[];
  belief: number;
  plausibility: number;
  conflict_k: number;
  evidence_group: string;
  status: string;
  session_id: string;
  diagnostics?: MassDiagnostics | null;
  extracted_stats?: Record<string, any> | null;
  plain_name?: string;
  category?: string;
  compute_tier?: string;
}

export interface LineageEdge {
  parent_id: string;
  child_id: string;
}

export interface ConflictBadge {
  level: 'green' | 'yellow' | 'red';
  label: string;
  detail?: string | null;
}

export interface DisbeliefIndicator {
  visible: boolean;
  label: string;
}

export interface Recommendation {
  action: string;
  reason: string;
  impact: 'high' | 'moderate' | 'low';
  expected_boost: number;
}

export interface RemediationIndicator {
  visible: boolean;
  label: string;
}

export interface LineageSummary {
  node_count: number;
  edge_count?: number;
  belief?: number;
  plausibility?: number;
  conflict_k?: number;
  ignorance?: number;
  hops?: number;
  remediation_count?: number;
  conflict_badge?: ConflictBadge;
  disbelief?: DisbeliefIndicator;
  recommendations?: Recommendation[];
  remediation?: RemediationIndicator;
}

export interface LineageData {
  session_id: string;
  nodes: LineageNode[];
  edges: LineageEdge[];
  summary: LineageSummary;
}

// ---------------------------------------------------------------------------
// VERITY Threshold Settings types
// ---------------------------------------------------------------------------

export interface SeismicExtractionThresholds {
  dynamic_range_excellent_db: number;
  dynamic_range_good_db: number;
  dynamic_range_fair_db: number;
  belief_cap: number;
}

export interface AmplitudeAnalysisThresholds {
  sigma_strong: number;
  sigma_notable: number;
  sigma_marginal: number;
}

export interface SNRThresholds {
  excellent_db: number;
  good_db: number;
  marginal_db: number;
}

export interface LateralContinuityThresholds {
  ratio_strong: number;
  correlation_strong: number;
}

export interface CoherenceThresholds {
  drop_strong: number;
  trace_count_min: number;
  drop_moderate: number;
}

export interface WellLogThresholds {
  null_ratio_acceptable: number;
  correlation_strong: number;
  correlation_moderate: number;
  confirming_curves_strong: number;
  confirming_curves_moderate: number;
}

export interface InterpretationThresholds {
  base_cap: number;
  remediation_penalty: number;
}

export interface ChainDecayConfig {
  alpha: number;
}

export interface IndependenceConfig {
  within_group: Record<string, number>;
  cross_group: Record<string, number>;
  default_cross_discount: number;
}

export interface ThresholdConfig {
  seismic_extraction: SeismicExtractionThresholds;
  amplitude_analysis: AmplitudeAnalysisThresholds;
  snr: SNRThresholds;
  lateral_continuity: LateralContinuityThresholds;
  coherence: CoherenceThresholds;
  well_log: WellLogThresholds;
  interpretation: InterpretationThresholds;
  chain_decay: ChainDecayConfig;
  independence: IndependenceConfig;
}

export interface ThresholdSettingsResponse {
  thresholds: ThresholdConfig;
  defaults: ThresholdConfig;
}

// ---------------------------------------------------------------------------
// OSDU Activity Sync types
// ---------------------------------------------------------------------------

export interface OSDUActivityNode {
  verity_id: string;
  osdu_record_id: string | null;
  sync_status: 'synced' | 'pending' | 'failed' | 'disabled';
  sync_error?: string | null;
  name: string;
  template_id: string;
  osdu_url: string | null;
  parent_osdu_ids: string[];
  verity_extension: Record<string, any>;
  // Provenance dimensions
  category?: 'operator' | 'tool_evidence' | 'ai_validation' | 'scoring';
  description?: string;
  actor?: string;
  operator?: string;
  model_name?: string;
  trigger_query?: string | null;
  input_refs?: Array<{ ref_type: string; uri: string; parameters: Record<string, any> }>;
  output_refs?: Array<{ ref_type: string; uri: string; parameters: Record<string, any> }>;
  compute_tier?: string;
  evidence_group?: string;
  timestamp?: string | null;
  validation_rules?: Array<{ rule_id: string; passed: boolean; message: string; tier: string }>;
  extracted_stats?: Record<string, any> | null;
}

export interface OSDUActivityData {
  sync_enabled: boolean;
  osdu_base_url: string;
  nodes: OSDUActivityNode[];
}

// ---------------------------------------------------------------------------
// Conversation types
// ---------------------------------------------------------------------------

export interface ConversationSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  status: 'active' | 'archived';
  message_count: number;
  verity_node_count: number;
  last_message_preview?: string;
  final_belief?: number | null;
}

export interface ConversationDetail extends ConversationSummary {
  messages: Array<{
    id: string;
    role: MessageRole;
    content: ContentBlock[];
    model?: string;
    created_at: string;
  }>;
}

export interface ConversationListResponse {
  conversations: ConversationSummary[];
  total: number;
}
