import { createApiClient, type ApiQueryParams } from '~/utils/apiClient'
import type {
  DeliveryRecordResponse,
  GitHubConnectionCreate,
  GitHubConnectionResponse,
  HealthResponse,
  IncidentAnalysisOutput,
  IncidentAnalysisTriggerResponse,
  IncidentDeliveryRequest,
  IncidentDeliveryResponse,
  IncidentResponse,
  JobResponse,
  LokiConnectionCreate,
  LokiConnectionDefaultsUpdate,
  LokiConnectionResponse,
  LokiIncidentDetectionRequest,
  LokiIncidentDetectionResponse,
  ReadinessResponse,
  RepoSyncJobResponse,
  RepositoryFileContentResponse,
  RepositoryFileEntryResponse,
  RepositoryInspectionSummaryResponse,
  RepositorySearchMatchResponse,
  RuntimeStatusResponse,
  SetupStatusResponse,
  VersionResponse
} from '~/types/api'

export type RepositoryListFilesParams = {
  path?: string | null
  limit?: number
}

export type RepositoryReadFileParams = {
  max_bytes?: number
}

export type RepositorySearchParams = {
  q: string
  include_globs?: string[]
  exclude_globs?: string[]
  max_results?: number
}

export function useBackendApi() {
  const { apiBaseUrl } = useApiConfig()
  const client = createApiClient(apiBaseUrl)

  return {
    getHealth: () => client.request<HealthResponse>('/health'),
    getReadiness: () => client.request<ReadinessResponse>('/ready'),
    getVersion: () => client.request<VersionResponse>('/version'),

    getRuntimeStatus: () =>
      client.request<RuntimeStatusResponse>('/api/v1/runtime/status'),
    getSetupStatus: () => client.request<SetupStatusResponse>('/api/v1/setup/status'),

    listGitHubConnections: () =>
      client.request<GitHubConnectionResponse[]>('/api/v1/connections/github'),
    createGitHubConnection: (payload: GitHubConnectionCreate) =>
      client.request<GitHubConnectionResponse, GitHubConnectionCreate>(
        '/api/v1/connections/github',
        {
          method: 'POST',
          body: payload
        }
      ),
    getGitHubConnection: (connectionId: string) =>
      client.request<GitHubConnectionResponse>(
        `/api/v1/connections/github/${encodePathSegment(connectionId)}`
      ),

    listLokiConnections: () =>
      client.request<LokiConnectionResponse[]>('/api/v1/connections/loki'),
    createLokiConnection: (payload: LokiConnectionCreate) =>
      client.request<LokiConnectionResponse, LokiConnectionCreate>(
        '/api/v1/connections/loki',
        {
          method: 'POST',
          body: payload
        }
      ),
    getLokiConnection: (connectionId: string) =>
      client.request<LokiConnectionResponse>(
        `/api/v1/connections/loki/${encodePathSegment(connectionId)}`
      ),
    updateLokiConnectionDefaults: (
      connectionId: string,
      payload: LokiConnectionDefaultsUpdate
    ) =>
      client.request<LokiConnectionResponse, LokiConnectionDefaultsUpdate>(
        `/api/v1/connections/loki/${encodePathSegment(connectionId)}/defaults`,
        {
          method: 'PATCH',
          body: payload
        }
      ),

    requestRepoSync: (repoId: string) =>
      client.request<RepoSyncJobResponse>(
        `/api/v1/repos/${encodePathSegment(repoId)}/sync`,
        {
          method: 'POST'
        }
      ),
    getRepoSyncJob: (repoId: string, jobId: string) =>
      client.request<JobResponse>(
        `/api/v1/repos/${encodePathSegment(repoId)}/sync-jobs/${encodePathSegment(
          jobId
        )}`
      ),
    listRepositoryFiles: (
      repoId: string,
      snapshotRef: string,
      params: RepositoryListFilesParams = {}
    ) =>
      client.request<RepositoryFileEntryResponse[]>(
        `/api/v1/repos/${encodePathSegment(repoId)}/snapshots/${encodePathSegment(
          snapshotRef
        )}/files`,
        {
          query: toQueryParams(params)
        }
      ),
    readRepositoryFile: (
      repoId: string,
      snapshotRef: string,
      filePath: string,
      params: RepositoryReadFileParams = {}
    ) =>
      client.request<RepositoryFileContentResponse>(
        `/api/v1/repos/${encodePathSegment(repoId)}/snapshots/${encodePathSegment(
          snapshotRef
        )}/files/${encodeFilePath(filePath)}`,
        {
          query: toQueryParams(params)
        }
      ),
    searchRepository: (
      repoId: string,
      snapshotRef: string,
      params: RepositorySearchParams
    ) =>
      client.request<RepositorySearchMatchResponse[]>(
        `/api/v1/repos/${encodePathSegment(repoId)}/snapshots/${encodePathSegment(
          snapshotRef
        )}/search`,
        {
          query: toQueryParams(params)
        }
      ),
    inspectRepository: (repoId: string, snapshotRef: string) =>
      client.request<RepositoryInspectionSummaryResponse>(
        `/api/v1/repos/${encodePathSegment(repoId)}/snapshots/${encodePathSegment(
          snapshotRef
        )}/inspect`
      ),

    detectLokiIncidents: (payload: LokiIncidentDetectionRequest) =>
      client.request<LokiIncidentDetectionResponse, LokiIncidentDetectionRequest>(
        '/api/v1/incidents/detect/loki',
        {
          method: 'POST',
          body: payload
        }
      ),

    listIncidents: () => client.request<IncidentResponse[]>('/api/v1/incidents'),
    getIncident: (incidentId: string) =>
      client.request<IncidentResponse>(
        `/api/v1/incidents/${encodePathSegment(incidentId)}`
      ),
    resolveIncident: (incidentId: string) =>
      client.request<IncidentResponse>(
        `/api/v1/incidents/${encodePathSegment(incidentId)}/resolve`,
        {
          method: 'POST'
        }
      ),
    analyzeIncident: (incidentId: string) =>
      client.request<IncidentAnalysisTriggerResponse>(
        `/api/v1/incidents/${encodePathSegment(incidentId)}/analyze`,
        {
          method: 'POST'
        }
      ),
    getIncidentAnalysis: (incidentId: string) =>
      client.request<IncidentAnalysisOutput>(
        `/api/v1/incidents/${encodePathSegment(incidentId)}/analysis`
      ),
    deliverIncident: (incidentId: string, payload: IncidentDeliveryRequest) =>
      client.request<IncidentDeliveryResponse, IncidentDeliveryRequest>(
        `/api/v1/incidents/${encodePathSegment(incidentId)}/deliver`,
        {
          method: 'POST',
          body: payload
        }
      ),

    getDelivery: (deliveryId: string) =>
      client.request<DeliveryRecordResponse>(
        `/api/v1/deliveries/${encodePathSegment(deliveryId)}`
      ),
    getJob: (jobId: string) =>
      client.request<JobResponse>(`/api/v1/jobs/${encodePathSegment(jobId)}`)
  }
}

function encodePathSegment(value: string): string {
  return encodeURIComponent(value)
}

function encodeFilePath(filePath: string): string {
  return filePath
    .split('/')
    .filter((segment) => segment.length > 0)
    .map(encodePathSegment)
    .join('/')
}

function toQueryParams(params: Record<string, unknown>): ApiQueryParams {
  return params as ApiQueryParams
}
