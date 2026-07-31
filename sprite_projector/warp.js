/* warp.js - camera <-> projector homography, Pi 3 friendly
 * No deps. Handles cheap Amazon projector not square to wall.
 * Input: homography 3x3 from calibration module that maps camera-normalized -> projector pixels.
 * We invert usage: we keep logic in camera-norm 0-1, then warp to screen at draw time.
 */

class Warp {
  constructor() {
    this.H = null; // 3x3 identity if null
    this.invH = null;
    this.enabled = false;
  }

  setHomography(h33) {
    if (!h33) {
      this.H = null; this.invH = null; this.enabled = false;
      return;
    }
    // validate 3x3
    if (!(h33.length===3 && h33[0].length===3)) {
      console.warn("[warp] bad homography", h33);
      return;
    }
    this.H = h33;
    this.invH = Warp.invert3x3(h33);
    this.enabled = !!this.invH;
  }

  // camera-norm (0-1) -> projector screen (0-1)
  apply(x, y) {
    if (!this.enabled || !this.H) return {x, y};
    const H = this.H;
    const denom = H[2][0]*x + H[2][1]*y + H[2][2];
    if (Math.abs(denom) < 1e-6) return {x, y};
    const xp = (H[0][0]*x + H[0][1]*y + H[0][2]) / denom;
    const yp = (H[1][0]*x + H[1][1]*y + H[1][2]) / denom;
    return {x: xp, y: yp};
  }

  // inverse: screen -> camera for mouse clicks
  invert(x, y) {
    if (!this.enabled || !this.invH) return {x, y};
    const H = this.invH;
    const denom = H[2][0]*x + H[2][1]*y + H[2][2];
    if (Math.abs(denom) < 1e-6) return {x, y};
    const xp = (H[0][0]*x + H[0][1]*y + H[0][2]) / denom;
    const yp = (H[1][0]*x + H[1][1]*y + H[1][2]) / denom;
    return {x: xp, y: yp};
  }

  // warp a rect
  applyRect(r) {
    const tl = this.apply(r.x, r.y);
    const br = this.apply(r.x+r.w, r.y+r.h);
    // for cheap correction, axis-aligned bound is enough for physics debug
    // rendering uses point-wise
    return {
      x: Math.min(tl.x, br.x),
      y: Math.min(tl.y, br.y),
      w: Math.abs(br.x - tl.x),
      h: Math.abs(br.y - tl.y)
    };
  }

  static invert3x3(m) {
    const a=m[0][0], b=m[0][1], c=m[0][2];
    const d=m[1][0], e=m[1][1], f=m[1][2];
    const g=m[2][0], h=m[2][1], i=m[2][2];
    const det = a*(e*i - f*h) - b*(d*i - f*g) + c*(d*h - e*g);
    if (Math.abs(det) < 1e-9) return null;
    const inv = 1/det;
    return [
      [(e*i - f*h)*inv, (c*h - b*i)*inv, (b*f - c*e)*inv],
      [(f*g - d*i)*inv, (a*i - c*g)*inv, (c*d - a*f)*inv],
      [(d*h - e*g)*inv, (b*g - a*h)*inv, (a*e - b*d)*inv]
    ];
  }

  // Build quick homography from 4 corners (camera quad -> unit square) simple DLT
  // Used if calibration gives corners only
  static fromCorners(srcQuad /* [4][x,y] */) {
    // Map srcQuad (camera) -> dst unit square [0,0],[1,0],[1,1],[0,1]
    // Solves H with SVD simplified for Pi - use direct linear for square
    // Good enough for keystone correction
    if (!srcQuad || srcQuad.length!==4) return null;
    // Use numeric stable method: compute H via perspective transform
    // Implementation: getPerspectiveTransform equivalent
    const [p0,p1,p2,p3] = srcQuad;
    const dx1 = p1[0]-p2[0], dx2 = p3[0]-p2[0], dx3 = p0[0]-p1[0]+p2[0]-p3[0];
    const dy1 = p1[1]-p2[1], dy2 = p3[1]-p2[1], dy3 = p0[1]-p1[1]+p2[1]-p3[1];
    const det = dx1*dy2 - dx2*dy1;
    if (Math.abs(det) < 1e-9) return [[1,0,0],[0,1,0],[0,0,1]];
    const a13 = (dx3*dy2 - dx2*dy3)/det;
    const a23 = (dx1*dy3 - dx3*dy1)/det;
    return [
      [p1[0]-p0[0]+a13*p1[0], p3[0]-p0[0]+a23*p3[0], p0[0]],
      [p1[1]-p0[1]+a13*p1[1], p3[1]-p0[1]+a23*p3[1], p0[1]],
      [a13, a23, 1]
    ];
  }
}

/* global export */
window.Warp = Warp;
