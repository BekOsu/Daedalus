"use client"

import { useEffect, useState } from "react"
import Link from "next/link"
import { listJobs, type Job, type JobStatus } from "@/lib/api"

const STATUS_STYLES: Record<JobStatus, string> = {
  queued: "bg-gray-100 text-gray-600",
  planning: "bg-blue-100 text-blue-700",
  awaiting_approval: "bg-amber-100 text-amber-700 animate-pulse",
  running: "bg-green-100 text-green-700 animate-pulse",
  validating: "bg-blue-100 text-blue-700",
  passed: "bg-green-100 text-green-700",
  failed: "bg-red-100 text-red-700",
  merged: "bg-purple-100 text-purple-700",
}

function elapsed(createdAt: string): string {
  const secs = Math.floor((Date.now() - new Date(createdAt).getTime()) / 1000)
  if (secs < 60) return `${secs}s`
  if (secs < 3600) return `${Math.floor(secs / 60)}m`
  return `${Math.floor(secs / 3600)}h`
}

function repoName(url: string): string {
  return url.replace(/\.git$/, "").split("/").slice(-2).join("/")
}

function JobSkeleton() {
  return (
    <div className="bg-white border border-[var(--color-border)] rounded-xl p-5 animate-pulse">
      <div className="flex items-center gap-3">
        <div className="w-20 h-5 bg-gray-200 rounded-full" />
        <div className="w-40 h-4 bg-gray-200 rounded" />
        <div className="flex-1 h-4 bg-gray-200 rounded ml-4" />
        <div className="w-12 h-4 bg-gray-200 rounded" />
      </div>
    </div>
  )
}

export default function JobsPage() {
  const [jobs, setJobs] = useState<Job[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false

    async function load() {
      try {
        const data = await listJobs()
        if (!cancelled) setJobs(data)
      } catch {
        if (!cancelled) setError("Failed to load jobs")
      }
    }

    load()
    const id = setInterval(load, 5000)
    return () => {
      cancelled = true
      clearInterval(id)
    }
  }, [])

  return (
    <div>
      <div className="flex items-center justify-between mb-6">
        <h1 className="text-2xl font-bold text-slate-900">Jobs</h1>
        <Link
          href="/"
          className="bg-[var(--color-primary)] hover:bg-[var(--color-primary-hover)] text-white text-sm font-medium px-4 py-2 rounded-lg transition-colors"
        >
          New Job
        </Link>
      </div>

      {error && (
        <div className="bg-red-50 border border-red-200 rounded-xl px-4 py-3 text-sm text-red-700 mb-4">
          {error}
        </div>
      )}

      {jobs === null ? (
        <div className="space-y-3">
          <JobSkeleton />
          <JobSkeleton />
          <JobSkeleton />
        </div>
      ) : jobs.length === 0 ? (
        <div className="text-center py-20 text-slate-400">
          <p className="text-lg mb-2">No jobs yet.</p>
          <Link href="/" className="text-[var(--color-primary)] hover:underline text-sm">
            Submit your first job →
          </Link>
        </div>
      ) : (
        <div className="space-y-3">
          {jobs.map((job) => (
            <Link
              key={job.id}
              href={`/jobs/${job.id}`}
              className="block bg-white border border-[var(--color-border)] rounded-xl p-5 hover:border-slate-300 hover:shadow-sm transition-all"
            >
              <div className="flex items-center gap-3">
                <span className={`text-xs font-medium px-2.5 py-1 rounded-full ${STATUS_STYLES[job.status]}`}>
                  {job.status.replace("_", " ")}
                </span>
                <span className="text-sm font-medium text-slate-900">{repoName(job.repo_url)}</span>
                <span className="flex-1 text-sm text-slate-500 truncate">
                  {job.brief.slice(0, 80)}{job.brief.length > 80 ? "…" : ""}
                </span>
                <span className="text-sm text-slate-500 whitespace-nowrap">${job.cost_usd.toFixed(2)}</span>
                <span className="text-xs text-slate-400 whitespace-nowrap">{elapsed(job.created_at)}</span>
                <span className="text-slate-300">→</span>
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  )
}
