const images = new Map();
const fonts = new Map();

function assetPath(folder, name) {
  return `/assets/${folder}/${encodeURIComponent(name)}`;
}

function fontFamily(name, repaint) {
  if (!fonts.has(name)) {
    const family = `countdown-${fonts.size}`;
    const font = new FontFace(family, `url("${assetPath('fonts', name)}")`);
    fonts.set(name, family);
    document.fonts.add(font);
    font.load().then(repaint, () => {});
  }
  return fonts.get(name);
}

function logoImage(name, repaint) {
  if (!images.has(name)) {
    const image = new Image();
    image.onload = repaint;
    image.src = assetPath('logos', name);
    images.set(name, image);
  }
  return images.get(name);
}

function curve(name, p) {
  if (name === 'ease-in') return p * p;
  if (name === 'ease-out') return 1 - (1 - p) ** 2;
  if (name === 'smoothstep') return p * p * (3 - 2 * p);
  return p;
}

export function drawPreview(canvas, cfg, position, duration, background, repaint) {
  if (!cfg.width || !cfg.height || !cfg.fps) return;
  const scale = 720 / Math.max(cfg.width, cfg.height);
  const w = canvas.width = Math.max(1, Math.round(cfg.width * scale));
  const h = canvas.height = Math.max(1, Math.round(cfg.height * scale));
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#000';
  ctx.fillRect(0, 0, w, h);
  if (background?.complete && background.naturalWidth) {
    const fit = Math.min(w / background.naturalWidth, h / background.naturalHeight);
    const bw = background.naturalWidth * fit;
    const bh = background.naturalHeight * fit;
    ctx.globalAlpha = cfg.background_start + (1 - cfg.background_start) * curve(cfg.background_curve, position);
    ctx.drawImage(background, (w - bw) / 2, (h - bh) / 2, bw, bh);
    ctx.globalAlpha = 1;
  }
  const frames = Math.max(2, Math.ceil((duration ?? 0) * cfg.fps));
  const frame = Math.round(position * (frames - 1));
  const seconds = frame === frames - 1 ? 0 : Math.ceil((frames - frame) / cfg.fps);
  const clock = [Math.floor(seconds / 60), seconds % 60].map(n => String(n).padStart(2, '0')).join(':');
  function text(layer, value) {
    ctx.font = `${Math.max(1, h * layer.size)}px "${fontFamily(layer.font, repaint)}", sans-serif`;
    ctx.fillStyle = layer.color;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.shadowColor = '#000b';
    ctx.shadowOffsetX = ctx.shadowOffsetY = 2 * scale;
    ctx.fillText(value, layer.x * w, layer.y * h);
    ctx.shadowOffsetX = ctx.shadowOffsetY = 0;
  }
  text(cfg.countdown, duration ? clock : '00:00');
  if (cfg.heading.text) text(cfg.heading, cfg.heading.text);
  for (const [corner, logo] of Object.entries(cfg.logos)) {
    if (!logo.file) continue;
    const image = logoImage(logo.file, repaint);
    if (!image.complete || !image.naturalWidth) continue;
    const margin = Math.min(w, h) * logo.margin;
    const fit = Math.min(w * logo.width / image.naturalWidth, (h - 2 * margin) / image.naturalHeight);
    const lw = image.naturalWidth * fit;
    const lh = image.naturalHeight * fit;
    ctx.drawImage(image, corner.endsWith('left') ? margin : w - lw - margin,
      corner.startsWith('top') ? margin : h - lh - margin, lw, lh);
  }
}
