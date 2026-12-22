export function parseSseBuffer(buffer, flush = false) {
  const frames = buffer.replace(/\r\n/g, '\n').split('\n\n');
  const completeFrames = flush ? frames : frames.slice(0, -1);
  const remainder = flush ? '' : frames[frames.length - 1];
  const events = [];

  for (const frame of completeFrames) {
    const data = frame
      .split('\n')
      .filter((line) => line.startsWith('data:'))
      .map((line) => line.slice(5).trimStart())
      .join('\n');
    if (data) events.push(JSON.parse(data));
  }

  return { events, remainder };
}
