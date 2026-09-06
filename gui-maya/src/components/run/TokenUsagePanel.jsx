function formatNum(n) {
  const v = Number(n) || 0;
  return v.toLocaleString();
}

export default function TokenUsagePanel({ tokenUsage }) {
  if (!tokenUsage) {
    return (
      <p className="maya-hint">
        Token usage will appear after agents call the LLM.
      </p>
    );
  }

  const agents = tokenUsage.by_agent || [];
  if (agents.length === 0 && !tokenUsage.total_tokens) {
    return (
      <p className="maya-hint">
        No token data yet. Your model endpoint must return usage in the response
        (OpenAI-compatible <code>usage</code> or LangChain <code>usage_metadata</code>).
      </p>
    );
  }

  const estimatedCalls = Number(tokenUsage.estimated_calls) || 0;

  return (
    <div className="maya-token-usage">
      <table className="maya-token-table">
        <thead>
          <tr>
            <th>Agent</th>
            <th>Team</th>
            <th className="num">Calls</th>
            <th className="num">Input</th>
            <th className="num">Output</th>
            <th className="num">Total</th>
          </tr>
        </thead>
        <tbody>
          {agents.map((row) => (
            <tr key={`${row.team}-${row.agent_id}`}>
              <td>{row.agent_id}</td>
              <td>{row.team === "team2" ? "Team 2" : "Team 1"}</td>
              <td className="num">{formatNum(row.calls)}</td>
              <td className="num">{formatNum(row.input_tokens)}</td>
              <td className="num">{formatNum(row.output_tokens)}</td>
              <td className="num">{formatNum(row.total_tokens)}</td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr>
            <td colSpan={2}>
              <strong>Run total</strong>
            </td>
            <td className="num">{formatNum(tokenUsage.calls)}</td>
            <td className="num">{formatNum(tokenUsage.input_tokens)}</td>
            <td className="num">{formatNum(tokenUsage.output_tokens)}</td>
            <td className="num">
              <strong>{formatNum(tokenUsage.total_tokens)}</strong>
            </td>
          </tr>
        </tfoot>
      </table>
      {estimatedCalls > 0 ? (
        <p className="maya-hint">
          {formatNum(estimatedCalls)} call(s) used estimated tokens (~4 chars/token)
          because the gateway did not return usage metadata.
        </p>
      ) : null}
    </div>
  );
}
