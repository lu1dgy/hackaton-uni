// Mapzen Terrain Tiles via AWS Open Data. Source credits and terms:
// https://github.com/tilezen/joerd/blob/master/docs/attribution.md
(() => {
  'use strict';
  const root = 'https://s3.amazonaws.com/elevation-tiles-prod/terrarium/';
  const limit = Math.atan(Math.sinh(Math.PI)) * 180 / Math.PI;
  const mercatorY = lat => (1 - Math.asinh(Math.tan(lat * Math.PI / 180)) / Math.PI) / 2;
  const cache = new Map();

  async function tile(key, signal) {
    if (cache.has(key)) return cache.get(key);
    const response = await fetch(root + key + '.png', {signal, credentials: 'omit'});
    if (!response.ok) throw new Error('Terrain tile ' + key + ' returned HTTP ' + response.status);
    const image = await createImageBitmap(await response.blob(), {colorSpaceConversion: 'none'});
    try {
      signal.throwIfAborted();
      if (image.width !== 256 || image.height !== 256) throw new Error('Unexpected terrain tile size');
      const canvas = document.createElement('canvas');
      canvas.width = canvas.height = 256;
      const ctx = canvas.getContext('2d', {willReadFrequently: true});
      ctx.drawImage(image, 0, 0);
      const rgba = ctx.getImageData(0, 0, 256, 256).data;
      const meters = new Float32Array(256 * 256);
      for (let i = 0, j = 0; i < meters.length; i++, j += 4) {
        const h = rgba[j] * 256 + rgba[j + 1] + rgba[j + 2] / 256 - 32768;
        if (rgba[j + 3] !== 255 || h < -12000 || h > 9500) throw new Error('Invalid terrain data in ' + key);
        meters[i] = h;
      }
      cache.set(key, meters);
      if (cache.size > 32) cache.delete(cache.keys().next().value);
      return meters;
    } finally {
      image.close();
    }
  }

  // Inclusive lon/lat bounds. Return a north-to-south grid in integer metres.
  window.loadElevation = async function loadElevation({west, south, east, north}, signal) {
    signal?.throwIfAborted();
    const span = east - west + (east < west ? 360 : 0);
    if (![west, south, east, north].every(Number.isFinite) || span <= 0 || span > 360 ||
        south >= north || south < -limit || north > limit) {
      throw new RangeError('Invalid terrain bounds or outside Web Mercator coverage (±85.0511°)');
    }
    // Aim for ~512 source pixels on the longer side. At most 4 × 4 tiles.
    const extent = Math.max(span / 360, mercatorY(south) - mercatorY(north));
    const z = Math.max(0, Math.min(15, Math.round(Math.log2(2 / extent))));
    const count = 2 ** z, size = 256 * count;
    const left = (west + 180) % 360;
    const X = col => size * (left + span * col / 256) / 360 - 0.5;
    const Y = row => Math.max(0, Math.min(size - 1,
      size * mercatorY(north - (north - south) * row / 256) - 0.5));
    const x0 = Math.floor(X(0) / 256), x1 = Math.floor((X(256) + 1) / 256);
    const y0 = Math.floor(Y(0) / 256), y1 = Math.min(count - 1, Math.floor((Y(256) + 1) / 256));
    const tiles = new Map();
    // Wrap only the request address. Grid coordinates continue across ±180°.
    const id = (x, y) => y * count + (x % count + count) % count;
    for (let y = y0; y <= y1; y++) {
      for (let x = x0; x <= x1; x++) tiles.set(id(x, y), null);
    }
    const keys = [...tiles.keys()];
    const controller = new AbortController();
    const cancel = () => controller.abort(signal.reason);
    signal?.addEventListener('abort', cancel, {once: true});
    const timer = setTimeout(() => controller.abort(new DOMException('Terrain request timed out', 'TimeoutError')), 12000);
    async function worker() {
      while (keys.length) {
        controller.signal.throwIfAborted();
        const address = keys.pop();
        const key = [z, address % count, Math.floor(address / count)].join('/');
        tiles.set(address, await tile(key, controller.signal));
      }
    }
    try {
      await Promise.all(Array.from({length: Math.min(4, keys.length)}, worker));
      controller.signal.throwIfAborted();
    } catch (error) {
      controller.abort(error);
      throw controller.signal.reason;
    } finally {
      clearTimeout(timer);
      signal?.removeEventListener('abort', cancel);
    }

    function read(x, y) {
      const block = tiles.get(id(x >> 8, y >> 8));
      return block[(y & 255) * 256 + (x & 255)];
    }
    const result = new Int16Array(257 * 257);
    for (let row = 0; row <= 256; row++) {
      const y = Y(row), a = Math.floor(y), b = Math.min(a + 1, size - 1), v = y - a;
      for (let col = 0; col <= 256; col++) {
        const x = X(col), l = Math.floor(x), u = x - l;
        const top = (1 - u) * read(l, a) + u * read(l + 1, a);
        const bottom = (1 - u) * read(l, b) + u * read(l + 1, b);
        result[row * 257 + col] = Math.round((1 - v) * top + v * bottom);
      }
    }
    return result;
  };

  // Optional display-only despiking for live meshes. Some source tiles contain
  // isolated values thousands of metres above or below their shoreline.
  window.cleanTerrain = function cleanTerrain(dem, {west, east, south, north}) {
    const span = east - west + (east < west ? 360 : 0);
    const step = 111320 / 256 * Math.max(north - south, span * Math.cos((north + south) * Math.PI / 360));
    const threshold = Math.max(120, Math.min(450, step * 0.65));
    const result = dem.slice(), samples = new Int16Array(24);
    cells: for (let i = 0; i < dem.length; i++) {
      const row = Math.floor(i / 257), col = i % 257, height = dem[i];
      const required = row === 0 || row === 256 || col === 0 || col === 256 ? 2 : 3;
      let count = 0, peers = 0;
      for (let y = Math.max(0, row - 2); y <= Math.min(256, row + 2); y++) {
        for (let x = Math.max(0, col - 2); x <= Math.min(256, col + 2); x++) {
          const j = y * 257 + x;
          if (j === i) continue;
          // Keep ridges, cliffs and depressions supported by nearby samples.
          if (Math.abs(height - dem[j]) < threshold * 0.65 && ++peers >= required) continue cells;
          samples[count++] = dem[j];
        }
      }
      const sorted = samples.subarray(0, count).sort();
      const trim = Math.floor(count * 0.18);
      if (height < sorted[trim] - threshold || height > sorted[count - 1 - trim] + threshold) {
        result[i] = Math.round((sorted[count >> 1] + sorted[(count - 1) >> 1]) / 2);
      }
    }
    return result;
  };
})();
