/* sprite.js - playful, vector, child-friendly, Pi 3 fast
 * States: idle, run, sit, tap, celebrate, talk
 * Physics respects RoomModel
 * Warp applied at draw time only (keeps physics in camera-norm)
 */

class Sprite {
  constructor(ctx, room, warp) {
    this.ctx = ctx;
    this.room = room;
    this.warp = warp;

    this.x = 0.12; this.y = 0.84;
    this.tx = this.x; this.ty = this.y;
    this.vx = 0; this.vy = 0;
    this.scale = 1; // relative to screen height
    this.dir = 1; // 1 right, -1 left

    this.state = "idle";
    this.stateT = 0;
    this.queue = []; // path waypoints

    this.blinkT = 0;
    this.nextBlink = 1 + Math.random()*3;

    this.sitting = null;
    this.talkText = "";
    this.talkT = 0;

    this.particles = [];
    this._particlePool = [];

    this.runSpeed = 0.65; // norm units per sec
    this.onLampOn = null; // callback hook

    this.events = {};
  }

  on(ev, fn){ (this.events[ev]=this.events[ev]||[]).push(fn); }
  emit(ev,d){ (this.events[ev]||[]).forEach(f=>f(d)); }

  spawn(opts={}) {
    this.x = opts.x ?? this.room.randomWalkable().x;
    this.y = opts.y ?? this.room.randomWalkable().y;
    this.scale = opts.scale ?? 1;
    this.setState("idle");
    this.sitting = null;
  }

  setState(s) {
    if (this.state===s) return;
    this.state = s;
    this.stateT = 0;
    if (s==="sit") {
      this.vx=0; this.vy=0;
    }
  }

  move_to(target) {
    // target = {x,y} or {id}
    return new Promise(resolve=>{
      this._moveResolve = resolve;
      let to;
      if (typeof target === "string") to = target;
      else if (target?.id) to = target.id;
      else to = target;

      const path = this.room.pathTo({x:this.x,y:this.y}, to);
      if (!path.length) { resolve(); return; }
      this.queue = path;
      this.tx = path[0].x; this.ty = path[0].y;
      this.setState("run");
    });
  }

  sit_on(surfaceId) {
    return new Promise(resolve=>{
      const surf = typeof surfaceId==="string" ? this.room.find(surfaceId) : surfaceId;
      const id = surf?.id || surfaceId;
      const s = this.room.sittable.find(o=>o.id===id) || surf;
      if (!s) { resolve(false); return; }
      this.move_to({x:s.x+s.w/2, y:s.sit_y ?? s.y}).then(()=>{
        this.sitting = s;
        this.setState("sit");
        this.x = s.x + s.w/2;
        this.y = s.sit_y ?? s.y;
        this.vx=0; this.vy=0;
        resolve(true);
      });
    });
  }

  tap(targetId, opts={}) {
    const {onLampOn, sparkle=true} = opts;
    if (onLampOn) this.onLampOn = onLampOn;
    return new Promise(resolve=>{
      const tgt = typeof targetId==="string" ? this.room.find(targetId) : targetId;
      const tx = tgt?.tap_x ?? tgt?.x ?? 0.5;
      const ty = tgt?.tap_y ?? tgt?.y ?? 0.5;
      this.move_to({x:tx, y:ty}).then(()=>{
        this.setState("tap");
        // bounce + sparkle
        this._spawnSparkle(tx, ty, sparkle?24:8);
        // tiny screen shake via event
        this.emit("shake", {amt:0.004});
        // after tap animation, celebrate and fire callback
        setTimeout(()=>{
          this.setState("celebrate");
          this._spawnSparkle(tx, ty-0.06, 16);
          if (this.onLampOn) {
            // abstract callback - real plug hooks here
            try{ this.onLampOn(tgt); }catch(e){console.warn(e)}
            this.emit("lamp_tap", tgt);
          }
          setTimeout(()=>{ this.setState("idle"); resolve(true); }, 900);
        }, 420);
      });
    });
  }

  say(txt, ms=2200) {
    this.talkText = txt;
    this.talkT = ms/1000;
    this.setState("talk");
    setTimeout(()=>{ if (this.state==="talk") this.setState("idle"); }, ms);
  }

