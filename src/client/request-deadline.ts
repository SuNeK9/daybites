// Embedded browsers can support AbortController without AbortSignal.any or timeout.
// Keep the deadline active until the response body has been read.
export async function withDeadline<T>(
  ms: number,
  task: (signal: AbortSignal) => Promise<T>,
  cancel?: AbortSignal | null,
): Promise<T> {
  const controller = new AbortController();
  const stop = () => controller.abort();
  let expired = false;
  if (cancel?.aborted) throw new DOMException("Cancelled", "AbortError");
  cancel?.addEventListener("abort", stop, { once: true });
  const timer = setTimeout(() => {
    expired = true;
    stop();
  }, ms);
  try {
    return await task(controller.signal);
  } catch (error) {
    if (expired) throw new DOMException("Timeout", "TimeoutError");
    throw error;
  } finally {
    clearTimeout(timer);
    cancel?.removeEventListener("abort", stop);
  }
}
