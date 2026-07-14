import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { sendMessage } from './chatService';
import type { ChatMessage } from '../types/chat';

/**
 * Build a fake fetch Response whose body reader honors an AbortSignal,
 * mirroring how the real Fetch/ReadableStream rejects with AbortError
 * when the request is aborted (before start or mid-stream).
 */
function makeFetchMock(chunks: string[]) {
  const encoder = new TextEncoder();
  return vi.fn(async (_url: string, opts: any) => {
    const signal: AbortSignal | undefined = opts?.signal;
    if (signal?.aborted) {
      throw new DOMException('The operation was aborted.', 'AbortError');
    }
    let i = 0;
    const reader = {
      read: async () => {
        if (signal?.aborted) {
          throw new DOMException('The operation was aborted.', 'AbortError');
        }
        if (i >= chunks.length) return { done: true, value: undefined };
        const value = encoder.encode(chunks[i++]);
        return { done: false, value };
      },
      releaseLock: vi.fn(),
    };
    return {
      ok: true,
      body: { getReader: () => reader },
    } as unknown as Response;
  });
}

const sse = (event: string, data: unknown) =>
  `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;

const MESSAGES: ChatMessage[] = [{ role: 'user', content: 'hi' } as ChatMessage];

describe('sendMessage abort handling', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', makeFetchMock([sse('claude_event', { type: 'message_start' })]));
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('rejects with AbortError and never calls onEvent when the signal is already aborted', async () => {
    const controller = new AbortController();
    controller.abort();
    const onEvent = vi.fn();

    await expect(
      sendMessage(MESSAGES, onEvent, { signal: controller.signal })
    ).rejects.toMatchObject({ name: 'AbortError' });

    expect(onEvent).not.toHaveBeenCalled();
  });

  it('stops emitting events and rejects with AbortError when aborted mid-stream', async () => {
    // Two events; aborting in the first callback must prevent the second.
    vi.stubGlobal(
      'fetch',
      makeFetchMock([
        sse('claude_event', { type: 'message_start' }),
        sse('claude_event', { type: 'content_block_delta', delta_type: 'text', text: 'should not arrive' }),
      ])
    );

    const controller = new AbortController();
    const onEvent = vi.fn(() => {
      controller.abort();
    });

    await expect(
      sendMessage(MESSAGES, onEvent, { signal: controller.signal })
    ).rejects.toMatchObject({ name: 'AbortError' });

    expect(onEvent).toHaveBeenCalledTimes(1);
  });

  it('passes the signal through to fetch', async () => {
    const fetchMock = makeFetchMock([sse('done', { conversation_id: 'x' })]);
    vi.stubGlobal('fetch', fetchMock);
    const controller = new AbortController();

    await sendMessage(MESSAGES, vi.fn(), { signal: controller.signal });

    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining('/api/chat/message'),
      expect.objectContaining({ signal: controller.signal })
    );
  });
});
