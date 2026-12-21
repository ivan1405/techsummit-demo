import { useEffect, useId, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { api } from "../api.js";
import Chart from "./Chart.jsx";

const SUGGESTIONS = [
  "What was the operating expense mix in the last 12 months?",
  "What share of this month was mapped automatically?",
  "Which heat-map flags are reclassifications rather than real spend, and how does Bellamy Adobe compare?",
  "How does prior-year expense compare when we use actuals where owned and pro forma before acquisition?",
  "What did the November 2026 Other OpEx heat map flag?",
  "What was the November mapping workflow match rate, and what needs review?",
  "How many agencies were flagged in the November compensation workbook?",
  "How does the employee ID crosswalk change the Q3 compensation bridge for Kendrick?",
  "Why did Adobe move from Supplies to Other Software at Bellamy?",
  "How would McAllister's SAL2 producer draws look under current rules?",
  "What data quality issues were found?",
  "What changed since the last run?",
  "Show me insights as charts",
];

export const columnQuestion = (dataset, column) =>
  `How is ${dataset}.${column} calculated and where does it come from?`;

function SuggestedQuestions({ id, onAsk, disabled, hidden }) {
  return (
    <div id={id} className="suggestions" hidden={hidden}>
      {SUGGESTIONS.map((question) => (
        <button type="button" key={question} disabled={disabled} onClick={() => onAsk(question)}>
          {question}
        </button>
      ))}
    </div>
  );
}

function formatToolPayload(payload) {
  if (typeof payload === "string") {
    try {
      payload = JSON.parse(payload);
    } catch {
      return /^[{\[]/.test(payload) && payload.endsWith("…") ? formatTruncatedJson(payload) : payload;
    }
  }
  return JSON.stringify(payload, null, 2);
}

function formatTruncatedJson(preview) {
  const tokens = preview.match(/"(?:[^"\\]|\\[\s\S])*(?:"|\\?$)|[{}\[\],:]|[^\s{}\[\],:"]+/g) ?? [];
  let depth = 0;
  let output = "";
  const line = () => "\n" + "  ".repeat(depth);
  tokens.forEach((token, index) => {
    const previous = tokens[index - 1];
    if (token === "}" || token === "]") {
      depth = Math.max(0, depth - 1);
      if (previous !== "{" && previous !== "[") output += line();
    } else if (previous === "{" || previous === "[" || previous === ",") {
      output += line();
    } else if (previous === ":") {
      output += " ";
    }
    output += token.startsWith('"') ? token.replace(/\\(?:u([\da-fA-F]{4})|[\s\S])/g,
      (escape, hex) => hex ? String.fromCharCode(parseInt(hex, 16)) : escape) : token;
    if (token === "{" || token === "[") depth++;
  });
  return output;
}

export default function Chat({ question, hidden }) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [showSuggestions, setShowSuggestions] = useState(false);
  const suggestionsId = useId();
  const endRef = useRef(null);
  const inputRef = useRef(null);
  const activeRequest = useRef(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading, showSuggestions]);

  const asked = useRef(null);
  useEffect(() => {
    if (!question || asked.current === question.id) return;
    asked.current = question.id;
    if (question.draft) {
      setInput(question.text);
      inputRef.current?.focus();
    } else {
      send(question.text);
    }
  }, [question]); // eslint-disable-line react-hooks/exhaustive-deps

  function newChat() {
    activeRequest.current?.abort();
    activeRequest.current = null;
    setMessages([]);
    setInput("");
    setLoading(false);
    setShowSuggestions(false);
    inputRef.current?.focus();
  }

  async function send(text) {
    const content = text.trim();
    if (!content || activeRequest.current) return;
    const request = new AbortController();
    activeRequest.current = request;
    const history = [...messages, { role: "user", content }];
    setMessages(history);
    setInput("");
    setLoading(true);
    setShowSuggestions(false);
    try {
      const res = await api.chat(history.map(({ role, content }) => ({ role, content })), request.signal);
      if (!request.signal.aborted) {
        setMessages([...history, { role: "assistant", content: res.reply, steps: res.steps, charts: res.charts }]);
      }
    } catch (err) {
      if (!request.signal.aborted) {
        setMessages([...history, { role: "assistant", content: `**Error:** ${err.message}`, error: true }]);
      }
    } finally {
      if (activeRequest.current === request) {
        activeRequest.current = null;
        setLoading(false);
      }
    }
  }

  return (
    <section className="chat" hidden={hidden}>
      <div className="messages">
        {messages.length === 0 && (
          <div className="empty">
            <img className="mark" src="/assets/parser-mark.svg" alt="" />
            <h2>Ask your data lake</h2>
            <p>Answers come from the gold layer, with full lineage back to the raw sources.</p>
            {!showSuggestions && <SuggestedQuestions onAsk={send} />}
          </div>
        )}
        {messages.map((m, i) => (
          <div key={i} className={`msg ${m.role} ${m.error ? "error" : ""}`}>
            <div className="bubble">
              <ReactMarkdown remarkPlugins={[remarkGfm]}>{m.content}</ReactMarkdown>
              {m.charts?.map((c, j) => <Chart key={j} spec={c} />)}
              {m.steps?.length > 0 && (
                <details className="steps">
                  <summary>{m.steps.length} MCP tool call(s)</summary>
                  {m.steps.map((s, j) => (
                    <div key={j} className="step">
                      <code className="tool">{s.tool}</code>
                      <pre tabIndex={0} aria-label="Tool arguments">{formatToolPayload(s.args)}</pre>
                      <pre className="result" tabIndex={0} aria-label="Tool result">{formatToolPayload(s.result)}</pre>
                    </div>
                  ))}
                </details>
              )}
            </div>
          </div>
        ))}
        {loading && (
          <div className="msg assistant">
            <div className="bubble typing">Thinking…</div>
          </div>
        )}
        <div ref={endRef} />
      </div>
      <div className="chat-actions">
        <button type="button" aria-expanded={showSuggestions} aria-controls={suggestionsId}
                onClick={() => setShowSuggestions((open) => !open)}>
          Suggested questions
        </button>
        <button type="button" onClick={newChat}>New chat</button>
        <SuggestedQuestions id={suggestionsId} onAsk={send} disabled={loading} hidden={!showSuggestions} />
      </div>
      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault();
          send(input);
        }}
      >
        <input
          ref={inputRef}
          name="message"
          aria-label="Message"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask about expenses, trial balances, mapping rules, lineage…"
        />
        <button type="submit" disabled={loading || !input.trim()}>
          Send
        </button>
      </form>
    </section>
  );
}
