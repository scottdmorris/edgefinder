// Shown in place of the game list once every game on the board has tipped off.

/** Every game on the board has tipped off: say so, and when the next props arrive. */
export function AllStarted({ day }: { day: string }) {
  return <div className="rounded-2xl border border-line bg-raised p-4 text-sm">
    <p className="font-bold">All of {day.toLowerCase() === 'today' ? 'today' : day}’s games have started.</p>
    <p className="mt-1 text-muted">Their pregame prices are gone, so nothing in them is suggested. The next games’ props show up here from about noon ET.</p>
    <a href="#/live" className="mt-2 inline-block min-h-10 py-2 font-bold text-accent">Scores and your slip on Live →</a>
  </div>
}
