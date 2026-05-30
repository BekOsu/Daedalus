export const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8300"

export type JobStatus =
  | "queued"
  | "planning"
  | "awaiting_clarification"
  | "awaiting_approval"
  | "running"
  | "validating"
  | "passed"
  | "failed"
  | "merged"

export interface PlanTask {
  title: string
  files_affected: string[]
  estimated_tokens: number
}

export interface PlanJSON {
  tasks: PlanTask[]
  total_cost_estimate: number
  warnings: string[]
  clarify_questions?: { id: string; question: string }[]
  clarify_answers?: { id: string; answer: string }[]
  clarified?: boolean
}

export interface Job {
  id: string
  repo_url: string
  branch: string
  brief: string
  status: JobStatus
  cost_usd: number
  tokens_used: number
  plan_json: PlanJSON | null
  created_at: string
  completed_at: string | null
  error_msg: string | null
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  })
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`)
  if (res.status === 204) return undefined as T
  return res.json()
}

export const createJob = (data: { repo_url: string; brief: string; branch: string }) =>
  request<Job>("/jobs", { method: "POST", body: JSON.stringify(data) })

export const listJobs = () => request<Job[]>("/jobs")

export const getJob = (id: string) => request<Job>(`/jobs/${id}`)

export const deleteJob = (id: string) => request<void>(`/jobs/${id}`, { method: "DELETE" })

export const approveJob = (id: string) => request<void>(`/jobs/${id}/approve`, { method: "POST" })

export const rejectJob = (id: string) => request<void>(`/jobs/${id}/reject`, { method: "POST" })

export const clarifyJob = (id: string, answers: { id: string; answer: string }[]) =>
  request<Job>(`/jobs/${id}/clarify`, {
    method: "POST",
    body: JSON.stringify({ answers }),
  })

export const getJobPlan = (id: string) => request<PlanJSON>(`/jobs/${id}/plan`)
