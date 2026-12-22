import test from 'node:test';
import assert from 'node:assert/strict';
import { parseSseBuffer } from '../src/chatStream.js';

test('parses complete events and retains a fragmented frame', () => {
  const first = parseSseBuffer('data: {"text":"hello"}\n\ndata: {"do');

  assert.deepEqual(first.events, [{ text: 'hello' }]);
  assert.equal(first.remainder, 'data: {"do');
});

test('flushes a final event even without the SSE blank-line terminator', () => {
  const result = parseSseBuffer('data: {"done":true}', true);

  assert.deepEqual(result.events, [{ done: true }]);
  assert.equal(result.remainder, '');
});
