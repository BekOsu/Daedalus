"use client"

import { useEffect, useState } from "react"
import { useParams } from "next/navigation"
import { getJob, type Job, type JobStatus } from "@/lib/api"
import CostMeter from "@/components/CostMeter"
import PlanApproval from "@/components/PlanApproval"
import ClarifyGate from "@/components/ClarifyGate"
import JobPipeline from "@/components/JobPipeline"
import LogStream from "@/components/LogStream"

const STATUS_STYLES: Record<JobStatus, string> = {
  queued: "bg-gray-100 text-gray-600",
  planning: "bg-blue-100 text-blue-700",
  awaiting_clarification: "bg-blue-100 text-blue-700",
  awaiting_approval: "bg-amber-100 text-amber-700",
  running: "bg-green-100 text-green-700",
  validating: "bg-blue-100 text-blue-700",
  passed: "bg-green-100 text-green-700",
  failed: "bg-red-100 text-red-700",
  merged: "bg-purple-100 text-purple-700",
}

function repoName(url: string) {
  return url.replace(/\.git$/, "").split("/").slice(-2).join("/")
}

function Skeleton() {
  return (
    <div className="animate-pulse space-y-4">
      <div className="h-8 bg-gray-200 rounded w-1/3" />
      <div className="h-4 bg-gray-200 rounded w-1/2" />
      <div className="h-32 bg-gray-200 rounded-xl" />
    </div>
  )
}

export default function JobDetailPage() {
  const { id } = useParams<{ id: string }>()
  const [job, setJob] = useState<Job | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false

    async function load() {
      try {
        const data = await getJob(id)
        if (!cancelled) setJob(data)
      } catch {
        if (!cancelled) setError("Failed to load job")
      }
    }

    load()
    const terminal = ["passed", "failed", "merged"]
    const interval = setInterval(async () => {
      if (job && terminal.includes(job.status)) return
      await load()
    }, 3000)

    return () => {
      cancelled = true
      clearInterval(interval)
    }
  }, [id, job?.status])

  if (error) {
    return (
      <div className="bg-red-50 border border-red-200 rounded-xl px-4 py-3 text-sm text-red-700">
        {error}
      </div>
    )
  }

  if (!job) return <Skeleton />

  const isActive = job.status === "running" || job.status === "validating"

  return (
    <div>
      {/* Header */}
      <div className="flex items-start justify-between mb-6">
        <div>
          <div className="flex items-center gap-3 mb-1">
            <h1 className="text-xl font-bold text-slate-900">{repoName(job.repo_url)}</h1>
            <span className="text-sm text-slate-400">:{job.branch}</span>
            <span className={`text-xs font-medium px-2.5 py-1 rounded-full ${STATUS_STYLES[job.status]}`}>
              {job.status.replace("_", " ")}
            </span>
          </div>
          <p className="text-sm text-slate-500">{job.brief}</p>
          <p className="text-xs text-slate-400 mt-1">{new Date(job.created_at).toLocaleString()}</p>
        </div>
        <CostMeter costUsd={job.cost_usd} />
      </div>

      {/* Clarification gate */}
      {job.status === "awaiting_clarification" && job.plan_json?.clarify_questions && (
        <ClarifyGate
          jobId={job.id}
          questions={job.plan_json.clarify_questions}
          onClarified={() => setJob((j) => j ? { ...j, status: "planning" } : j)}
        />
      )}

      {/* Plan approval gate */}
      {job.status === "awaiting_approval" && job.plan_json && (
        <PlanApproval
          jobId={job.id}
          plan={job.plan_json}
          onApproved={() => setJob((j) => j ? { ...j, status: "running" } : j)}
          onRejected={() => setJob((j) => j ? { ...j, status: "failed" } : j)}
        />
      )}

      {/* Pipeline */}
      <JobPipeline status={job.status} />

      {/* Logs */}
      <LogStream jobId={job.id} isActive={isActive} />

      {/* Error */}
      {job.status === "failed" && job.error_msg && (
        <div className="bg-red-50 border border-red-200 rounded-xl px-4 py-3 text-sm text-red-700 mb-4">
          <p className="font-medium mb-1">Job failed</p>
          <p className="font-mono text-xs">{job.error_msg}</p>
        </div>
      )}

      {/* Merged */}
      {job.status === "merged" && (
        <div className="bg-green-50 border border-green-200 rounded-xl px-4 py-3 text-sm text-green-700">
          Merged successfully — changes are live on <code className="font-mono">{job.branch}</code>.
        </div>
      )}
    </div>
  )
}
