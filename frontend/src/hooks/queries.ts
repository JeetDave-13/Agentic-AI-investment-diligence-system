import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from '../lib/api'
import { AGENT_ORDER } from '../lib/format'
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

export type StreamState = 'sample' | 'connecting' | 'live' | 'unavailable'

/** Subscribes to backend Server-Sent Events. Never invents events. */
export function useAgentEvents(id: string) {
  const [latest, setLatest] = useState<Partial<Record<AgentId, AgentEvent>>>({})
  const [stream, setStream] = useState<StreamState>(isSample(id) ? 'sample' : 'connecting')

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
    source.onopen = () => {
      opened = true
      setStream('live')
    }
    source.onmessage = (msg) => {
      try {
        const event = JSON.parse(msg.data) as AgentEvent
        if (AGENT_ORDER.includes(event.agent)) setLatest((prev) => ({ ...prev, [event.agent]: event }))
      } catch {
        /* ignore malformed events */
      }
    }
    source.onerror = () => {
      // Never opened: the endpoint is not implemented. Stop retrying.
      if (!opened) {
        source.close()
        setStream('unavailable')
      }
    }
    return () => source.close()
  }, [id])

  return { latest, stream }
}
