'use strict';
// Wind along the initial bearing from the selected reference point to the
// intake. This is a component of air velocity, not a water transport model.
const intakeWind = (() => {
  const rad = Math.PI / 180;
  const validPoint = p => p && Number.isFinite(p.x) && Math.abs(p.x) <= 180 &&
    Number.isFinite(p.y) && Math.abs(p.y) <= 90;

  function project(from, to, forecastRow) {
    const speed = forecastRow?.wind_m_s, direction = forecastRow?.wind_from_deg;
    if (!validPoint(from) || !validPoint(to) || !Number.isFinite(speed) || speed < 0 ||
        !Number.isFinite(direction) || direction < 0 || direction > 360) return null;

    const a = from.y * rad, b = to.y * rad, delta = (to.x - from.x) * rad;
    const east = Math.cos(b) * Math.sin(delta);
    const north = Math.cos(a) * Math.sin(b) - Math.sin(a) * Math.cos(b) * Math.cos(delta);
    const sinArc = Math.hypot(east, north);
    if (sinArc < 1e-14) return null; // Coincident or antipodal points have no unique bearing.
    const cosArc = Math.sin(a) * Math.sin(b) + Math.cos(a) * Math.cos(b) * Math.cos(delta);
    const bearing = Math.atan2(east, north);
    // Meteorological direction is where the wind comes from.
    const component = -Math.cos(direction * rad - bearing);
    return {
      toward_m_s: speed === 0 || Math.abs(component) < 1e-14 ? 0 : speed * component,
      bearing_deg: (bearing / rad + 360) % 360,
      distance_m: 6371008.8 * Math.atan2(sinArc, cosArc)
    };
  }
  function outlook(from,to,ensemble) {
    const position=project(from,to,{wind_m_s:0,wind_from_deg:0});
    if(!position||!Array.isArray(ensemble))return null;
    const bearing=position.bearing_deg*rad;
    const v=ensemble.filter(a=>Array.isArray(a)&&a.length===2&&a.every(Number.isFinite))
      .map(([east,north])=>east*Math.sin(bearing)+north*Math.cos(bearing)).sort((a,b)=>a-b);
    if(v.length<10)return null;
    const quantile=q=>{
      const k=(v.length-1)*q,lo=Math.floor(k);
      return v[lo]+(k-lo)*(v[Math.ceil(k)]-v[lo]);
    };
    return {n:v.length,bearing_deg:position.bearing_deg,distance_m:position.distance_m,
      toward_fraction:v.filter(x=>x>1e-6).length/v.length,p10_p50_p90:[.1,.5,.9].map(quantile)};
  }
  return {project,outlook};
})();
