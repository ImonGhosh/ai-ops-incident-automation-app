import { computed, ref, shallowRef } from 'vue'
import type { ApiErrorDetail } from '~/types/api'

export type ClientAsyncStatus = 'idle' | 'pending' | 'success' | 'error'

export function normalizeClientError(error: unknown): ApiErrorDetail {
  if (isApiErrorResponse(error)) {
    return error.data.detail
  }

  if (error instanceof Error && error.message) {
    return {
      code: 'client_error',
      message: error.message
    }
  }

  return {
    code: 'client_error',
    message: 'The dashboard request failed.'
  }
}

export function useClientAsyncState<T>() {
  const status = ref<ClientAsyncStatus>('idle')
  const data = shallowRef<T | null>(null)
  const error = shallowRef<ApiErrorDetail | null>(null)

  const isIdle = computed(() => status.value === 'idle')
  const isPending = computed(() => status.value === 'pending')
  const isSuccess = computed(() => status.value === 'success')
  const isError = computed(() => status.value === 'error')

  async function execute(request: () => Promise<T>): Promise<T | null> {
    if (!import.meta.client) {
      return null
    }

    status.value = 'pending'
    error.value = null

    try {
      const result = await request()
      data.value = result
      status.value = 'success'
      return result
    } catch (caughtError) {
      error.value = normalizeClientError(caughtError)
      status.value = 'error'
      return null
    }
  }

  function reset() {
    status.value = 'idle'
    data.value = null
    error.value = null
  }

  return {
    status,
    data,
    error,
    isIdle,
    isPending,
    isSuccess,
    isError,
    execute,
    reset
  }
}

function isApiErrorResponse(
  error: unknown
): error is { data: { detail: ApiErrorDetail } } {
  if (!error || typeof error !== 'object') {
    return false
  }

  const maybeError = error as { data?: { detail?: Partial<ApiErrorDetail> } }
  return (
    typeof maybeError.data?.detail?.code === 'string' &&
    typeof maybeError.data.detail.message === 'string'
  )
}
