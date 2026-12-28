// Archival EOX basemaps only. The nine dots mark requested OLCI sample positions.
(() => {
  'use strict';
  let current;

  function clear() {
    current?.controller.abort();
    current?.frame.remove();
    current = null;
  }

  function bounds(lat, lon, width) {
    const dx = width / (2 * 111320 * Math.cos(lat * Math.PI / 180));
    const dy = width / (4 * 111320);
    return {west: lon - dx, east: lon + dx, south: lat - dy, north: lat + dy};
  }

  async function background({id, lat, lon}, signal) {
    if (id && /^[a-z0-9-]+$/.test(id)) {
      const path = 'assets/coastal/' + id + '.jpg';
      const image = new Image();
      image.src = window.bundle?.[path] || path;
      try {
        await image.decode();
        // AlgaDoc-maps.py stores WMS frames at 12.5 m/px in a 2:1 ratio.
        if (image.naturalWidth === 2 * image.naturalHeight)
          return {image, width: image.naturalWidth * 12.5};
      } catch { /* Try the same provider remotely when a saved frame is missing. */ }
    }
    const width = 12000;
    const {image} = await window.loadImagery(bounds(lat, lon, width), 960, 480, signal);
    return {image, width};
  }

  function guides(width) {
    const step = 360 * 400 / width;
    const dots = [];
    for (let i = -1; i <= 1; i++) {
      for (let j = -1; j <= 1; j++) {
        dots.push(`<circle cx="${i * step}" cy="${j * step}" r="2.1"/>`);
      }
    }
    return `<svg aria-hidden="true" viewBox="0 0 360 180" preserveAspectRatio="none"
        style="position:absolute;inset:0;width:100%;height:100%;pointer-events:none;color:#f7f4e9;filter:drop-shadow(0 1px 2px #050b10)">
      <g transform="translate(180 90)">
        <rect x="${-1.5 * step}" y="${-1.5 * step}" width="${3 * step}" height="${3 * step}" stroke="currentColor" fill="none" stroke-width="1"/>
        <g fill="currentColor" stroke="#050b10" stroke-width=".65">${dots.join('')}</g>
      </g>
      <g fill="currentColor" stroke="none" style="font:500 10px var(--mono,monospace)">
        <text x="19" y="18" text-anchor="middle">N</text>
        <path d="M19 21l-4 13 4-3 4 3Z"/>
        <text x="12" y="160">2 km</text>
      </g>
      <path stroke="currentColor" fill="none" stroke-width="1.4" d="M12 165v4h${360 * 2000 / width}v-4"/>
    </svg>`;
  }

  async function show(container, site, onSelect) {
    clear();
    const frame = document.createElement('div');
    const controller = new AbortController();
    current = {frame, controller};
    frame.style.cssText = 'position:relative;overflow:hidden;width:100%;aspect-ratio:2/1;display:grid;place-items:center;background:#0b222d;color:#f7f4e9;font-size:13px';
    frame.textContent = 'Loading basemap…';
    container.append(frame);
    try {
      const {lat, lon} = site;
      const {image, width} = await background(site, controller.signal);
      if (controller.signal.aborted) return;
      image.draggable = false;
      image.style.cssText = 'position:absolute;inset:0;display:block;width:100%;height:100%;touch-action:auto';
      image.setAttribute('role', 'img');
      image.setAttribute('aria-label', 'North-up archival basemap. Nine target positions 400 m apart around ' + lat + ', ' + lon + '.');
      if (onSelect) {
        const {west, east, south, north} = bounds(lat, lon, width);
        image.style.cursor = 'crosshair';
        image.title = 'Select coordinates for another check';
        image.onclick = event => {
          const rect = image.getBoundingClientRect();
          const x = west + (event.clientX - rect.left) / rect.width * (east - west);
          const y = north - (event.clientY - rect.top) / rect.height * (north - south);
          onSelect(y, ((x + 540) % 360) - 180);
        };
      }
      frame.innerHTML = guides(width) +
        '<a href="https://maps.eox.at/" target="_blank" rel="noopener noreferrer" ' +
        'style="position:absolute;bottom:7px;right:8px;background:#050b10bf;padding:3px 6px;border-radius:3px;color:#f7f4e9;font:10px/1.3 var(--mono,monospace);text-decoration:none">EOX · 2016 basemap ↗</a>';
      frame.prepend(image);
    } catch {
      if (!controller.signal.aborted) frame.textContent = 'Basemap unavailable';
    }
  }

  window.AlgaDocCoastalMap = {show, clear};
})();
