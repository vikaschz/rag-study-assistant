import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createElement as h } from 'react'
import { act, create } from 'react-test-renderer'
import { MemoryRouter, Routes, Route } from 'react-router-dom'
import { GoogleOAuthProvider } from '@react-oauth/google'
import { createServer } from 'vite'

test('Google login handles cancellation and conflicts, then uses only the app JWT', async () => {
  const server = await createServer({ server: { middlewareMode: true, hmr: false, ws: false }, optimizeDeps: { noDiscovery: true } })
  let tree, callback, stored, resolveLogin
  try {
    const { default: Login } = await server.ssrLoadModule('/src/pages/Login.jsx')
    const { AuthProvider } = await server.ssrLoadModule('/src/context/AuthContext.jsx')
    const { default: api } = await server.ssrLoadModule('/src/api/axios.js')
    globalThis.document = {
      createElement: () => ({}),
      body: { appendChild: script => script.onload(), removeChild() {} },
    }
    globalThis.window = Object.assign(new EventTarget(), {
      localStorage: { getItem: () => stored, setItem: (_, value) => { stored = value }, removeItem: () => { stored = null } },
      google: { accounts: { id: { initialize: options => { callback = options.callback }, renderButton() {} } } },
    })
    const requests = []
    api.defaults.adapter = async config => {
      requests.push(config)
      if (config.url === '/api/auth/me') return { data: { id: 'student' } }
      if (requests.length === 1) throw { response: { status: 409, data: { detail: 'Use your original account.' } } }
      return new Promise(resolve => { resolveLogin = resolve })
    }
    await act(async () => {
      tree = create(h(GoogleOAuthProvider, { clientId: 'test-client' },
        h(MemoryRouter, { initialEntries: ['/login'], future: { v7_startTransition: true, v7_relativeSplatPath: true } },
          h(AuthProvider, null, h(Routes, null,
            h(Route, { path: '/login', element: h(Login) }),
            h(Route, { path: '/dashboard', element: h('p', null, 'Dashboard') }),
          )))))
    })
    const submit = () => tree.root.findByProps({ className: 'primary-button w-full py-3' })
    await act(async () => callback({}))
    assert.match(JSON.stringify(tree.toJSON()), /cancelled/)
    assert.equal(submit().props.disabled, false)
    assert.equal(requests.length, 0)
    await act(async () => callback({ credential: 'google-token' }))
    assert.match(JSON.stringify(tree.toJSON()), /Use your original account/)
    assert.equal(stored, undefined)
    await act(async () => callback({ credential: 'google-token' }))
    assert.equal(submit().props.disabled, true)
    assert.equal(requests[1].url, '/api/auth/google')
    assert.deepEqual(JSON.parse(requests[1].data), { credential: 'google-token' })
    await act(async () => resolveLogin({ data: { access_token: 'app-jwt' } }))
    assert.equal(stored, 'app-jwt')
    assert.equal(requests[2].url, '/api/auth/me')
    assert.equal(requests[2].headers.Authorization, 'Bearer app-jwt')
    assert.deepEqual(tree.toJSON().children, ['Dashboard'])
  } finally {
    act(() => tree?.unmount())
    delete globalThis.window
    delete globalThis.document
    await server.close()
  }
})
