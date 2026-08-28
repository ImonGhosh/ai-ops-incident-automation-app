export type ISODateTime = string

export type JsonPrimitive = string | number | boolean | null
export type JsonValue = JsonPrimitive | JsonObject | JsonValue[]
export type JsonObject = {
  [key: string]: JsonValue
}

export type ApiFieldError = {
  loc: Array<string | number>
  message: string
  type: string
}

export type ApiErrorDetail = {
  code: string
  message: string
  fields?: ApiFieldError[] | null
  [key: string]: unknown
}

export type ApiErrorResponse = {
  detail: ApiErrorDetail | Record<string, unknown>
}

export type HealthResponse = {
  status: string
  service: string
  environment: string
}

export type ReadinessChecks = {
  database: string
  runtime_directories: string
}

export type ReadinessResponse = {
  status: string
  service: string
  environment: string
  checks: ReadinessChecks
}

export type VersionResponse = {
  app_name: string
  app_version: string
  environment: string
  api_version: string
}
