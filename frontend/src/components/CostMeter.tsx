"use client"

interface Props {
  costUsd: number
  limitUsd?: number
}

export default function CostMeter({ costUsd, limitUsd = 25 }: Props) {
  const pct = Math.min((costUsd / limitUsd) * 100, 100)
  const hot = costUsd >= 20

  return (
    <div className="flex items-center gap-3 min-w-[160px]">
      <div className="flex-1 bg-gray-100 rounded-full h-2 overflow-hidden">
        <div
          className={`h-full rounded-full transition-all duration-500 ${hot ? "bg-red-500" : "bg-[var(--color-primary)]"}`}
          style={{ width: `${pct}%` }}
        />
      </div>
      <span className="text-xs font-medium text-slate-600 whitespace-nowrap">
        ${costUsd.toFixed(2)} / ${limitUsd}
      </span>
    </div>
  )
}
