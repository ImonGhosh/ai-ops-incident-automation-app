import type { ISODateTime } from './common'

export type LokiDetectionMode = 'query_only' | 'query_plus_heuristics' | string

export type LokiIncidentDetectionRequest = {
  log_connection_id: string
  repository_connection_id?: string | null
  query: string
  start: ISODateTime
  end: ISODateTime
  limit?: number | null
  detection_mode?: LokiDetectionMode
}

export type LokiIncidentDetectionResponse = {
  created_incident_ids: string[]
  updated_incident_ids: string[]
  analysis_job_ids: string[]
  matched_log_count: number
  fingerprint_count: number
}
