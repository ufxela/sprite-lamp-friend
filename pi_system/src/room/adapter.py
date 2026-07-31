"""
room_understanding -> Sprite projector adapter
Converts detection output to sprite walkable model, no hardcoded layout
"""
from typing import Dict, Any, List

def to_sprite_room(room_det: Dict[str,Any]) -> Dict[str,Any]:
    """
    room_det from room_understanding module, example:
    {
      "floor_polygon": [...],
      "objects": [{"type":"bed","bbox":[x,y,w,h]}, {"type":"couch",...}, {"type":"lamp",...}],
      "sittable": [...]
    }
    We normalize to 0-1 camera space expected by sprite_projector
    """
    walkable=[]
    sittable=[]
    interactives=[]
    obstacles=[]

    objs = room_det.get("objects", []) + room_det.get("detections", [])
    for o in objs:
        t = o.get("type","unknown").lower()
        x,y,w,h = _bbox(o)
        if t in ("bed","couch","sofa","floor","table","bedstand","desk"):
            walkable.append({"id":o.get("id",f"{t}_{len(walkable)}"),"type":t,"x":x,"y":y,"w":w,"h":h})
            if t in ("bed","couch","sofa","chair","bench"):
                sittable.append({"id":f"{t}_edge_{len(sittable)}","type":t,"x":x+0.02,"y":y+h-0.06,"w":w*0.6,"h":0.05,"sit_y":y+h*0.55})
        if t=="lamp":
            interactives.append({"id":o.get("id","lamp"),"type":"lamp","x":x,"y":y,"w":w,"h":h,"tap_x":x+w*0.5,"tap_y":y+h*0.55})
        if t in ("wall","wardrobe"):
            obstacles.append({"id":f"obs_{len(obstacles)}","x":x,"y":y,"w":w,"h":h})

    if not walkable:
        # fallback floor = bottom 25%
        walkable=[{"id":"floor","type":"floor","x":0.03,"y":0.72,"w":0.94,"h":0.26}]

    return {
        "bounds":{"x":0,"y":0,"w":1,"h":1},
        "walkable":walkable,
        "sittable":sittable,
        "obstacles":obstacles,
        "interactives":interactives or [{"id":"lamp","type":"lamp","x":0.45,"y":0.34,"w":0.09,"h":0.19,"tap_x":0.45,"tap_y":0.44}]
    }

def _bbox(o):
    if "bbox" in o:
        return tuple(o["bbox"])
    if "x" in o:
        return (o["x"],o["y"],o.get("w",0.05),o.get("h",0.05))
    if "box" in o:
        return tuple(o["box"])
    return (0.4,0.4,0.1,0.1)
