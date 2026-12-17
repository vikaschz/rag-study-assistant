import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'

test('math, adjacent citations and literal code', async () => {
  const server = await createServer({ server: { middlewareMode: true, hmr: false }, optimizeDeps: { noDiscovery: true } })
  try {
    const { default: Answer } = await server.ssrLoadModule('/src/components/projects/ChatAnswerMarkdown.jsx')
    const html = renderToStaticMarkup(createElement(Answer, {
      content: '**Math** $x^2$ [S1][S2]\n\n$$\ny=1\n$$\n\n```js\na < b // [S1]\n```',
      sources: new Map(['S1', 'S2'].map(id => [id, { filename: 'doc.pdf', page_number: 2 }])),
    }))
    assert.match(html, /<strong>Math<\/strong>/)
    assert.equal(html.match(/class="katex"/g).length, 2)
    assert.match(html, /katex-display/)
    assert.equal(html.match(/aria-label="Open doc.pdf/g).length, 2)
    assert.match(html, /Copy<\/button>/)
    assert.match(html, /a &lt; b \/\/ \[S1\]/)
  } finally {
    await server.close()
  }
})
