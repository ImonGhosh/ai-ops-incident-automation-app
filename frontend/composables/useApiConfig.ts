export function useApiConfig() {
  const config = useRuntimeConfig()
  const apiBaseUrl = String(config.public.apiBaseUrl).replace(/\/+$/, '')

  return {
    apiBaseUrl
  }
}
