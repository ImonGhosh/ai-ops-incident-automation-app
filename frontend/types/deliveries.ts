import type { ISODateTime, JsonObject } from './common'

export type DeliveryType = 'slack' | 'ticket'
export type DeliveryStatus = 'queued' | 'running' | 'sent' | 'failed' | 'skipped'
export type TicketProvider = 'github' | 'jira' | 'linear'

export type DeliveryTarget = {
  delivery_type: DeliveryType
  target: string
}

export type SlackIncidentPayload = {
  incident_id: string
  channel_id: string
  text: string
  title: string
  service_name: string
  environment: string
  severity: string
  confidence: number
  summary: string
  dashboard_url?: string | null
  metadata: JsonObject
}

export type TicketIncidentPayload = {
  incident_id: string
  provider: TicketProvider
  target: string
  title: string
  body: string
  service_name: string
  environment: string
  severity: string
  confidence: number
  labels: string[]
  dashboard_url?: string | null
  metadata: JsonObject
}

export type DeliveryRecordResponse = {
  id: string
  incident_id: string
  delivery_type: DeliveryType
  provider?: string | null
  target: string
  status: DeliveryStatus
  idempotency_key?: string | null
  analysis_output_hash?: string | null
  attempt_count: number
  last_attempt_at?: ISODateTime | null
  external_id?: string | null
  external_url?: string | null
  payload_json?: string | null
  error_message?: string | null
  created_at: ISODateTime
  updated_at: ISODateTime
}

export type DeliveryStateResponse = {
  delivery_type: DeliveryType
  status?: DeliveryStatus | null
  target?: string | null
  external_url?: string | null
  error_message?: string | null
}

export type IncidentDeliveryStateResponse = {
  incident_id: string
  overall_status?: DeliveryStatus | null
  slack?: DeliveryStateResponse | null
  ticket?: DeliveryStateResponse | null
}

export type IncidentDeliveryRequest = {
  deliver_slack: boolean
  deliver_ticket: boolean
  force_retry: boolean
}

export type IncidentDeliveryResponse = {
  incident_id: string
  status: string
  deliveries: DeliveryRecordResponse[]
  delivery_state: IncidentDeliveryStateResponse
}
