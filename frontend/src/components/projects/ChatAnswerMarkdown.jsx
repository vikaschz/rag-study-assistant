import { label } from '../sourceLabel.js'
import { useEffect, useRef, useState } from 'react'
import remarkMath from 'remark-math'
import rehypeKatex from 'rehype-katex'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

function CodeBlock({ children }) {
  const code = useRef(null)
  const timer = useRef(null)
  const [feedback, setFeedback] = useState('Copy')
  useEffect(() => () => clearTimeout(timer.current), [])

  async function copy() {
    try {
      await navigator.clipboard.writeText(code.current.textContent)
      setFeedback('Copied')
    } catch {
      setFeedback('Copy failed. Select the code manually.')
    }
    clearTimeout(timer.current)
    timer.current = setTimeout(() => setFeedback('Copy'), 2500)
  }

  return (
    <div>
      <button className="mb-1 text-xs font-semibold text-brand-800" type="button" onClick={copy} aria-live="polite">{feedback}</button>
      <pre ref={code}>{children}</pre>
    </div>
  )
}

function rehypeSourceCitations({ sources }) {
  function visit(node) {
    if (!node.children || ['a', 'pre', 'code'].includes(node.tagName)) return
    node.children = node.children.flatMap((child) => {
      if (child.type !== 'text') {
        visit(child)
        return [child]
      }
      return child.value.split(/(\[S\d+\])/g).filter(Boolean).map((part) => {
        const id = part.slice(1, -1)
        if (/^\[S\d+\]$/.test(part) && sources.has(id)) {
          return {
            type: 'element', tagName: 'span', properties: { dataSourceId: id }, children: [],
          }
        }
        return { type: 'text', value: part }
      })
    })
  }

  return visit
}

export default function ChatAnswerMarkdown({ content, sources = new Map(), multiple, openSource }) {
  return (
    <div className="answer-markdown break-words text-sm leading-7 text-ink">
      <Markdown
        remarkPlugins={[remarkGfm, remarkMath]}
        rehypePlugins={[[rehypeSourceCitations, { sources }], rehypeKatex]}
        skipHtml
        disallowedElements={['a', 'img', 'input']}
        unwrapDisallowed
        components={{
          pre: CodeBlock,
          h1: ({ children }) => <h2>{children}</h2>,
          h2: ({ children }) => <h3>{children}</h3>,
          h3: ({ children }) => <h4>{children}</h4>,
          table: ({ children }) => <div className="overflow-x-auto"><table>{children}</table></div>,
          span: ({ node, children, ...props }) => {
            const source = sources.get(node?.properties?.dataSourceId)
            if (!source) return <span {...props}>{children}</span>
            return (
              <button type="button" title={source.filename} aria-label={`Open ${source.filename}, ${label(source)}`}
                className="citation max-w-full align-baseline hover:underline" onClick={() => openSource(source)}>
                {multiple && <span className="max-w-[12ch] truncate">{source.filename}</span>}
                {multiple && ' · '}{label(source, true)}
              </button>
            )
          },
        }}
      >
        {content}
      </Markdown>
    </div>
  )
}
