/* room.js - no hardcoded room, fully driven by room_understanding JSON
 * Handles Pi 3 + camera perspective.
 * Tiny, no deps.
 */

class RoomModel {
  constructor() {
    this.bounds = {x:0,y:0,w:1,h:1};
    this.walkable = [];   // floor, bed, couch, desk etc.
    this.sittable = [];   // where sprite can sit
    this.obstacles = [];
    this.interactives = []; // lamp etc.
    this._gridCache = null;
  }

  setModel(m) {
    if (!m) {
      this._fallback();
      return;
    }
    this.bounds = m.bounds || {x:0,y:0,w:1,h:1};
    this.walkable = m.walkable || m.walkables || [];
    this.sittable = m.sittable || [];
    this.obstacles = m.obstacles || [];
    this.interactives = m.interactives || m.interactive || m.objects || [];
    // normalize ids
    this.walkable = this.walkable.map((r,i)=>this._normRect(r,i,"walk"));
    this.sittable = this.sittable.map((r,i)=>this._normRect(r,i,"sit"));
    this.obstacles = this.obstacles.map((r,i)=>this._normRect(r,i,"obs"));
    this.interactives = this.interactives.map((r,i)=>this._normRect(r,i,"iv"));
    this._gridCache = null;
  }

  _fallback() {
    // safe fallback for demo: floor = bottom 25%
    this.bounds = {x:0,y:0,w:1,h:1};
    this.walkable = [{id:"floor",type:"floor",x:0.02,y:0.72,w:0.96,h:0.26}];
    this.sittable = [];
    this.obstacles = [];
    this.interactives = [{id:"lamp",type:"lamp",x:0.47,y:0.35,w:0.06,h:0.15,tap_x:0.5,tap_y:0.48}];
  }

  _normRect(r,i,prefix) {
    return {
      id: r.id || `${prefix}_${i}`,
      type: r.type || r.kind || "unknown",
      x: r.x, y: r.y, w: r.w || r.width || 0.05, h: r.h || r.height || 0.05,
      sit_y: r.sit_y, // for sittable
      tap_x: r.tap_x ?? (r.x + r.w/2),
      tap_y: r.tap_y ?? (r.y + r.h/2),
      ...r
    };
  }

  find(id) {
    return this.interactives.find(o=>o.id===id) ||
           this.sittable.find(o=>o.id===id) ||
           this.walkable.find(o=>o.id===id);
  }

  isWalkable(x,y) {
    // allow if inside any walkable and not inside obstacle
    const inWalk = this.walkable.some(r=>x>=r.x && x<=r.x+r.w && y>=r.y && y<=r.y+r.h);
    if (!inWalk) return false;
    const inObs = this.obstacles.some(r=>x>=r.x && x<=r.x+r.w && y>=r.y && y<=r.y+r.h);
    return !inObs;
  }

  clampWalkable(x,y) {
    // snap to nearest walkable center if outside
    if (this.isWalkable(x,y)) return {x,y};
    let best=null, bestD=1e9;
    for (const r of this.walkable) {
      const cx = Math.max(r.x, Math.min(x, r.x+r.w));
      const cy = Math.max(r.y, Math.min(y, r.y+r.h));
      const d = (x-cx)*(x-cx)+(y-cy)*(y-cy);
      if (d < bestD && !this.obstacles.some(o=>cx>=o.x && cx<=o.x+o.w && cy>=o.y && cy<=o.y+o.h)) {
        bestD=d; best={x:cx,y:cy};
      }
    }
    return best || {x, y:0.85};
  }

  // simple path: direct line if walkable, else walk via walkable edges
  pathTo(from, to) {
    const dst = typeof to === 'string' ? this.find(to) : to;
    let tx = dst.tap_x ?? dst.x ?? dst?.x;
    let ty = dst.tap_y ?? dst.y ?? dst?.y;
    if (dst && dst.w) { tx = dst.tap_x ?? dst.x + dst.w*0.5; ty = dst.tap_y ?? dst.y + dst.h*0.5; }

    tx = tx ?? 0.5; ty = ty ?? 0.85;

    // clamp dest
    const clamped = this.clampWalkable(tx, ty);
    tx = clamped.x; ty = clamped.y;

    // if straight line walkable (sample 10 points), go direct
    if (this._lineWalkable(from.x, from.y, tx, ty)) {
      return [{x:tx, y:ty}];
    }

    // else: via walkable center stepping
    const via = [];
    // go to center of current walkable, then to dest walkable
    const curWalk = this.walkable.find(r=>from.x>=r.x && from.x<=r.x+r.w && from.y>=r.y && from.y<=r.y+r.h);
    const dstWalk = this.walkable.find(r=>tx>=r.x && tx<=r.x+r.w && ty>=r.y && ty<=r.y+r.h);
    if (curWalk && dstWalk && curWalk.id!==dstWalk.id) {
      via.push({x: curWalk.x+curWalk.w*0.5, y: curWalk.y+curWalk.h*0.5});
      via.push({x: dstWalk.x+dstWalk.w*0.5, y: dstWalk.y+dstWalk.h*0.5});
    }
    via.push({x:tx,y:ty});
    return via;
  }

  _lineWalkable(x0,y0,x1,y1,steps=12) {
    for (let i=0;i<=steps;i++) {
      const t=i/steps;
      const x=x0+(x1-x0)*t;
      const y=y0+(y1-y0)*t;
      if (!this.isWalkable(x,y)) return false;
    }
    return true;
  }

  randomWalkable() {
    const r = this.walkable[Math.floor(Math.random()*this.walkable.length)] || {x:0.2,y:0.8,w:0.6,h:0.1};
    return {
      x: r.x + r.w*0.3 + Math.random()*r.w*0.4,
      y: r.y + r.h*0.3 + Math.random()*r.h*0.4
    };
  }

  nearestSittable(x,y) {
    let best=null, bestD=1e9;
    for (const s of this.sittable) {
      const d=(s.x+s.w/2 - x)*(s.x+s.w/2 - x) + (s.y - y)*(s.y - y);
      if (d<bestD){bestD=d; best=s;}
    }
    return best;
  }
}

window.RoomModel = RoomModel;
