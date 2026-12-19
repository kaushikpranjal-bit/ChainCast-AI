import { Bot, Cpu, Database, SendHorizontal } from 'lucide-react';
import { type FormEvent, useEffect, useRef, useState } from 'react';
import { ApiError, api } from '../api/client';
import type { AssistantAnswer, AssistantStatus } from '../api/types';
import { Page } from '../components/Layout';
import { Button } from '../components/ui';
import { date, money } from '../lib/format';
import { useApi } from '../lib/useApi';

interface Message {
  id: number;
  role: 'user' | 'bot';
  text: string;
  answer?: AssistantAnswer;
  error?: boolean;
}

const MONEY_COLUMN = /revenue|cost|value|spend/i;

export function formatCell(v: string | number | null, column = ''): string {
  if (v === null || v === undefined) return '—';
  if (typeof v === 'number') {
    if (MONEY_COLUMN.test(column)) return money(v);
    return Number.isInteger(v) ? v.toLocaleString('en-US') : v.toLocaleString('en-US', { maximumFractionDigits: 1 });
  }
  if (/^\d{4}-\d{2}-\d{2}$/.test(v)) return date(v);
  return v.charAt(0).toUpperCase() + v.slice(1);
}

export function AssistantPage() {
  const status = useApi<AssistantStatus>('/api/assistant/status');
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const logRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const nextId = useRef(1);

  useEffect(() => {
    logRef.current?.scrollTo({ top: logRef.current.scrollHeight, behavior: 'smooth' });
  }, [messages, busy]);

  async function ask(question: string) {
    const q = question.trim();
    if (q.length < 2 || busy) return;
    setInput('');
    setMessages((m) => [...m, { id: nextId.current++, role: 'user', text: q }]);
    setBusy(true);
    try {
      const answer = await api.post<AssistantAnswer>('/api/assistant/ask', { question: q.slice(0, 500) });
      setMessages((m) => [...m, { id: nextId.current++, role: 'bot', text: answer.answer, answer }]);
    } catch (err) {
      setMessages((m) => [...m, { id: nextId.current++, role: 'bot', text: err instanceof ApiError ? err.message : 'Something went wrong.', error: true }]);
    } finally {
      setBusy(false);
      inputRef.current?.focus();
    }
  }

  const submit = (e: FormEvent) => {
    e.preventDefault();
    ask(input);
  };
  const llm = status.data?.llm;
  const examples = status.data?.examples ?? [];

  return (
    <Page title="Assistant" subtitle="Ask about your inventory in plain English">
      <div className="card chat">
        <div className="chat-log" ref={logRef} aria-live="polite">
          {messages.length === 0 && (
            <div className="stack" style={{ maxWidth: 640, gap: 14 }}>
              <div className="row" style={{ gap: 10 }}>
                <div className="insight-icon" style={{ background: 'var(--brand-soft)', color: 'var(--brand)' }}>
                  <Bot size={17} />
                </div>
                <div>
                  <h2 style={{ fontSize: 'var(--text-lg)' }}>Answers from your live data</h2>
                  <p className="small muted">
                    Every answer is computed from the database: stock, sales, forecasts, suppliers and orders.
                    {llm?.available ? ` Your local model (${llm.model}) rewrites them conversationally without changing the figures.` : ' A local LLM is optional; without one, answers are written from templates.'}
                  </p>
                </div>
              </div>
              <div className="chips">
                {examples.map((e) => (
                  <button key={e} className="chip" onClick={() => ask(e)}>
                    {e}
                  </button>
                ))}
              </div>
            </div>
          )}
          {messages.map((m) =>
            m.role === 'user' ? (
              <div key={m.id} className="msg msg-user">
                {m.text}
              </div>
            ) : (
              <div key={m.id} className="msg msg-bot">
                <div className="bubble" style={m.error ? { background: 'var(--critical-soft)', color: 'var(--critical-ink)' } : undefined}>
                  <p style={{ whiteSpace: 'pre-wrap' }}>{m.text}</p>
                  {m.answer?.table && m.answer.table.rows.length > 0 && (
                    <div className="table-wrap">
                      <table className="table table-compact">
                        <thead>
                          <tr>
                            {m.answer.table.columns.map((c, i) => (
                              <th key={c} className={i > 0 && typeof m.answer!.table!.rows[0][i] === 'number' ? 'num' : undefined}>
                                {c}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {m.answer.table.rows.map((r, ri) => (
                            <tr key={ri}>
                              {r.map((v, ci) => (
                                <td key={ci} className={typeof v === 'number' && ci > 0 ? 'num' : undefined}>
                                  {formatCell(v, m.answer!.table!.columns[ci])}
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                  {m.answer?.suggestions && m.answer.suggestions.length > 0 && (
                    <div className="chips" style={{ marginTop: 10 }}>
                      {m.answer.suggestions.map((s) => (
                        <button key={s} className="chip" onClick={() => ask(s)}>
                          {s}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
                {m.answer && m.answer.intent !== 'help' && m.answer.intent !== 'unknown' && (
                  <div className="msg-meta">
                    {m.answer.source === 'ollama' ? <Cpu size={12} /> : <Database size={12} />}
                    {m.answer.source === 'ollama' ? 'Computed from your data · phrased by local AI' : 'Computed from your data'}
                  </div>
                )}
              </div>
            ),
          )}
          {busy && (
            <div className="msg msg-bot" role="status">
              <div className="bubble row" style={{ width: 'fit-content' }}>
                <span className="spinner" aria-hidden /> <span className="small muted">Looking that up…</span>
              </div>
            </div>
          )}
        </div>
        <form className="chat-input" onSubmit={submit}>
          <label htmlFor="ask" className="sr-only">
            Ask a question
          </label>
          <input
            id="ask"
            ref={inputRef}
            className="input"
            placeholder="e.g. Which products will run out before their next delivery?"
            value={input}
            maxLength={500}
            onChange={(e) => setInput(e.target.value)}
            autoComplete="off"
          />
          <Button type="submit" variant="primary" icon={<SendHorizontal size={16} />} disabled={input.trim().length < 2} loading={busy}>
            Ask
          </Button>
        </form>
      </div>
    </Page>
  );
}
