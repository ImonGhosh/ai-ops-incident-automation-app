import type { ISODateTime, JsonObject } from './common'

export type JobStatus = 'queued' | 'running' | 'completed' | 'failed' | 'cancelled'
export type JobType = 'repo_sync' | 'incident_analysis' | 'incident_delivery' | string
export type ResourceType = 'repository_connection' | 'incident' | string

export type JobResponse = {
  id: string
  job_type: JobType
  status: JobStatus | string
  resource_type?: ResourceType | null
  resource_id?: string | null
  sqs_message_id?: string | null
  payload_json?: string | null
  error_message?: string | null
  created_at: ISODateTime
  started_at?: ISODateTime | null
  completed_at?: ISODateTime | null
  updated_at: ISODateTime
}

export type JobCreateInternal = {
  job_type: string
  resource_type?: string | null
  resource_id?: string | null
  payload?: JsonObject | null
}

export type RepoSyncJobResponse = {
  job_id: string
  status: string
  repository_connection_id: string
  sqs_message_id?: string | null
}
