// Archival base imagery, separate from any dated water observations.
// EOxCloudless 2016 by EOX IT Services GmbH (modified Copernicus Sentinel
// data 2016, CC BY 4.0), and NASA GIBS / ESDIS Blue Marble Next Generation.
(() => {
  'use strict';
  const sentinel = {
    source: 'EOX · Sentinel-2',
    endpoint: 'https://tiles.maps.eox.at/wms',
    layer: 's2cloudless'
  };
  const marble = {
    source: 'NASA · Blue Marble',
    endpoint: 'https://gibs.earthdata.nasa.gov/wms/epsg4326/best/wms.cgi',
    layer: 'BlueMarble_NextGeneration'
  };

  // WMS 1.1.1 uses west,south,east,north for EPSG:4326. Each request must
  // stay inside [-180,180], even when the camera has made multiple turns.
  function split(west, span, width) {
    const left = ((west + 180) % 360 + 360) % 360 - 180;
    const right = left + span;
    if (right <= 180) return [[left, right, 0, width]];
    const cut = Math.round((180 - left) / span * width);
    return [[left, 180, 0, cut], [-180, right - 360, cut, width - cut]]
      .filter(part => part[3] > 0);
  }

  // Missing scenes can be valid JPEGs. EOX also has gaps near the dateline
  // where white land silhouettes appear on its flat navy ocean mask.
  function hasDetail(image) {
    const sample = document.createElement('canvas');
    sample.width = sample.height = 32;
    const ctx = sample.getContext('2d');
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(image, 0, 0, 32, 32);
    const pixels = ctx.getImageData(0, 0, 32, 32).data;
    let white = 0, navy = 0, varied = false;
    for (let i = 0; i < pixels.length; i += 4) {
      const r = pixels[i], g = pixels[i + 1], b = pixels[i + 2];
      if (r === 255 && g === 255 && b === 255) white++;
      if (r === 24 && g === 44 && b === 77) navy++;
      if (r !== pixels[0] || g !== pixels[1] || b !== pixels[2]) varied = true;
    }
    return varied && !(white > 10 && navy > 10);
  }

  // Keep WMS renders small. Pixel boundaries are shared exactly, including
  // odd dimensions. At the antimeridian split by longitude only once.
  function tiles(west, span, south, north, width, height, tiled) {
    let parts=split(west, span, width);
    if (tiled && parts.length === 1 && width > 1024) {
      const [w, e]=parts[0], cut=Math.floor(width/2);
      const mid=w+(e-w)*cut/width;
      parts=[[w,mid,0,cut],[mid,e,cut,width-cut]];
    }
    const rows=tiled && height>1024 ? [0,Math.floor(height/2),height] : [0,height];
    const latitude=y=>north-(north-south)*y/height;
    const result=[];
    for (let i=1;i<rows.length;i++) {
      const y=rows[i-1], end=rows[i];
      for (const [w,e,x,columns] of parts) {
        result.push({bounds:[w,latitude(end),e,latitude(y)],x,y,columns,rows:end-y});
      }
    }
    return result;
  }

  async function request(provider, parts, width, height, signal, timeout) {
    const controller = new AbortController();
    const abort = () => controller.abort();
    const timer = setTimeout(abort, timeout);
    signal?.addEventListener('abort', abort, {once: true});
    try {
      const image = document.createElement('canvas');
      image.width = width;
      image.height = height;
      const ctx = image.getContext('2d', {alpha: false});
      await Promise.all(parts.map(async ({bounds,x,y,columns,rows}) => {
        const bbox = bounds.map(v => +v.toFixed(10)).join(',');
        const url = provider.endpoint + '?service=WMS&request=GetMap&version=1.1.1' +
          '&layers=' + provider.layer + '&styles=&srs=EPSG:4326&bbox=' + bbox +
          '&width=' + columns + '&height=' + rows + '&format=image/jpeg';
        const response = await fetch(url, {signal: controller.signal, credentials: 'omit'});
        if (!response.ok) throw new Error('Imagery HTTP ' + response.status);
        const bitmap = await createImageBitmap(await response.blob());
        try {
          controller.signal.throwIfAborted();
          if (bitmap.width !== columns || bitmap.height !== rows) {
            throw new Error('Unexpected image dimensions');
          }
          ctx.drawImage(bitmap, x, y);
        } finally {
          bitmap.close();
        }
      }));
      if (!hasDetail(image)) throw new Error('No satellite coverage');
      return {image, source: provider.source};
    } finally {
      clearTimeout(timer);
      signal?.removeEventListener('abort', abort);
      abort(); // Cancel the other half if one side of the dateline failed.
    }
  }

  // Bounds in degrees. Returns a north-up, west-left, origin-clean canvas
  // for WebGL. Both 179..181 and 179..-179 describe the same bounding box.
  window.loadImagery = async ({west, south, east, north}, width, height, signal) => {
    signal?.throwIfAborted();
    const span = east < west ? east - west + 360 : east - west;
    if (![west, south, east, north].every(Number.isFinite) || span <= 0 || span > 360 ||
        south < -90 || north > 90 || north <= south || !Number.isInteger(width) ||
        !Number.isInteger(height) || width <= 0 || height <= 0) {
      throw new RangeError('Invalid imagery bounds or dimensions');
    }
    // Blue Marble is a ~500 m mosaic. Avoid stretching a few pixels over a
    // whole lake when Sentinel is unavailable at high magnification.
    const metresPerPixel = (north - south) * 111320 / height;
    const providers = metresPerPixel >= 500 ? [marble, sentinel] :
      metresPerPixel >= 50 ? [sentinel, marble] : [sentinel];
    // The regional texture includes a generous margin for panning. Request
    // extra pixels at close zoom, bounded by the source resolution and GPU
    // budget. On a failed quadrant fall through to the normal single image.
    const factor=Math.min(2048/Math.max(width,height),metresPerPixel/10,
      window.devicePixelRatio>1 ? 1.8 : 1.4);
    if (factor>1.08 && metresPerPixel/factor<500 && Math.min(width,height)>=800 &&
        !navigator.connection?.saveData) {
      const w=Math.round(width*factor), h=Math.round(height*factor);
      try {
        return await request(sentinel,tiles(west,span,south,north,w,h,true),w,h,signal,6500);
      } catch {
        signal?.throwIfAborted();
      }
    }
    const parts = tiles(west,span,south,north,width,height,false);
    for (const [i, provider] of providers.entries()) {
      try {
        return await request(provider, parts, width, height, signal, i ? 3500 : 6500);
      } catch (err) {
        signal?.throwIfAborted();
        if (i === providers.length - 1) throw new Error('Satellite imagery unavailable', {cause: err});
      }
    }
  };
})();
