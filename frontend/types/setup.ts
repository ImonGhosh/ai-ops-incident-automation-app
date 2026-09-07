import type { ISODateTime } from './common'
import type { TicketProvider } from './deliveries'
import type { LokiDetectionMode } from './incidentDetection'
import type { RuntimeStatusResponse } from './runtime'

export type SetupGitHubConnectionStatus = {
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

export type SetupLokiConnectionStatus = {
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

export type SetupJobStatus = {
  id: string
  job_type: string
  status: string
  resource_type?: string | null
  resource_id?: string | null
  error_message?: string | null
  created_at: ISODateTime
  started_at?: ISODateTime | null
  completed_at?: ISODateTime | null
  updated_at: ISODateTime
}

export type SetupRepositorySnapshotStatus = {
  id: string
  repository_connection_id: string
  branch?: string | null
  commit_sha?: string | null
  status: string
  job_id?: string | null
  completed_at?: ISODateTime | null
  error_message?: string | null
  created_at: ISODateTime
  updated_at: ISODateTime
}

export type SetupDeliveryStatus = {
  delivery_type: 'slack' | 'ticket'
  mode: string
  configured: boolean
  provider?: TicketProvider | 'slack' | null
  target?: string | null
}

export type SetupReadinessStatus = {
  backend_ready: boolean
  repository_configured: boolean
  loki_configured: boolean
  loki_credentials_configured: boolean
  repository_synced: boolean
  repository_snapshot_files_available: boolean
  detection_ready: boolean
  analysis_ready: boolean
  delivery_ready: boolean
  full_workflow_ready: boolean
}

export type SetupWorkerAutomationStatus = {
  execution_mode: 'terminal_driven' | 'cloud'
  ui_controls_workers: boolean
  required_workers: string[]
  automated_loki_detection_supported: boolean
}

export type SetupStatusResponse = {
  runtime: RuntimeStatusResponse
  github_connection_count: number
  loki_connection_count: number
  repository?: SetupGitHubConnectionStatus | null
  loki?: SetupLokiConnectionStatus | null
  latest_repo_sync_job?: SetupJobStatus | null
  latest_repository_snapshot?: SetupRepositorySnapshotStatus | null
  slack: SetupDeliveryStatus
  ticket: SetupDeliveryStatus
  readiness: SetupReadinessStatus
  worker_automation: SetupWorkerAutomationStatus
}
