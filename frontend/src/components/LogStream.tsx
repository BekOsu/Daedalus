"use client"

import { useEffect, useRef, useState } from "react"
import { BASE } from "@/lib/api"

interface Props {
  jobId: string
  isActive: boolean
}

export default function LogStream({ jobId, isActive }: Props) {
  const [lines, setLines] = useState<string[]>([])
  const [filter, setFilter] = useState("")
  const bottomRef = useRef<HTMLDivElement>(null)
  const containerRef = useRef<HTMLDivElement>(null)
  const autoScrollRef = useRef(true)

  useEffect(() => {
    if (!isActive) return
    const es = new EventSource(`${BASE}/jobs/${jobId}/logs`)

    es.onmessage = (e) => {
      setLines((prev) => {
        const next = [...prev, e.data].slice(-500)
        return next
      })
    }

    es.onerror = () => es.close()
    return () => es.close()
  }, [jobId, isActive])

  useEffect(() => {
    if (autoScrollRef.current) {
      bottomRef.current?.scrollIntoView({ behavior: "smooth" })
    }
  }, [lines])

  function handleScroll() {
    const el = containerRef.current
    if (!el) return
    autoScrollRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40
  }

  const visible = filter ? lines.filter((l) => l.toLowerCase().includes(filter.toLowerCase())) : lines

  return (
    <div className="mb-6">
      <div className="flex items-center justify-between mb-2">
        <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider">Logs</p>
        <div className="flex items-center gap-3">
          <span className="text-xs text-slate-400">{lines.length} lines</span>
          <input
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Filter..."
            className="border border-[var(--color-border)] rounded-md px-2 py-1 text-xs focus:outline-none focus:ring-1 focus:ring-[var(--color-primary)] w-32"
          />
        </div>
      </div>
      <div
        ref={containerRef}
        onScroll={handleScroll}
        className="bg-slate-900 rounded-xl h-96 overflow-y-auto p-4 font-mono text-xs text-green-400 leading-relaxed"
      >
        {visible.length === 0 ? (
          <span className="text-slate-500">No logs yet...</span>
        ) : (
          visible.map((line, i) => (
            <div key={i} className="whitespace-pre-wrap break-all">
              {line}
            </div>
          ))
        )}
        <div ref={bottomRef} />
      </div>
      {!isActive && lines.length > 0 && (
        <p className="text-xs text-slate-400 mt-2 text-center">Job completed</p>
      )}
    </div>
  )
}
