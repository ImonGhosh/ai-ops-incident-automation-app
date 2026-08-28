import type { TicketProvider } from './deliveries'

export type QueueMode = 'local' | 'sqs'
export type AgentRuntime = 'local' | 'agentcore'
export type StorageMode = 'local' | 'cloud'
export type DeliveryMode = 'fake' | 'real'

export type RuntimeStatusResponse = {
  app_name: string
  app_version: string
  environment: string
  api_version: string
  runtime_profile: string
  queue_mode: QueueMode | string
  queue_configured: boolean
  agent_runtime: AgentRuntime | string
  agent_configured: boolean
  storage_mode: StorageMode | string
  storage_configured: boolean
  delivery_mode: DeliveryMode | string
  slack_delivery_mode: DeliveryMode | string
  slack_configured: boolean
  ticket_delivery_mode: DeliveryMode | string
  ticket_provider: TicketProvider
  ticket_configured: boolean
  loki_credentials_configured: boolean
}
