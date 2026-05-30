"use client"

import type { JobStatus } from "@/lib/api"

const STAGES = [
  { label: "Clone", statuses: ["queued"] },
  { label: "Plan", statuses: ["planning"] },
  { label: "Approval", statuses: ["awaiting_approval"] },
  { label: "Implement", statuses: ["running"] },
  { label: "Build", statuses: ["validating"] },
  { label: "Test", statuses: ["validating"] },
  { label: "Validate", statuses: ["validating"] },
  { label: "PR", statuses: ["passed"] },
  { label: "Merge", statuses: ["merged"] },
]

const ORDER: JobStatus[] = [
  "queued",
  "planning",
  "awaiting_approval",
  "running",
  "validating",
  "passed",
  "merged",
]

function stageState(stageStatuses: string[], jobStatus: JobStatus): "active" | "past" | "future" | "error" {
  if (jobStatus === "failed") {
    const jobIdx = ORDER.indexOf(jobStatus as JobStatus)
    const stageIdx = Math.min(...stageStatuses.map((s) => ORDER.indexOf(s as JobStatus)).filter((i) => i >= 0))
    return stageIdx < jobIdx ? "past" : "error"
  }

  const jobIdx = ORDER.indexOf(jobStatus)
  const stageIdx = Math.min(...stageStatuses.map((s) => ORDER.indexOf(s as JobStatus)).filter((i) => i >= 0))

  if (stageStatuses.includes(jobStatus)) return "active"
  if (stageIdx < jobIdx) return "past"
  return "future"
}

interface Props {
  status: JobStatus
}

export default function JobPipeline({ status }: Props) {
  return (
    <div className="mb-6">
      <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-3">Pipeline</p>
      <div className="flex items-center gap-1 overflow-x-auto pb-1">
        {STAGES.map((stage, i) => {
          const state = stageState(stage.statuses, status)
          const isApproval = stage.label === "Approval"

          let cls = "px-3 py-1.5 rounded-full text-xs font-medium whitespace-nowrap transition-all "
          if (state === "active") {
            cls += isApproval
              ? "bg-amber-400 text-white animate-pulse"
              : "bg-[var(--color-primary)] text-white"
          } else if (state === "past") {
            cls += "bg-green-100 text-green-700"
          } else if (state === "error") {
            cls += "bg-red-100 text-red-600"
          } else {
            cls += "bg-gray-100 text-gray-400"
          }

          return (
            <div key={stage.label} className="flex items-center gap-1">
              {i > 0 && <span className="text-gray-300 text-xs">›</span>}
              <span className={cls}>{stage.label}</span>
            </div>
          )
        })}
      </div>
    </div>
  )
}
