import type { ISODateTime } from './common'

export type RepositorySnapshotResponse = {
  id: string
  repository_connection_id: string
  branch?: string | null
  commit_sha?: string | null
  local_path?: string | null
  status: string
  job_id?: string | null
  completed_at?: ISODateTime | null
  error_message?: string | null
  created_at: ISODateTime
  updated_at: ISODateTime
}

export type RepositoryFileEntryResponse = {
  path: string
  size_bytes: number
}

export type RepositoryFileContentResponse = {
  path: string
  content: string
  size_bytes: number
}

export type RepositorySearchMatchResponse = {
  path: string
  line_number: number
  line: string
}

export type RepositoryInspectionSummaryResponse = {
  repository_connection_id: string
  commit_sha: string
  branch?: string | null
  local_path: string
  files: string[]
  config_files: string[]
  github_workflows: string[]
}
