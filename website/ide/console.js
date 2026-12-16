// A write may stop between the CR and LF of a Windows newline. Keep the
// pending return on its own output span so Clear, a new run or a stream
// change cannot erase earlier messages.
const pendingReturns = new WeakSet();

export function appendOutput(span, text) {
  if (!text) return;
  if (pendingReturns.delete(span)) text = "\r" + text;
  if (text.endsWith("\r")) {
    pendingReturns.add(span);
    text = text.slice(0, -1);
  }
  if (!text) return;
  if (!text.includes("\r")) {
    span.textContent += text;
    return;
  }

  // tqdm redraws its current line with a bare carriage return. Preserve
  // completed lines and discard the previous bar, including any longer tail.
  const parts = text.replaceAll("\r\n", "\n").split("\r");
  let output = span.textContent + parts[0];
  for (let i = 1; i < parts.length; i++) {
    output = output.slice(0, output.lastIndexOf("\n") + 1) + parts[i];
  }
  span.textContent = output;
}
