"use client"

import { useState } from "react"
import { approveJob, rejectJob, type PlanJSON } from "@/lib/api"

interface Props {
  jobId: string
  plan: PlanJSON
  onApproved: () => void
  onRejected: () => void
}

export default function PlanApproval({ jobId, plan, onApproved, onRejected }: Props) {
  const [acting, setActing] = useState<"approve" | "reject" | null>(null)

  async function handleApprove() {
    setActing("approve")
    try {
      await approveJob(jobId)
      onApproved()
    } finally {
      setActing(null)
    }
  }

  async function handleReject() {
    setActing("reject")
    try {
      await rejectJob(jobId)
      onRejected()
    } finally {
      setActing(null)
    }
  }

  const allFiles = Array.from(
    new Set(plan.tasks.flatMap((t) => t.files_affected))
  )

  return (
    <div className="border border-amber-200 border-l-4 border-l-amber-400 bg-amber-50 rounded-xl p-6 mb-6">
      <div className="flex items-start justify-between mb-4">
        <div>
          <h3 className="text-base font-semibold text-slate-900">Plan ready — review before execution</h3>
          <p className="text-sm text-slate-500 mt-0.5">No tokens will be spent on implementation until you approve.</p>
        </div>
        <span className="bg-amber-100 text-amber-700 text-sm font-semibold px-3 py-1 rounded-full">
          ~${plan.total_cost_estimate.toFixed(2)}
        </span>
      </div>

      <div className="grid grid-cols-2 gap-6 mb-5">
        <div>
          <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-2">Files to change</p>
          {allFiles.length > 0 ? (
            <ul className="space-y-1">
              {allFiles.map((f) => (
                <li key={f} className="text-sm text-slate-700 font-mono bg-white border border-slate-100 rounded px-2 py-0.5">
                  {f}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-slate-400 italic">Determined during execution</p>
          )}
        </div>
        <div>
          <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-2">Tasks</p>
          <ol className="space-y-1.5">
            {plan.tasks.map((task, i) => (
              <li key={i} className="text-sm text-slate-700 flex gap-2">
                <span className="text-slate-400 font-medium w-5 shrink-0">{i + 1}.</span>
                <span>{task.title}</span>
              </li>
            ))}
          </ol>
        </div>
      </div>

      {plan.warnings && plan.warnings.length > 0 && (
        <div className="bg-amber-100 border border-amber-200 rounded-lg px-3 py-2 mb-5">
          <ul className="space-y-0.5">
            {plan.warnings.map((w, i) => (
              <li key={i} className="text-xs text-amber-800">{w}</li>
            ))}
          </ul>
        </div>
      )}

      <div className="flex gap-3">
        <button
          onClick={handleApprove}
          disabled={acting !== null}
          className="bg-[var(--color-primary)] hover:bg-[var(--color-primary-hover)] disabled:opacity-60 text-white text-sm font-medium px-5 py-2 rounded-lg transition-colors flex items-center gap-2"
        >
          {acting === "approve" && (
            <span className="w-3.5 h-3.5 border-2 border-white border-t-transparent rounded-full animate-spin" />
          )}
          Approve &amp; Run
        </button>
        <button
          onClick={handleReject}
          disabled={acting !== null}
          className="bg-red-500 hover:bg-red-600 disabled:opacity-60 text-white text-sm font-medium px-5 py-2 rounded-lg transition-colors flex items-center gap-2"
        >
          {acting === "reject" && (
            <span className="w-3.5 h-3.5 border-2 border-white border-t-transparent rounded-full animate-spin" />
          )}
          Reject
        </button>
      </div>
    </div>
  )
}
