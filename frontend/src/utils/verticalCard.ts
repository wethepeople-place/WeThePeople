// Render text only. Embedded third-party photos, audio and video stay on their source sites.
export function drawCard(canvas: HTMLCanvasElement, text: string, host: string, progress = 1) {
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('Canvas unavailable');
  const gold = '#fac449';
  const bg = ctx.createLinearGradient(0, 0, 850, 1920);
  bg.addColorStop(0, '#172e50');
  bg.addColorStop(1, '#080e19');
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, 1080, 1920);
  ctx.strokeStyle = '#ffffff12';
  ctx.lineWidth = 3;
  for (let i = 0; i < 12; i++) {
    ctx.beginPath();
    ctx.arc(1070, 40, 190 + i * 39 + progress * 48, 0, Math.PI * 2);
    ctx.stroke();
  }
  const brand = host === 'wethepeople.place' ? 'WeThePeople' : 'PoliticsGram';
  ctx.fillStyle = gold;
  ctx.font = 'bold 54px Arial';
  ctx.fillText(brand, 88, 290);
  ctx.fillRect(88, 354, 136, 10);
  const words = text.trim().split(/\s+/);
  let size = 92;
  let lines: string[] = [];
  for (; size >= 44; size -= 4) {
    ctx.font = 'bold ' + size + 'px Arial';
    lines = [];
    let line = '';
    for (const word of words) {
      const next = line ? line + ' ' + word : word;
      if (ctx.measureText(next).width <= 840) { line = next; continue; }
      if (line) lines.push(line);
      line = '';
      for (const char of word) {
        if (ctx.measureText(line + char).width > 840) { lines.push(line); line = ''; }
        line += char;
      }
    }
    if (line) lines.push(line);
    if (lines.length * size * 1.18 <= 940 || size === 44) break;
  }
  ctx.fillStyle = '#ffffff';
  const lineHeight = size * 1.18;
  lines.forEach((line, i) => ctx.fillText(line, 88, 944 + (i - (lines.length - 1) / 2) * lineHeight, 840));
  ctx.fillStyle = '#334965';
  ctx.fillRect(88, 1504, 840, 5);
  ctx.fillStyle = gold;
  ctx.fillRect(88, 1504, 840 * progress, 5);
  ctx.font = 'bold 40px Arial';
  ctx.fillText(host, 88, 1598);
}

export async function exportCard(canvas: HTMLCanvasElement, text: string, host: string, video: boolean, signal: AbortSignal) {
  if (!video) return new Promise<Blob>((resolve, reject) =>
    canvas.toBlob(blob => blob ? resolve(blob) : reject(new Error('Image unavailable')), 'image/jpeg', 0.94));
  const { Output, BufferTarget, Mp4OutputFormat, CanvasSource } = await import('mediabunny');
  signal.throwIfAborted();
  const target = new BufferTarget();
  const output = new Output({ format: new Mp4OutputFormat(), target });
  const source = new CanvasSource(canvas, { codec: 'avc', bitrate: 3_000_000 });
  output.addVideoTrack(source, { frameRate: 24 });
  await output.start();
  try {
    const frames = 12 * 24;
    for (let i = 0; i < frames; i++) {
      signal.throwIfAborted();
      drawCard(canvas, text, host, i / (frames - 1));
      await source.add(i / 24, 1 / 24);
    }
    await output.finalize();
    return new Blob([target.buffer!], { type: 'video/mp4' });
  } catch (error) {
    await output.cancel();
    throw error;
  } finally {
    drawCard(canvas, text, host);
  }
}
