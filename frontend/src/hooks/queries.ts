import { useCallback, useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../lib/api'
import {
  SAMPLE_ID,
  sampleAnalysis,
  sampleClaims,
  sampleEvents,
  sampleEvidence,
  sampleMemo,
} from '../lib/sample'
import type { AgentEvent, AgentId } from '../lib/types'

export const isSample = (id: string | undefined): boolean => id === SAMPLE_ID

export function useAnalyses() {
  return useQuery({ queryKey: ['analyses'], queryFn: api.listAnalyses, retry: false })
}

export function useAnalysis(id: string) {
  return useQuery({
    queryKey: ['analysis', id],
    queryFn: () => (isSample(id) ? Promise.resolve(sampleAnalysis) : api.getAnalysis(id)),
    retry: false,
  })
}

export function useClaims(id: string) {
  return useQuery({
    queryKey: ['claims', id],
    queryFn: () => (isSample(id) ? Promise.resolve(sampleClaims) : api.getClaims(id)),
    retry: false,
  })
}

export function useEvidence(id: string) {
  return useQuery({
    queryKey: ['evidence', id],
    queryFn: () => (isSample(id) ? Promise.resolve(sampleEvidence) : api.getEvidence(id)),
    retry: false,
  })
}

export function useInvestmentMemo(id: string) {
  return useQuery({
    queryKey: ['memo', id],
    queryFn: () => (isSample(id) ? Promise.resolve(sampleMemo) : api.getMemo(id)),
    retry: false,
  })
}

export type StreamState = 'sample' | 'connecting' | 'live' | 'done' | 'unavailable'

/** Subscribes to backend Server-Sent Events. Never invents events. */
export function useAgentEvents(id: string) {
  const queryClient = useQueryClient()
  const [latest, setLatest] = useState<Partial<Record<AgentId, AgentEvent>>>({})
  const [stream, setStream] = useState<StreamState>(isSample(id) ? 'sample' : 'connecting')
  const [generation, setGeneration] = useState(0)
  const restart = useCallback(() => setGeneration((current) => current + 1), [])

  useEffect(() => {
    if (isSample(id)) {
      setLatest(Object.fromEntries(sampleEvents.map((e) => [e.agent, e])))
      setStream('sample')
      return
    }
    setLatest({})
    setStream('connecting')
    const source = new EventSource(api.eventsUrl(id))
    let opened = false
    const eventNames = [
      'analysis_started',
      'parsing_started',
      'parsing_completed',
      'claims_extraction_started',
      'claims_extraction_completed',
      'research_agents',
      'done',
      'analysis_failed',
    ]
    source.onopen = () => {
      opened = true
      setStream('live')
    }
    const onProgress = (message: Event) => {
      try {
        const event = JSON.parse((message as MessageEvent<string>).data) as {
          event: string
          status: 'running' | 'completed' | 'failed'
          message: string
          timestamp: string
        }
        if (event.event === 'claims_extraction_started') {
          setLatest((prev) => ({
            ...prev,
            claims_analyst: {
              agent: 'claims_analyst',
              state: 'running',
              progress: 10,
              activity: event.message,
              timestamp: event.timestamp,
            },
          }))
        } else if (event.event === 'claims_extraction_completed') {
          setLatest((prev) => ({
            ...prev,
            claims_analyst: {
              agent: 'claims_analyst',
              state: 'completed',
              progress: 100,
              activity: event.message,
              timestamp: event.timestamp,
            },
          }))
        } else if (event.event === 'analysis_failed') {
          setLatest((prev) => ({
            ...prev,
            claims_analyst: {
              agent: 'claims_analyst',
              state: 'failed',
              progress: null,
              activity: event.message,
              timestamp: event.timestamp,
            },
          }))
        } else if (event.event === 'research_agents') {
          const completed = event.status === 'completed'
          setLatest((prev) => ({
            ...prev,
            research_agents: {
              agent: 'research_agents',
              state: completed ? 'completed' : 'running',
              progress: completed ? 100 : 10,
              activity: event.message,
              timestamp: event.timestamp,
            },
          }))
        }

        if (event.event === 'done' || event.event === 'analysis_failed') {
          source.close()
          setStream('done')
          void queryClient.invalidateQueries({ queryKey: ['analyses'] })
          void queryClient.invalidateQueries({ queryKey: ['analysis', id] })
          void queryClient.invalidateQueries({ queryKey: ['claims', id] })
          void queryClient.invalidateQueries({ queryKey: ['evidence', id] })
          void queryClient.invalidateQueries({ queryKey: ['research', id] })
        }
      } catch {
        // Ignore malformed event payloads; a later valid event may still arrive.
      }
    }
    for (const eventName of eventNames) source.addEventListener(eventName, onProgress)
    source.onerror = () => {
      if (!opened) {
        source.close()
        setStream('unavailable')
      }
    }
    return () => source.close()
  }, [id, generation, queryClient])

  return { latest, stream, restart }
}
