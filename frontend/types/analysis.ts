import type { ISODateTime, JsonObject } from './common'

export type IncidentSeverity = 'low' | 'medium' | 'high' | 'critical'
export type AnalysisEvidenceType = 'log' | 'code' | 'config'

export type AgentRuntimeLimits = {
  max_log_records: number
  max_tool_calls: number
  max_search_results: number
  max_file_read_bytes: number
}

export type IncidentAnalysisIncidentContext = {
  id: string
  title: string
  service_name: string
  environment: string
  severity: string
  status: string
  fingerprint?: string | null
  first_seen_at?: ISODateTime | null
  last_seen_at?: ISODateTime | null
  occurrence_count: number
  summary?: string | null
}

export type SanitizedLogEvidenceRecord = {
  source: string
  timestamp?: ISODateTime | null
  severity_text?: string | null
  service?: string | null
  environment?: string | null
  message?: string | null
  body: string
  error_category?: string | null
  error_type?: string | null
  error_message?: string | null
  labels: Record<string, string>
  attributes: JsonObject
}

export type RepositorySnapshotContext = {
  id: string
  repository_connection_id: string
  commit_sha: string
  branch?: string | null
  snapshot_local_path?: string | null
}

export type RepositoryContext = {
  repository_connection_id: string
  provider: string
  owner: string
  repo: string
  default_branch: string
  snapshot: RepositorySnapshotContext
  config_files: string[]
  github_workflows: string[]
}

export type IncidentAnalysisInput = {
  incident: IncidentAnalysisIncidentContext
  logs: SanitizedLogEvidenceRecord[]
  repository?: RepositoryContext | null
  limits: AgentRuntimeLimits
}

export type AnalysisEvidenceItem = {
  type: AnalysisEvidenceType
  source: string
  detail: string
}

export type IncidentAnalysisOutput = {
  incident_id: string
  summary: string
  severity: IncidentSeverity
  confidence: number
  suspected_root_cause: string
  evidence: AnalysisEvidenceItem[]
  recommended_actions: string[]
  slack_message: string
  ticket_title: string
  ticket_body: string
}
