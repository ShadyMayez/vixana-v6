import { useEffect, useRef, useState } from "react";

const ACCENTS = {
  DataProfiler: "#06b6d4",
  SkillInjector: "#a855f7",
  MemoryRecorder: "#f59e0b",
  HypothesisOrchestrator: "#7c3aed",
  HPOSearcher: "#10b981",
  TrainingEngine: "#ef4444",
  EnsembleBuilder: "#ec4899",
  QualityEvaluator: "#22c55e",
  ReportWriter: "#3b82f6",
  Vixana: "#f97316",
};

export default function AgentChat({ apiBase, runId, messages }) {
  const bottomRef = useRef(null);
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, answer]);

  const ask = async () => {
    if (!question.trim()) return;
    const response = await fetch(`${apiBase}/ask/${runId}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });
    const data = await response.json();
    setAnswer(data.answer);
    setQuestion("");
  };

  return (
    <aside className="chat-panel">
      <h2>Agent Chat</h2>
      <div className="chat-log">
        {messages.map((message, index) => {
          const [agent, ...rest] = message.split(": ");
          return (
            <div key={`${agent}-${index}`} className="chat-bubble" style={{ borderColor: ACCENTS[agent] || "#64748b" }}>
              <p className="chat-agent">🤖 {agent}</p>
              <p>{rest.join(": ")}</p>
            </div>
          );
        })}
        {answer && (
          <div className="chat-bubble user-answer">
            <p className="chat-agent">🤖 Qwen3</p>
            <p>{answer}</p>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      <div className="chat-input-row">
        <input value={question} placeholder="Ask about the current run" onChange={(event) => setQuestion(event.target.value)} />
        <button type="button" onClick={ask}>Ask</button>
      </div>
    </aside>
  );
}