  _spawnSparkle(nx, ny, n=12) {
    for (let i=0;i<n;i++) {
      let p = this._particlePool.pop() || {x:0,y:0,vx:0,vy:0,life:0,t:0,c:0};
      p.x = nx + (Math.random()-0.5)*0.03;
      p.y = ny + (Math.random()-0.5)*0.03;
      p.vx = (Math.random()-0.5)*0.35;
      p.vy = -Math.random()*0.35 - 0.05;
      p.life = 0.6 + Math.random()*0.6;
      p.t = 0;
      p.c = Math.random()<0.5?0:1; // 0 gold, 1 white
      this.particles.push(p);
    }
  }

  update(dt) {
    this.stateT += dt;
    this.blinkT += dt;

    if (this.blinkT > this.nextBlink) {
      this.blinkT = 0;
      this.nextBlink = 2 + Math.random()*3.5;
      this._blinking = 0.16;
    }
    if (this._blinking) {
      this._blinking -= dt;
      if (this._blinking<0) this._blinking=0;
    }

    if (this.talkT>0) {
      this.talkT -= dt;
      if (this.talkT<=0) this.talkText="";
    }

    // particles
    for (let i=this.particles.length-1;i>=0;i--) {
      const p=this.particles[i];
      p.t+=dt;
      p.x+=p.vx*dt;
      p.y+=p.vy*dt;
      p.vy+=0.65*dt; // gravity
      if (p.t>p.life) {
        this.particles.splice(i,1);
        this._particlePool.push(p);
      }
    }

    if (this.state==="run") {
      const dx = this.tx - this.x;
      const dy = this.ty - this.y;
      const d = Math.hypot(dx,dy);
      if (d < 0.008) {
        // reached waypoint
        if (this.queue.length>1) {
          this.queue.shift();
          this.tx = this.queue[0].x;
          this.ty = this.queue[0].y;
        } else {
          this.queue = [];
          this.x = this.tx; this.y = this.ty;
          this.vx=0; this.vy=0;
          this.setState("idle");
          if (this._moveResolve){ const r=this._moveResolve; this._moveResolve=null; r(); }
          return;
        }
      } else {
        const s = this.runSpeed * dt * (this.sitting ? 0 : 1);
        const nx = dx/d, ny = dy/d;
        this.dir = nx>0?1:-1;
        this.x += nx*s;
        this.y += ny*s*0.55; // y moves less (perspective feel)
        // clamp to walkable
        if (!this.room.isWalkable(this.x,this.y)) {
          const clamped = this.room.clampWalkable(this.x,this.y);
          this.x = clamped.x; this.y = clamped.y;
        }
        // bob leg cycle lives in draw
      }
    }

    if (this.state==="idle") {
      // tiny wander wander
      if (this.stateT>4 && Math.random()<0.002) {
        const r = this.room.randomWalkable();
        this.move_to(r);
      }
    }
  }

