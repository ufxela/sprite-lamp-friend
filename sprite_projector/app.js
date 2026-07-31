/* app.js - wiring + public API, Pi 3 kiosk friendly
 * Exposes window.SpriteOS
 */

(function(){
  const canvas = document.getElementById('c');
  const debug = document.getElementById('debug');
  const ctx = canvas.getContext('2d', {alpha:false, desynchronized:true});

  const isDebug = new URLSearchParams(location.search).has('debug');
  if (isDebug) document.body.classList.add('is-debug');

  const warp = new Warp();
  const room = new RoomModel();
  let sprite = null;

  // size for Pi 3: cap 1280x720 -> downscale to save GPU
  function resize() {
    const dpr = Math.min(1, window.devicePixelRatio||1); // Pi: force 1
    const maxW = 1280, maxH = 720;
    let w = window.innerWidth, h = window.innerHeight;
    if (w>maxW || h>maxH) {
      const s = Math.min(maxW/w, maxH/h);
      w *= s; h *= s;
    }
    canvas.width = Math.round(w*dpr);
    canvas.height = Math.round(h*dpr);
    canvas.style.width = w+"px";
    canvas.style.height = h+"px";
    ctx.setTransform(dpr,0,0,dpr,0,0);
    if (sprite) sprite.draw(ctx, w, h); // quick repaint
  }
  window.addEventListener('resize', resize);
  resize();

  sprite = new Sprite(ctx, room, warp);
  sprite.spawn({x:0.14,y:0.86});

  let shakeT=0, shakeAmt=0;
  sprite.on('shake',(d)=>{ shakeT=0.26; shakeAmt=d.amt||0.005; });

  // frame
  let last=performance.now();
  function loop(now) {
    const dt = Math.min(0.05, (now-last)/1000);
    last=now;
    sprite.update(dt);

    // clear
    ctx.fillStyle="#000";
    ctx.fillRect(0,0,canvas.width,canvas.height);

    // optional debug grid for calibration
    if (isDebug) {
      const w = parseFloat(canvas.style.width)||window.innerWidth;
      const h = parseFloat(canvas.style.height)||window.innerHeight;
      // walkable debug
      ctx.save();
      ctx.globalAlpha=0.24;
      room.walkable.forEach(r=>{
        const tl=warp.apply(r.x,r.y);
        const br=warp.apply(r.x+r.w, r.y+r.h);
        ctx.fillStyle="#1ae";
        ctx.fillRect(tl.x*w, tl.y*h, (br.x-tl.x)*w, (br.y-tl.y)*h);
      });
      room.interactives.forEach(r=>{
        const p=warp.apply(r.x,r.y);
        ctx.fillStyle="#fa0";
        ctx.fillRect(p.x*w-4,p.y*h-4,8,8);
      });
      ctx.restore();
    }

    // shake
    let ox=0, oy=0;
    if (shakeT>0) {
      shakeT-=dt;
      const s=Math.sin(shakeT*36)*shakeAmt* (shakeT/0.26);
      ox = s * canvas.width;
      oy = s * 0.5 * canvas.height;
      ctx.save();
      ctx.translate(ox,oy);
    }

    const w = parseFloat(canvas.style.width)||window.innerWidth;
    const h = parseFloat(canvas.style.height)||window.innerHeight;
    sprite.draw(ctx, w, h);

    if (shakeT>0) ctx.restore();

    if (isDebug && debug) {
      debug.textContent = `state:${sprite.state} pos:${sprite.x.toFixed(2)},${sprite.y.toFixed(2)} warp:${warp.enabled} walk:${room.walkable.length} sit:${room.sittable.length} fps:${(1/dt).toFixed(0)}`;
    }

    requestAnimationFrame(loop);
  }
  requestAnimationFrame(loop);

  // ------- public API -------
  const API = {
    warp, room, get sprite(){return sprite},

    setWarpMatrix(h33){
      warp.setHomography(h33);
      return true;
    },
    setRoomModel(m){
      room.setModel(m);
      return true;
    },

    spawn_sprite(opts){
      sprite.spawn(opts);
      return true;
    },

    move_to(target){
      return sprite.move_to(target);
    },

    tap(id, opts){
      return sprite.tap(id, opts);
    },

    sit_on(surfaceId){
      return sprite.sit_on(surfaceId);
    },

    say(text, ms){ sprite.say(text,ms); },

    setState(s){ sprite.setState(s); },

    on(ev,fn){ sprite.on(ev,fn); },

    // high-level: full lamp sequence (playful)
    async lampOnSequence(lampId="lamp", plugCallback) {
      API.say("i got it!", 1100);
      await new Promise(r=>setTimeout(r,180));
      const ok = await sprite.tap(lampId, {
        onLampOn: plugCallback,
        sparkle:true
      });
      if (ok) {
        API.say("tada! ✨", 1400);
      }
      return ok;
    }
  };

  window.SpriteOS = API;

  // demo keyboard: for dev without Pi
  window.addEventListener('keydown', e=>{
    if (e.key==='t' || e.key==='T') API.lampOnSequence("lamp", (t)=>console.log("[demo] lamp_on",t));
    if (e.key==='s') API.sit_on(room.sittable[0]?.id);
    if (e.key==='n') API.move_to(room.randomWalkable());
    if (e.key===' ') API.setState("celebrate");
  });

  // click to move (debug / calibration helper) -> converts screen -> camera norm
  canvas.addEventListener('click', e=>{
    if (!isDebug) return;
    const rect=canvas.getBoundingClientRect();
    const sx=(e.clientX-rect.left)/rect.width;
    const sy=(e.clientY-rect.top)/rect.height;
    const cam = warp.invert(sx,sy);
    API.move_to({x:cam.x, y:cam.y});
  });

  // load optional room_model.json and warp.json if present
  async function tryLoad() {
    try{
      const r = await fetch('./room_model.json');
      if (r.ok) {
        const j=await r.json();
        room.setModel(j);
        console.log("[room] loaded", j);
      }
    }catch(e){}
    try{
      const r = await fetch('./warp.json');
      if (r.ok) {
        const j=await r.json();
        if (j.homography) warp.setHomography(j.homography);
        else if (j.corners) warp.setHomography(Warp.fromCorners(j.corners));
      }
    }catch(e){}
  }
  tryLoad();

  console.log("[SpriteOS] ready — SpriteOS.move_to / tap / sit_on / lampOnSequence");
})();
