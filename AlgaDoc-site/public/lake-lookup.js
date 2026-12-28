// HydroLAKES v1.0, Messager et al. (2016), https://doi.org/10.1038/ncomms13603
// https://www.hydrosheds.org/products/hydrolakes · CC BY 4.0
// https://creativecommons.org/licenses/by/4.0/ · Coordinates rounded to 5 decimals.
// The same layer supplies shorelines.json. These are mapped extents, not live water levels.
(() => {
  'use strict';
  const endpoint = 'https://services5.arcgis.com/caWDr9qv9f34KIAZ/arcgis/rest/services/HydroLAKES_Polygons/FeatureServer/0/query';
  const validPoint = ([x, y]) => Number.isFinite(x) && Math.abs(x) <= 180 &&
    Number.isFinite(y) && Math.abs(y) <= 90;

  // Test the selected point against the actual polygon, including its islands.
  // A successful empty query differs from a service outage or an incomplete answer.
  window.lookupLake = async (lon, lat, signal) => {
    if (!validPoint([lon, lat])) throw new RangeError('Expected WGS84 longitude and latitude in degrees.');
    const params = new URLSearchParams({
      f: 'json', geometry: lon.toFixed(6) + ',' + lat.toFixed(6),
      geometryType: 'esriGeometryPoint', spatialRel: 'esriSpatialRelIntersects',
      inSR: '4326', outSR: '4326', geometryPrecision: '5',
      outFields: 'Hylak_id,Lake_name,Country,Vol_src,Depth_avg', returnGeometry: 'true'
    });
    const response = await fetch(endpoint + '?' + params, {
      signal, credentials: 'omit', referrerPolicy: 'no-referrer'
    });
    if (!response.ok) throw new Error('HydroLAKES request failed (HTTP ' + response.status + ').');
    const data = await response.json();
    if (data.error || !Array.isArray(data.features)) throw new Error('HydroLAKES query failed.');
    if (data.features.length === 0) return null;
    const {attributes, geometry} = data.features[0];
    const rings = geometry?.rings;
    if (!Array.isArray(rings) || !rings.length || !rings.every(ring =>
      Array.isArray(ring) && ring.length >= 4 && ring.every(validPoint)
    )) throw new Error('HydroLAKES returned an invalid shoreline.');
    return {
      name: attributes.Lake_name?.trim() || 'Lake #' + attributes.Hylak_id,
      country: attributes.Country?.trim() || undefined,
      rings, source: 'HydroLAKES',depth:attributes.Depth_avg,volumeSource:attributes.Vol_src,lakeId:attributes.Hylak_id
    };
  };
})();
