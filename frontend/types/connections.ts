import type { ISODateTime } from './common'
import type { LokiDetectionMode } from './incidentDetection'

export type GitHubConnectionCreate = {
  name: string
  owner: string
  repo: string
  default_branch?: string
}

export type GitHubConnectionResponse = {
  id: string
  name: string
  provider: string
  owner: string
  repo: string
  default_branch: string
  connection_status: string
  last_sync_job_id?: string | null
  created_at: ISODateTime
  updated_at: ISODateTime
}

export type LokiConnectionCreate = {
  name: string
  base_url: string
  default_query: string
  default_detection_mode?: LokiDetectionMode
  environment?: string
}

export type LokiConnectionDefaultsUpdate = {
  default_query: string
  default_detection_mode: LokiDetectionMode
}

export type LokiConnectionResponse = {
  id: string
  name: string
  provider: string
  base_url: string
  default_query: string
  default_detection_mode: LokiDetectionMode
  environment: string
  connection_status: string
  created_at: ISODateTime
  updated_at: ISODateTime
}
