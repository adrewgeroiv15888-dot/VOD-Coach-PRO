// Limit bytes delivered by Fetch (after decompression), not the decoded protobuf heap.
const MAX_BYTES = 256 * 1024 * 1024;
const BODY_MS = 120_000;

export async function replayBody(response: Response, lifetime: AbortSignal,
  maxBytes = MAX_BYTES, timeoutMs = BODY_MS): Promise<Uint8Array> {
  const reader = response.body?.getReader();
  if (!reader) throw new Error('Пустой ответ 3D Replay. Повторите загрузку.');
  const limit = response.ok ? maxBytes : 65536;
  const tooLarge = response.ok ? '3D Replay превышает лимит 256 МиБ. Откройте 2D Replay.'
    : 'Слишком большой ответ об ошибке 3D Replay.';
  let expired = false;
  // Do not wait for underlying transport cleanup. Cancel settles outstanding reads.
  const cancel = () => { void reader.cancel().catch(() => {}); };
  const timer = setTimeout(() => { expired = true; cancel(); }, timeoutMs);
  const started = performance.now();
  lifetime.addEventListener('abort', cancel, {once:true});
  const check = () => {
    lifetime.throwIfAborted();
    if (expired || performance.now()-started >= timeoutMs)
      throw new Error('Истекло время передачи 3D Replay. Повторите загрузку или откройте 2D Replay.');
  };
  try {
    check();
    const length = response.headers.get('Content-Length');
    if (length !== null && !/^\d+$/.test(length)) throw new Error('Некорректная длина ответа 3D Replay.');
    if (Number(length) > limit) throw new Error(tooLarge);
    const encoding = response.headers.get('Content-Encoding')?.toLowerCase();
    const expected = length !== null && (!encoding || encoding === 'identity') ? Number(length) : null;
    let bytes = new Uint8Array(expected ?? 0);
    let used = 0;
    for (;;) {
      const result = await reader.read().catch(() => {
        check();
        throw new Error('Передача 3D Replay прервана. Повторите загрузку.');
      });
      check();
      if (result.done) break;
      const next = used + result.value.byteLength;
      if (next > limit) throw new Error(tooLarge);
      if (expected !== null && next > expected) throw new Error('Размер 3D Replay больше заявленного.');
      if (next > bytes.length) {
        const grown = new Uint8Array(Math.min(limit, Math.max(65536, next, bytes.length * 2)));
        grown.set(bytes);
        bytes = grown;
      }
      bytes.set(result.value, used);
      used = next;
    }
    if (expected !== null && used !== expected) throw new Error('3D Replay получен не полностью. Повторите загрузку.');
    if (!response.ok) {
      let detail;
      try { detail = JSON.parse(new TextDecoder().decode(bytes.subarray(0, used))).detail; } catch {}
      throw new Error(typeof detail === 'string' && detail || response.statusText || 'Ошибка загрузки 3D Replay.');
    }
    if (!used) throw new Error('Получен пустой 3D Replay. Повторите загрузку.');
    return bytes.subarray(0, used);
  } catch (error) {
    cancel();
    throw error;
  } finally {
    clearTimeout(timer);
    lifetime.removeEventListener('abort', cancel);
    reader.releaseLock();
  }
}
