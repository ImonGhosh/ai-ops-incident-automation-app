import { normalizeClientError } from '~/composables/useClientAsyncState'
import type { ApiErrorDetail } from '~/types/api'

export type ApiQueryValue =
  | string
  | number
  | boolean
  | null
  | undefined
  | Array<string | number | boolean>

export type ApiQueryParams = Record<string, ApiQueryValue>

export type ApiRequestOptions<TBody = unknown> = {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  query?: ApiQueryParams
  body?: TBody
}

export type BackendApiClient = {
  request: <TResponse, TBody = unknown>(
    path: string,
    options?: ApiRequestOptions<TBody>
  ) => Promise<TResponse>
}

export class BackendApiError extends Error {
  data: { detail: ApiErrorDetail }

  constructor(detail: ApiErrorDetail, cause?: unknown) {
    super(detail.message)
    this.name = 'BackendApiError'
    this.data = { detail }
    if (cause) {
      this.stack = cause instanceof Error && cause.stack ? cause.stack : this.stack
    }
  }
}

export function createApiClient(apiBaseUrl: string): BackendApiClient {
  const baseURL = apiBaseUrl.replace(/\/+$/, '')

  async function request<TResponse, TBody = unknown>(
    path: string,
    options: ApiRequestOptions<TBody> = {}
  ): Promise<TResponse> {
    try {
      return await $fetch<TResponse>(path, {
        baseURL,
        method: options.method ?? 'GET',
        query: cleanQuery(options.query),
        body: options.body as
          | BodyInit
          | Record<string, unknown>
          | null
          | undefined
      })
    } catch (error) {
      if (error instanceof BackendApiError) {
        throw error
      }

      throw new BackendApiError(normalizeClientError(error), error)
    }
  }

  return {
    request
  }
}

function cleanQuery(query?: ApiQueryParams): ApiQueryParams | undefined {
  if (!query) {
    return undefined
  }

  const cleaned = Object.fromEntries(
    Object.entries(query).filter(([, value]) => value !== null && value !== undefined)
  ) as ApiQueryParams

  return Object.keys(cleaned).length > 0 ? cleaned : undefined
}
