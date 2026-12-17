import test from 'node:test'
import assert from 'node:assert/strict'
import { label, splitSource } from './sourceLabel.js'

test('Unicode code points and stale offsets', () => {
  const source = { start_char: 1, end_char: 3, excerpt: 'ab' }
  assert.deepEqual(splitSource('\u{1F600}abc', source), ['\u{1F600}', 'ab', 'c'])
  assert.deepEqual(splitSource('changed', source), ['changed'])
  assert.equal(label({ filename: 'file.pptx', page_number: 3 }), 'Slide 3')
})
