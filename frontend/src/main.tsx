import { useRef, useState } from 'react'
import type { ChangeEvent, FormEvent } from 'react'
import { createRoot } from 'react-dom/client'
import './style.css'

const examples = [
  'What does this document cover?',
  'What deadlines does it mention?',
  'Are there any exceptions?',
]

const maxDocumentBytes = 50_000
const maxQuestionLength = 2_000

type Exchange = { question: string; answer: string; model: string }

function App() {
  const [source, setSource] = useState<File | null>(null)
  const [question, setQuestion] = useState('')
  const [exchanges, setExchanges] = useState<Exchange[]>([])
  const [documentError, setDocumentError] = useState('')
  const [answerError, setAnswerError] = useState('')
  const [pending, setPending] = useState(false)
  const input = useRef<HTMLTextAreaElement>(null)

  function selectDocument(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    if (!/\.(txt|md)$/i.test(file.name)) {
      setDocumentError('Choose a .txt or .md document.')
      return
    }
    if (file.size === 0 || file.size > maxDocumentBytes) {
      setDocumentError('Choose a nonempty document up to 50 KB.')
      return
    }
    setDocumentError('')
    setAnswerError('')
    setSource(file)
    setExchanges([])
  }

  async function ask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const text = question.trim()
    if (!text || !source || pending) return
    setPending(true)
    setAnswerError('')

    try {
      const document = await source.text()
      if (!document.trim()) {
        setAnswerError('The attached document has no text.')
        return
      }

      const response = await fetch('/api/ask', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: text, document }),
      })
      const result = await response.json().catch(() => null)
      if (!response.ok || typeof result?.answer !== 'string' || typeof result?.model !== 'string') {
        setAnswerError(typeof result?.detail === 'string'
          ? result.detail
          : 'Could not get an answer. Check that the backend is running and try again.')
        return
      }

      setExchanges((previous) => [...previous, { question: text, answer: result.answer, model: result.model }])
      setQuestion('')
    } catch {
      setAnswerError('Could not read the document or reach the backend. Try again.')
    } finally {
      setPending(false)
    }
  }

  return (
    <>
      <header className="topbar">
        <div className="brand"><span className="mark" aria-hidden="true">↻</span> EvalLoop</div>
        <span className="workspace">Document workspace</span>
      </header>
      <main>
        <div className="heading">
          <h1>Document Q&amp;A</h1>
          <p>Ask questions about a source document.</p>
        </div>
        <div className="layout">
          <aside className="panel source" aria-labelledby="sources-heading">
            <h2 id="sources-heading">Source document</h2>
            {source ? (
              <div className="source-file">
                <span>{source.name}</span>
                <button type="button" disabled={pending} onClick={() => {
                  setSource(null)
                  setExchanges([])
                  setDocumentError('')
                  setAnswerError('')
                }}>Remove</button>
              </div>
            ) : <p>Add a document to use as the source for your questions.</p>}
            <label className="upload" aria-disabled={pending}>
              <span aria-hidden="true">↑</span> {source ? 'Replace document' : 'Add document'}
              <input type="file" accept=".txt,.md" disabled={pending} onChange={selectDocument} />
            </label>
            <small>Plain text or Markdown, up to 50 KB</small>
            {documentError && <p role="alert">{documentError}</p>}
          </aside>
          <section className="panel conversation" aria-labelledby="conversation-heading">
            <div className="conversation-header">
              <h2 id="conversation-heading">Conversation</h2>
              <span className="status"><span aria-hidden="true" />{source ? 'Source attached' : 'No source attached'}</span>
            </div>
            <div className="messages" aria-live="polite">
              {exchanges.length ? exchanges.map((exchange, index) => (
                <div className="exchange" key={index}>
                  <div className="message"><p>{exchange.question}</p></div>
                  <div className="message answer">
                    <small>{exchange.model}</small>
                    <p>{exchange.answer}</p>
                  </div>
                </div>
              )) : (
                <div className="empty">
                  <span className="question-icon" aria-hidden="true">?</span>
                  <h3>Ask your first question</h3>
                  <div className="examples">
                    {examples.map((example) => (
                      <button type="button" key={example} disabled={pending} onClick={() => { setQuestion(example); input.current?.focus() }}>{example}</button>
                    ))}
                  </div>
                </div>
              )}
            </div>
            <form className="composer" onSubmit={ask}>
              <label htmlFor="question">Your question</label>
              <div className="input-row">
                <textarea id="question" ref={input} rows={2} maxLength={maxQuestionLength} readOnly={pending} placeholder="Ask about your document…" value={question} onChange={(event) => setQuestion(event.target.value)} />
                <button type="submit" disabled={pending || !source || !question.trim()}>
                  {pending ? 'Asking…' : <>Ask <span aria-hidden="true">↑</span></>}
                </button>
              </div>
              {source ? <small>The document and question are sent to Claude.</small>
                : <small>Attach a source to submit a question.</small>}
              {pending && <p className="request-status" role="status">Waiting for Claude’s answer…</p>}
              {answerError && <p className="request-error" role="alert">{answerError}</p>}
            </form>
          </section>
        </div>
      </main>
    </>
  )
}

createRoot(document.getElementById('root')!).render(<App />)
