import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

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

export default function ChatAnswerMarkdown({ content, sources, openSource }) {
  return (
    <div className="answer-markdown break-words text-sm leading-7 text-ink">
      <Markdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[[rehypeSourceCitations, { sources }]]}
        skipHtml
        disallowedElements={['a', 'img', 'input']}
        unwrapDisallowed
        components={{
          h1: ({ children }) => <h2>{children}</h2>,
          h2: ({ children }) => <h3>{children}</h3>,
          h3: ({ children }) => <h4>{children}</h4>,
          table: ({ children }) => <div className="overflow-x-auto"><table>{children}</table></div>,
          span: ({ node, children }) => {
            const source = sources.get(node?.properties?.dataSourceId)
            if (!source) return <span>{children}</span>
            return (
              <button type="button" title={source.filename} aria-label={`Open ${source.filename}, page ${source.page_number}`}
                className="citation align-baseline hover:underline" onClick={() => openSource(source)}>
                p. {source.page_number}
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
