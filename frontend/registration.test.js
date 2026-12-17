import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createElement as h } from 'react'
import { act, create } from 'react-test-renderer'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { createServer } from 'vite'

test('registration waits for verification, rotates the code and opens the dashboard', async t => {
  const server = await createServer({ server: { middlewareMode: true, hmr: false, ws: false }, optimizeDeps: { noDiscovery: true } })
  let tree, stored, tick
  try {
    const { default: Register } = await server.ssrLoadModule('/src/pages/Register.jsx')
    const { default: VerifyEmail } = await server.ssrLoadModule('/src/pages/VerifyEmail.jsx')
    const { AuthProvider } = await server.ssrLoadModule('/src/context/AuthContext.jsx')
    const { default: api } = await server.ssrLoadModule('/src/api/axios.js')
    globalThis.window = Object.assign(new EventTarget(), {
      localStorage: { getItem: () => stored, setItem: (_, value) => { stored = value }, removeItem: () => { stored = null } },
    })
    let now = Date.now()
    t.mock.method(Date, 'now', () => now)
    t.mock.method(globalThis, 'setInterval', callback => { tick = callback })
    const requests = []
    api.defaults.adapter = async config => {
      if (config.url === '/api/auth/me') return { data: { id: 'verified' } }
      const body = JSON.parse(config.data)
      requests.push([config.url, body])
      if (config.url.endsWith('/verify')) {
        if (body.otp !== '012345') throw { response: { status: 400, data: { detail: 'Incorrect code.' } } }
        return { data: { access_token: 'verified-jwt' } }
      }
      return { data: { registration_id: 'challenge', expires_in: 300, resend_in: 60 } }
    }
    await act(async () => {
      tree = create(h(MemoryRouter, { initialEntries: ['/register'], future: { v7_startTransition: true, v7_relativeSplatPath: true } },
        h(AuthProvider, null, h(Routes, null,
          h(Route, { path: '/register', element: h(Register) }),
          h(Route, { path: '/verify-email', element: h(VerifyEmail) }),
          h(Route, { path: '/dashboard', element: h('p', null, 'Dashboard') }),
        ))))
    })
    const fill = (id, value) => act(() => tree.root.findByProps({ id }).props.onChange({ target: { value } }))
    const submit = () => act(async () => tree.root.findByType('form').props.onSubmit({ preventDefault() {} }))
    fill('name', 'Alex Rivera')
    fill('register-email', 'alex@example.com')
    fill('register-password', 'test-password')
    fill('confirm-password', 'other-password')
    await submit()
    assert.equal(requests.length, 0)
    fill('confirm-password', 'test-password')
    await submit()
    assert.deepEqual(requests[0], ['/api/auth/register', { name: 'Alex Rivera', email: 'alex@example.com', password: 'test-password' }])
    assert.equal(stored, undefined)
    const resend = () => tree.root.findByProps({ type: 'button' })
    assert.equal(resend().props.disabled, true)
    assert.match(resend().children[0], /60s/)
    now += 300000
    act(() => tick())
    assert.match(JSON.stringify(tree.toJSON()), /expired/)
    assert.equal(tree.root.findAllByProps({ id: 'otp' }).length, 0)
    await act(async () => tree.root.findByProps({ href: '/register' }).props.onClick({
      button: 0, preventDefault() {}, defaultPrevented: false,
    }))
    fill('name', 'Alex Rivera')
    fill('register-email', 'alex@example.com')
    fill('register-password', 'test-password')
    fill('confirm-password', 'test-password')
    await submit()
    assert.equal(stored, undefined)
    now += 60000
    act(() => tick())
    assert.equal(resend().props.disabled, false)
    await act(async () => resend().props.onClick())
    assert.deepEqual(requests[2], ['/api/auth/register/resend', { registration_id: 'challenge' }])
    assert.equal(resend().props.disabled, true)
    fill('otp', '111111')
    await submit()
    assert.match(JSON.stringify(tree.toJSON()), /Incorrect code/)
    assert.equal(stored, undefined)
    fill('otp', '012345')
    await submit()
    assert.deepEqual(requests[4], ['/api/auth/register/verify', { registration_id: 'challenge', otp: '012345' }])
    assert.equal(stored, 'verified-jwt')
    assert.deepEqual(tree.toJSON().children, ['Dashboard'])
  } finally {
    act(() => tree?.unmount())
    delete globalThis.window
    await server.close()
  }
})
