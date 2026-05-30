"use client"

import { useState } from "react"
import { clarifyJob } from "@/lib/api"

interface Question {
  id: string
  question: string
}

interface Props {
  jobId: string
  questions: Question[]
  onClarified: () => void
}

export default function ClarifyGate({ jobId, questions, onClarified }: Props) {
  const [answers, setAnswers] = useState<Record<string, string>>({})
  const [acting, setActing] = useState(false)

  function setAnswer(id: string, value: string) {
    setAnswers((prev) => ({ ...prev, [id]: value }))
  }

  async function handleSubmit() {
    setActing(true)
    try {
      const payload = questions.map((q) => ({ id: q.id, answer: answers[q.id] ?? "" }))
      await clarifyJob(jobId, payload)
      onClarified()
    } catch {
      onClarified()
    } finally {
      setActing(false)
    }
  }

  async function handleSkip() {
    setActing(true)
    try {
      await clarifyJob(jobId, [])
      onClarified()
    } catch {
      onClarified()
    } finally {
      setActing(false)
    }
  }

  return (
    <div className="border border-blue-200 border-l-4 border-l-blue-400 bg-blue-50 rounded-xl p-6 mb-6">
      <div className="mb-4">
        <h3 className="text-base font-semibold text-slate-900">A few questions before we build</h3>
        <p className="text-sm text-slate-500 mt-0.5">Answering these helps the agent build exactly what you need.</p>
      </div>

      <div className="space-y-4 mb-5">
        {questions.map((q) => (
          <div key={q.id}>
            <label className="block text-sm font-medium text-slate-700 mb-1.5">{q.question}</label>
            <textarea
              rows={3}
              value={answers[q.id] ?? ""}
              onChange={(e) => setAnswer(q.id, e.target.value)}
              disabled={acting}
              className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:opacity-60 bg-white resize-none"
            />
          </div>
        ))}
      </div>

      <div className="flex items-center gap-4">
        <button
          onClick={handleSubmit}
          disabled={acting}
          className="bg-[var(--color-primary)] hover:bg-[var(--color-primary-hover)] disabled:opacity-60 text-white text-sm font-medium px-5 py-2 rounded-lg transition-colors flex items-center gap-2"
        >
          {acting && (
            <span className="w-3.5 h-3.5 border-2 border-white border-t-transparent rounded-full animate-spin" />
          )}
          Submit Answers
        </button>
        <button
          onClick={handleSkip}
          disabled={acting}
          className="text-sm text-slate-500 hover:text-slate-700 transition-colors disabled:opacity-60"
        >
          Skip
        </button>
      </div>
    </div>
  )
}
