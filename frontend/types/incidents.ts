import type { IncidentAnalysisOutput } from './analysis'
import type { ISODateTime } from './common'
import type { IncidentDeliveryStateResponse } from './deliveries'

export type IncidentStatus =
  | 'new'
  | 'queued'
  | 'analyzing'
  | 'analysis_completed'
  | 'notified'
  | 'failed'
  | string

export type ManualIncidentTriggerRequest = {
  title: string
  service_name: string
  environment?: string
  severity?: string
  repository_connection_id?: string | null
  log_connection_id?: string | null
  summary?: string | null
}

export type IncidentResponse = {
  id: string
  title: string
  service_name: string
  environment: string
  severity: string
  status: IncidentStatus
  fingerprint?: string | null
  source_log_connection_id?: string | null
  repository_connection_id?: string | null
  first_seen_at?: ISODateTime | null
  last_seen_at?: ISODateTime | null
  occurrence_count: number
  summary?: string | null
  delivery_state?: IncidentDeliveryStateResponse | null
  resolved_at?: ISODateTime | null
  created_at: ISODateTime
  updated_at: ISODateTime
}

export type ManualIncidentTriggerResponse = {
  incident_id: string
  analysis_job_id: string
  status: string
}

export type IncidentAnalysisTriggerResponse = {
  incident_id: string
  job_id: string
  agent_run_id: string
  delivery_job_id?: string | null
  status: string
  analysis_path: string
  tool_calls: string[]
  analysis: IncidentAnalysisOutput
}
