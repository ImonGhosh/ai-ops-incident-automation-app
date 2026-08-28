import type { ISODateTime } from './common'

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
  environment?: string
}

export type LokiConnectionResponse = {
  id: string
  name: string
  provider: string
  base_url: string
  default_query: string
  environment: string
  connection_status: string
  created_at: ISODateTime
  updated_at: ISODateTime
}
