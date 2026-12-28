// HydroLAKES v1.0, Messager et al. (2016), CC BY 4.0, www.hydrosheds.org/products/hydrolakes.
// Search only indexed names. Unnamed lakes remain selectable by coordinate.
(() => {
  'use strict';
  const url = 'https://services5.arcgis.com/caWDr9qv9f34KIAZ/arcgis/rest/services/HydroLAKES_Polygons/FeatureServer/0/query';
  async function query(params, signal) {
    const response = await fetch(url + '?' + new URLSearchParams({f: 'json', ...params}),
      {signal, credentials: 'omit', referrerPolicy: 'no-referrer'});
    if (!response.ok) throw new Error('HydroLAKES search failed (HTTP ' + response.status + ').');
    const result = await response.json();
    if (!Array.isArray(result.features)) throw new Error('HydroLAKES search failed.');
    return result.features;
  }

  // Scan across shorelines in pairs, skipping islands. Favour wide water near mid-lake.
  function inside(rings) {
    let south = 90, north = -90, best = 0, anchor;
    for (const ring of rings) for (const [, y] of ring) {
      south = Math.min(south, y);
      north = Math.max(north, y);
    }
    for (let i = 1; i < 20; i++) {
      const y = south + (north - south) * i / 20, xs = [];
      for (const ring of rings) {
        for (let j = 1; j < ring.length; j++) {
          const [x1, y1] = ring[j - 1], [x2, y2] = ring[j];
          if ((y1 > y) !== (y2 > y)) xs.push(x1 + (x2 - x1) * (y - y1) / (y2 - y1));
        }
      }
      xs.sort((a, b) => a - b);
      for (let j = 1; j < xs.length; j += 2) {
        const score = (xs[j] - xs[j - 1]) * (1 - Math.abs(i - 10) * .04);
        if (score > best) {
          best = score;
          anchor = [(xs[j] + xs[j - 1]) / 2, y];
        }
      }
    }
    return anchor;
  }

  window.findLakeNames = async (text, signal) => {
    const term = text.trim().normalize('NFC').replace(/^lake\s+/i, '').replace(/’/g, "'");
    if (!/^[\p{L}\p{M}\p{N} .'-]{3,40}$/u.test(term)) return [];
    const matches = await query({
      where: "Lake_name LIKE '" + term.replace(/'/g, "''") + "%'",
      orderByFields: 'Lake_area DESC', resultRecordCount: 8,
      outFields: 'Hylak_id,Lake_name,Country', returnGeometry: true,
      outSR: 4326, geometryPrecision: 5, maxAllowableOffset: .002
    }, signal);
    const candidates = matches.map(({attributes, geometry}) => ({
      id: attributes.Hylak_id, name: attributes.Lake_name, country: attributes.Country || '',
      anchor: inside(geometry?.rings || [])
    })).filter(row => row.anchor);
    if (!candidates.length) return [];

    // Check the candidate points against full-resolution polygons in one spatial query.
    const hits = await query({
      geometryType: 'esriGeometryMultipoint', inSR: 4326, spatialRel: 'esriSpatialRelIntersects',
      geometry: JSON.stringify({points: candidates.map(row => row.anchor)}),
      outFields: 'Hylak_id', returnGeometry: false
    }, signal);
    const valid = new Set(hits.map(hit => hit.attributes.Hylak_id));
    return candidates.filter(row => valid.has(row.id)).map(({name, country, anchor}) => ({name, country, anchor}));
  };
})();
