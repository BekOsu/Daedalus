"use client"

import type { Job, JobStatus } from "@/lib/api"

const STATUS_LABEL: Record<JobStatus, string> = {
  queued: "Queued",
  planning: "Planning...",
  awaiting_approval: "Awaiting approval",
  running: "Running...",
  validating: "Validating...",
  passed: "Passed",
  failed: "Failed",
  merged: "Merged",
}

interface Props {
  job: Job
  lastLog?: string
}

export default function AgentCard({ job, lastLog }: Props) {
  const isLive = job.status === "running" || job.status === "validating"

  return (
    <div className="bg-white border border-[var(--color-border)] rounded-xl p-4 flex items-start gap-3">
      <div className="mt-1">
        {isLive ? (
          <span className="w-2.5 h-2.5 rounded-full bg-green-500 block animate-pulse" />
        ) : (
          <span
            className={`w-2.5 h-2.5 rounded-full block ${
              job.status === "failed" ? "bg-red-400" :
              job.status === "passed" || job.status === "merged" ? "bg-green-400" :
              "bg-gray-300"
            }`}
          />
        )}
      </div>
      <div className="flex-1 min-w-0">
        <p className="text-sm font-medium text-slate-900 truncate">{job.brief.slice(0, 60)}</p>
        <p className="text-xs text-slate-500 mt-0.5">{STATUS_LABEL[job.status]}</p>
        {lastLog && (
          <p className="text-xs text-slate-400 mt-1 font-mono truncate">{lastLog}</p>
        )}
      </div>
    </div>
  )
}
