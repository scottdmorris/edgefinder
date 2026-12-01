// Model, Price and Both side by side: the same days, the same book, one unit a pick. This is the
// test of what the ★ should mean, so it shows the sample next to every number.
import { useEffect, useState } from 'react'
import { api, type SignalGroup, type SignalRecord as Data } from '../lib/api'
import { Section } from './ui'

const GROUPS: { key: 'both' | 'price' | 'model'; title: string; what: (model: string) => string }[] = [
  { key: 'both', title: '★ Model + price', what: (m) => `${m} likes the side and FanDuel pays over the other books' fair price` },
  { key: 'price', title: 'Price', what: () => "FanDuel pays at least 3% over the other books' no-vig price" },
  { key: 'model', title: 'Model', what: (m) => `${m}'s own picks, price aside` },
]

const signed = (n: number) => `${n > 0 ? '+' : ''}${n.toFixed(2)}`

function Card({ title, what, group }: { title: string; what: string; group: SignalGroup | null }) {
  const graded = group ? group.wins + group.losses : 0
  return <div className="rounded-2xl border border-line bg-raised p-4">
    <h3 className="font-bold">{title}</h3>
    <p className="mt-0.5 text-xs text-muted">{what}</p>
    {group && graded > 0 ? <>
      <p className="mt-2 text-2xl font-black tabular-nums">{group.wins}-{group.losses}</p>
      <p className={`text-sm font-bold tabular-nums ${group.units > 0 ? 'text-good' : group.units < 0 ? 'text-bad' : ''}`}>
        {signed(group.units)} units{group.roi_pct != null && ` · ${group.roi_pct > 0 ? '+' : ''}${group.roi_pct}%`}</p>
    </> : <p className="mt-2 text-sm text-muted">Nothing graded yet.</p>}
    {group && group.pending > 0 && <p className="mt-1 text-xs text-muted">{group.pending} waiting to be graded</p>}
  </div>
}

export function SignalRecord() {
  const [data, setData] = useState<Data | null>(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let live = true
    api.signals().then((d) => live && setData(d)).catch(() => live && setFailed(true))
    return () => { live = false }
  }, [])
  if (failed || !data) return null
  return <Section title="What the ★ should mean" aside="FanDuel, 1 unit a pick, same days">
    {data.since
      ? <p className="mb-3 text-xs text-muted">Since {data.since}, when the price check started. Small samples swing a lot: give it a few weeks before trusting any of these.</p>
      : <p className="mb-3 text-xs text-muted">The price check starts with the next snapshot of every book's prices, so all three begin from the same day.</p>}
    <div className="grid gap-2.5 sm:grid-cols-3">
      {GROUPS.map((g) => <Card key={g.key} title={g.title} what={g.what(data.model_name)} group={data[g.key]} />)}
    </div>
  </Section>
}
