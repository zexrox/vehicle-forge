"""Generate one private Kestrel fitted to a prepared 1.0.2.1 reference."""
import argparse
import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT / p) for p in ("compiler", "research", "studio", ".")]

from examples.kestrel.generate import doc, part, write
from donor_profiles import pinned_reference, require
from game_resources import check_output
from reference_data import reference


def shell(donor, ref):
    d=donor=="deviant"
    if d:
        doc["materials"][0]["pbrMetallicRoughness"]["baseColorFactor"]=[.96,.143,.021,1]
    b={j["name"]:j["pivot"] for j in ref["drawable"]["skeleton"]}
    # Express these boxes directly in donor bind coordinates. Hub nodes make
    # the compiler's wheel fitting transform the identity on both shells.
    def box(name,x,y,z,w,l,h,mat=0):
        part(name,[x,z,-y],[w,h,l],mat)
    def beam(name,a,c,width,depth,mat=0):
        x0,y0,z0=a
        x1,y1,z1=c
        length=math.hypot(y1-y0,z1-z0)
        box(name,(x0+x1)/2,(y0+y1)/2,(z0+z1)/2,width,length,depth,mat)
        theta=math.atan2(z1-z0,y1-y0)/2
        doc["nodes"][-1]["rotation"]=[math.sin(theta),0,0,math.cos(theta)]
    def span(name,a,c,z,w,h,mat=0):
        box(name,0,(a+c)/2,z,w,c-a,h,mat)
    front=2.29 if d else 2.09
    rear=-2.24
    h=b["bonnet"]
    t=b["boot"]
    door_end=-.55 if d else -.91
    # Narrow, centered nose and tail with separate moving covers.
    span("Floor",rear,front,-.119,1.36,.19)
    span("Tunnel",-.66,.48,.056,.20,.17,2)
    hood_edge=h[1]+(.001 if d else .222)
    deck_edge=t[1]-(.04 if d else .092)
    span("Hood",hood_edge,front-.048,h[2]-.034,1.305,.072)
    span("Engine",h[1]+.016,front-.021,(h[2]-.12)/2,1.24,h[2]-.106,2)
    span("Deck",rear+.038,deck_edge,t[2]-.034,1.295,.072)
    span("Luggage",rear+.02,t[1]-.012,(t[2]-.107)/2,1.24,t[2]-.105,2)
    span("Shelf",t[1]+.025,door_end-.01,.225,1.40,.46)
    span("Dash",h[1]-.247,h[1]-.025,.312,1.32,.153,2)
    span("Roof",-1.164,.207,.802,1.29,.058)
    span("RoofStripe",-1.15,.194,.836,.21,.012,2)
    span("BumperFront",front-.018,front+.032,.014,1.59,.107,3)
    span("BumperRear",rear-.044,rear+.012,.006,1.60,.107,3)
    if not d:
        span("Cowl",h[1]-.004,hood_edge-.01,h[2]-.046,1.29,.069,2)
    span("RearCowl",deck_edge+.01,t[1]+.008,t[2]-.046,1.29,.069,2)
    for side,sign,k in [("Left",-1,"d"),("Right",1,"p")]:
        x,y,z=b["door_"+k+"side_f"]
        box("Door"+side,x-sign*.032,(door_end+y-.001)/2,.204,.107,y-.001-door_end,.525)
        box("Sill"+side,sign*.76,(door_end+y)/2,-.127,.165,y-door_end,.102,2)
        box("FrontWing"+side,sign*.79,(front+y+.017)/2,.37,.136,front-y-.017,.15)
        box("RearWing"+side,sign*.79,(rear+door_end-.016)/2,.37,.144,door_end-.016-rear,.164)
        beam("Apost"+side,(sign*.704,.204,.794),(sign*.704,.79 if d else .645,.458),.085,.06)
        beam("Cpost"+side,(sign*.72,-1.12,.786),(sign*.72,t[1],.47),.13,.10)
        box("Bpost"+side,sign*.695,door_end-.078,.615,.09,.096,.347,2)
        px,py,pz=b["seat_"+k+"side_f"]
        box("Seat"+side,px,py,pz-.115,.49,.477,.14,2)
        box("Back"+side,px,py-.221,pz+.136,.48,.105,.52,2)
        for end,code in [("Front","f"),("Rear","r")]:
            wx,wy,wz=b["wheel_"+("l" if sign<0 else "r")+code]
            part("Wheel"+end+side,[wx,wz,-wy],[.22,.65,.65],1,24)


def fitted_project(donor):
    require(donor)
    model = "forge_kestrel_d" if donor == "deviant" else "forge_kestrel"
    project = json.loads((HERE/"kestrel.vehicle").read_bytes())
    project.update(source=model+".glb", model=model, template=donor,
                   name="Kestrel "+donor.title())
    if donor == "deviant":
        project["fit"] = {"private_handling_info": True}
    else:
        from startup_family import PHOENIX_HOOD, PHOENIX_INDUCTION
        project["fit"] = {"omit_visuals": [*PHOENIX_HOOD, PHOENIX_INDUCTION]}
    project["config"].update(donor=donor, retain_donor_windows=True, panels={
        "door_left": [{"node": "DoorLeft"}], "door_right": [{"node": "DoorRight"}],
        "hood": [{"node": "Hood", "primitive": 0}], "trunk": [{"node": "Deck", "primitive": 0}],
    })
    return project


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("donor", choices=["phoenix", "deviant"])
    parser.add_argument("output", type=Path, help="new private directory outside Git")
    args = parser.parse_args()
    donor = args.donor
    out = args.output.absolute()
    check_output(out)
    _, ref = reference(donor+".zft")
    pinned_reference(donor, "", ref)
    shell(donor, ref)
    project = fitted_project(donor)
    out.mkdir(parents=True, exist_ok=False)
    write(out/project["source"])
    (out/(project["model"]+".vehicle")).write_text(json.dumps(project, indent=2)+"\n", encoding="utf8")


if __name__ == "__main__":
    main()
