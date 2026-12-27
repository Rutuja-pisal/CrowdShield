export function StatsPanel({ stats }: { stats: ReadonlyArray<readonly [string, string | number]> }) {
  return (
    <dl className="result-metrics">
      {stats.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}