  draw(ctx, screenW, screenH) {
    // transform logical (0-1 camera) -> screen via warp
    const map = (x,y)=>{
      const w = this.warp.apply(x,y);
      return {
        x: w.x * screenW,
        y: w.y * screenH
      };
    };

    const pos = map(this.x, this.y);
    // scale from normalized to px: base 90px at 720p, scaled
    const base = screenH * 0.135 * this.scale;

    ctx.save();
    ctx.translate(pos.x, pos.y);

    // sit offset
    let sy = 0;
    let sx = 0;
    let bob = 0;

    if (this.state==="idle") {
      bob = Math.sin(this.stateT*2.2)*base*0.04;
    } else if (this.state==="run") {
      bob = Math.abs(Math.sin(this.stateT*11))*base*0.05;
      sx = Math.sin(this.stateT*14)*base*0.015;
    } else if (this.state==="tap") {
      const k = Math.min(1, this.stateT/0.18);
      const tapLean = Math.sin(k*Math.PI)*base*0.22 * this.dir;
      sx = tapLean;
      bob = -Math.sin(k*Math.PI)*base*0.08;
    } else if (this.state==="celebrate") {
      const j = Math.sin(this.stateT*7)*base*0.08;
      bob = -Math.abs(j);
      sx = Math.sin(this.stateT*9)*base*0.02;
    } else if (this.state==="sit") {
      sy = base*0.12;
    }

    ctx.translate(sx, bob+sy);

    // shadow
    ctx.save();
    ctx.globalAlpha = 0.28;
    ctx.fillStyle = "#000";
    ctx.beginPath();
    ctx.ellipse(0, base*0.46, base*0.42, base*0.10, 0,0,Math.PI*2);
    ctx.fill();
    ctx.restore();

    // --- Sprite body (playful, no image, tiny GPU) ---
    const drawSprite = (scaleX) => {
      ctx.scale(scaleX,1);

      // body - rounded puff
      ctx.fillStyle = "#8ae6ff"; // light child-friendly cyan
      ctx.strokeStyle = "#0b2a36";
      ctx.lineWidth = Math.max(1.5, base*0.022);

      ctx.beginPath();
      // puff shape
      const r = base*0.32;
      this._rr(ctx, -r*0.68, -base*0.62, r*1.36, r*1.1, r*0.4);
      ctx.fill(); ctx.stroke();

      // belly lighter
      ctx.fillStyle="#e6fbff";
      ctx.beginPath();
      this._rr(ctx, -r*0.33, -base*0.32, r*0.66, r*0.44, r*0.22);
      ctx.fill();

      // head
      const hr = base*0.29;
      ctx.fillStyle="#8ae6ff";
      ctx.beginPath();
      ctx.arc(0, -base*0.66, hr, 0, Math.PI*2);
      ctx.fill(); ctx.stroke();

      // eyes
      const blink = this._blinking ? this._blinking/0.16 : 0;
      const eyeOpen = 1 - Math.min(1, blink*1.2);
      const ex = base*0.11, ey = -base*0.72;

      ctx.fillStyle="#09202a";
      // left
      ctx.beginPath();
      if (eyeOpen>0.15) {
        ctx.ellipse(-ex, ey, base*0.05, base*0.06*eyeOpen, 0,0,Math.PI*2);
      } else {
        ctx.fillRect(-ex-base*0.05, ey-0.5, base*0.1, 1.5);
      }
      ctx.fill();
      // right
      ctx.beginPath();
      if (eyeOpen>0.15) {
        ctx.ellipse(ex, ey, base*0.045, base*0.055*eyeOpen, 0,0,Math.PI*2);
      } else {
        ctx.fillRect(ex-base*0.045, ey-0.5, base*0.09, 1.5);
      }
      ctx.fill();

      // sparkle in eyes
      if (eyeOpen>0.5) {
        ctx.fillStyle="#fff";
        ctx.beginPath(); ctx.arc(-ex+base*0.02, ey-base*0.015, base*0.016,0,Math.PI*2); ctx.fill();
        ctx.beginPath(); ctx.arc(ex+base*0.018, ey-base*0.012, base*0.014,0,Math.PI*2); ctx.fill();
      }

      // mouth
      ctx.strokeStyle="#0b2a36";
      ctx.lineCap="round";
      if (this.state==="talk") {
        const open = 0.3 + 0.7*Math.abs(Math.sin(this.stateT*12));
        ctx.lineWidth=base*0.02;
        ctx.beginPath();
        ctx.ellipse(0, -base*0.56, base*0.055, base*0.05*open, 0,0,Math.PI*2);
        ctx.fillStyle="#123"; ctx.fill(); ctx.stroke();
      } else if (this.state==="celebrate") {
        ctx.lineWidth=base*0.018;
        ctx.beginPath();
        ctx.arc(0,-base*0.56, base*0.08, 0.15*Math.PI, 0.85*Math.PI);
        ctx.stroke();
      } else {
        ctx.lineWidth=base*0.016;
        ctx.beginPath();
        ctx.arc(0,-base*0.57, base*0.05, 0.2*Math.PI, 0.8*Math.PI);
        ctx.stroke();
      }

      // arms
      ctx.strokeStyle="#0b2a36";
      ctx.lineWidth=base*0.028;
      ctx.lineCap="round";
      if (this.state==="tap") {
        // reaching arm
        ctx.beginPath();
        ctx.moveTo(base*0.16, -base*0.38);
        ctx.lineTo(base*0.38*scaleX+base*0.02, -base*0.46);
        ctx.stroke();
        // hand dot
        ctx.fillStyle="#0b2a36";
        ctx.beginPath(); ctx.arc(base*0.42*scaleX, -base*0.47, base*0.04,0,Math.PI*2); ctx.fill();
      } else if (this.state==="run") {
        // swinging
        const sw = Math.sin(this.stateT*12)*0.2;
        ctx.beginPath();
        ctx.moveTo(-base*0.14, -base*0.37);
        ctx.lineTo(-base*0.28+sw*base, -base*0.22); ctx.stroke();
        ctx.beginPath();
        ctx.moveTo(base*0.14, -base*0.37);
        ctx.lineTo(base*0.27-sw*base, -base*0.22); ctx.stroke();
      } else {
        ctx.beginPath();
        ctx.moveTo(-base*0.15, -base*0.36);
        ctx.lineTo(-base*0.24, -base*0.18); ctx.stroke();
        ctx.beginPath();
        ctx.moveTo(base*0.14,-base*0.36);
        ctx.lineTo(base*0.23,-base*0.18); ctx.stroke();
      }

      // legs
      if (this.state!=="sit") {
        ctx.lineWidth=base*0.032;
        if (this.state==="run") {
          const ph = this.stateT*12;
          const l1 = Math.sin(ph)*base*0.14;
          const l2 = Math.sin(ph+Math.PI)*base*0.14;
          ctx.beginPath(); ctx.moveTo(-base*0.08,-base*0.10); ctx.lineTo(-base*0.10+l1*0.25, base*0.06); ctx.stroke();
          ctx.beginPath(); ctx.moveTo(base*0.08,-base*0.10); ctx.lineTo(base*0.10+l2*0.25, base*0.06); ctx.stroke();
        } else {
          ctx.beginPath(); ctx.moveTo(-base*0.08,-base*0.10); ctx.lineTo(-base*0.09, base*0.08); ctx.stroke();
          ctx.beginPath(); ctx.moveTo(base*0.08,-base*0.10); ctx.lineTo(base*0.10, base*0.08); ctx.stroke();
        }
      }
    };

    drawSprite(this.dir);

    ctx.restore();

    // talk bubble
    if (this.talkText) {
      const tb = map(this.x, this.y-0.19);
      ctx.save();
      ctx.translate(tb.x, tb.y - base*0.75);
      ctx.fillStyle="#fff";
      ctx.strokeStyle="#0b2a36";
      ctx.lineWidth=2;
      const pad=10;
      ctx.font=`${Math.max(12, base*0.17)}px ui-rounded, system-ui, sans-serif`;
      const m=ctx.measureText(this.talkText);
      const bw=m.width+pad*2, bh=base*0.36;
      this._rr(ctx, -bw/2, -bh, bw, bh, 10);
      ctx.fill(); ctx.stroke();
      // tail
      ctx.beginPath();
      ctx.moveTo(0,-2);
      ctx.lineTo(-6,8); ctx.lineTo(8,8); ctx.closePath();
      ctx.fill(); ctx.stroke();
      ctx.fillStyle="#123";
      ctx.fillText(this.talkText, -m.width/2, -bh/2+5);
      ctx.restore();
    }

    // particles (sparkle) in world space then screen space
    for (const p of this.particles) {
      const pp = map(p.x, p.y);
      const a = 1 - p.t/p.life;
      ctx.save();
      ctx.globalAlpha = a;
      ctx.translate(pp.x, pp.y);
      if (p.c===0) {
        ctx.fillStyle="#ffe97a";
        ctx.beginPath();
        this._star(ctx,0,0, base*0.06*a, base*0.02);
        ctx.fill();
      } else {
        ctx.fillStyle="#fff";
        ctx.beginPath(); ctx.arc(0,0, base*0.025*a,0,Math.PI*2); ctx.fill();
      }
      ctx.restore();
    }
  }

  _rr(ctx,x,y,w,h,r){
    ctx.beginPath();
    ctx.moveTo(x+r,y);
    ctx.arcTo(x+w,y,x+w,y+h,r);
    ctx.arcTo(x+w,y+h,x,y+h,r);
    ctx.arcTo(x,y+h,x,y,r);
    ctx.arcTo(x,y,x+w,y,r);
    ctx.closePath();
  }
  _star(ctx,x,y,ro,ri){
    const n=5;
    ctx.translate(x,y);
    ctx.beginPath();
    for(let i=0;i<n*2;i++){
      const a=(Math.PI*2*i)/(n*2)-Math.PI/2;
      const rad=i%2===0?ro:ri;
      ctx.lineTo(Math.cos(a)*rad, Math.sin(a)*rad);
    }
    ctx.closePath();
  }
}

window.Sprite = Sprite;
