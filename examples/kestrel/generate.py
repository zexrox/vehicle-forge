"""Build the original Kestrel training model with the Python standard library."""
import json
import math
from pathlib import Path
import struct

folder = Path(__file__).resolve().parent
body = bytearray()
doc = dict(asset={"version":"2.0","generator":"Vehicle Forge"}, scene=0,
           scenes=[{"nodes":[]}], nodes=[], meshes=[], materials=[], accessors=[], bufferViews=[])
for name, color, metal, rough in [
    ("Body Paint", "0bbca5", .55, .28), ("Rubber", "1a1f26", 0, .9),
    ("Interior", "374451", 0, .68), ("Aluminum", "bbcbd4", .9, .32),
    ("Headlight", "fff2cf", 0, .18), ("Tail Lamp", "e54036", .1, .2)]:
    rgb = [(x/255)**2.2 for x in bytes.fromhex(color)]
    doc["materials"].append(dict(name=name,pbrMetallicRoughness=dict(
        baseColorFactor=rgb+[1], metallicFactor=metal, roughnessFactor=rough)))

def attribute(rows, fmt, kind, component=5126):
    body.extend(bytes(-len(body)%4))
    offset = len(body)
    for row in rows:
        body.extend(struct.pack("<"+fmt, *row))
    doc["bufferViews"].append(dict(buffer=0,byteOffset=offset,byteLength=len(body)-offset))
    doc["accessors"].append(dict(bufferView=len(doc["bufferViews"])-1,
        componentType=component,count=len(rows),type=kind,
        min=list(map(min,zip(*rows))),max=list(map(max,zip(*rows)))))
    return len(doc["accessors"])-1

def part(name, location, size, material, sides=4):
    # Closed prism along X. Each face has independent normals and UVs.
    ring = [(-1,-1),(1,-1),(1,1),(-1,1)] if sides==4 else [
        (math.cos(i*math.tau/sides),math.sin(i*math.tau/sides)) for i in range(sides)]
    pts = [(x*size[0]/2,y*size[1]/2,z*size[2]/2) for x in (-1,1) for y,z in ring]
    faces = [list(reversed(range(sides))),list(range(sides,sides*2))]
    for j in range(sides):
        k=(j+1)%sides
        faces.append([j,k,k+sides,j+sides])
    positions, normals, uv, indices = [], [], [], []
    for face in faces:
        a,b,c = (pts[i] for i in face[:3])
        u,v = ([x-y for x,y in zip(p,a)] for p in (b,c))
        normal = [u[i-2]*v[i-1]-u[i-1]*v[i-2] for i in range(3)]
        axis = max(range(3),key=lambda j:abs(normal[j]))
        start = len(positions)
        for i in face:
            positions.append(pts[i])
            normals.append([n/math.hypot(*normal) for n in normal])
            uv.append([pts[i][j]/size[j]+.5 for j in range(3) if j!=axis])
        for i in range(1,len(face)-1):
            indices.extend([(start,),(start+i,),(start+i+1,)])
    attrs = dict(POSITION=attribute(positions,"3f","VEC3"),
                 NORMAL=attribute(normals,"3f","VEC3"),TEXCOORD_0=attribute(uv,"2f","VEC2"))
    primitive = dict(attributes=attrs,indices=attribute(indices,"H","SCALAR",5123),material=material)
    doc["scenes"][0]["nodes"].append(len(doc["nodes"]))
    doc["nodes"].append(dict(name=name,mesh=len(doc["meshes"]),translation=location))
    doc["meshes"].append(dict(name=name,primitives=[primitive]))

def write(path):
    body.extend(bytes(-len(body)%4))
    doc["buffers"]=[dict(byteLength=len(body))]
    data=json.dumps(doc,separators=(",",":")).encode()
    data+=b" "*(-len(data)%4)
    glb=struct.pack("<4s4I",b"glTF",2,28+len(data)+len(body),len(data),0x4e4f534a)
    path.write_bytes(glb+data+struct.pack("<I4s",len(body),b"BIN\0")+body)

if __name__ == "__main__":
    part("Floor",[0,.4,0],[1.45,.32,4.36],0)
    part("Hood",[0,.7,-1.37],[1.75,.28,1.53],0)
    part("Deck",[0,.69,1.51],[1.75,.26,1.29],0)
    part("Dashboard",[0,.78,-.51],[1.48,.19,.22],2)
    part("Console",[0,.65,.13],[.19,.25,1.05],2)
    for side, sign in [("Left",-1),("Right",1)]:
        part("Door"+side,[sign*.81,.67,.13],[.11,.44,1.48],0)
        part("Seat"+side,[sign*.405,.63,.1],[.51,.15,.55],2)
        part("Back"+side,[sign*.405,.92,.35],[.51,.58,.13],2)
        part("Headlight"+side,[sign*.57,.72,-2.14],[.42,.11,.08],4)
        part("TailLamp"+side,[sign*.57,.7,2.14],[.42,.11,.08],5)
        for end,z in [("Front",-1.36),("Rear",1.36)]:
            part("Wheel"+end+side,[sign*.79,.33,z],[.23,.66,.66],1,32)
            wheel = len(doc["nodes"])-1
            part("Hub"+end+side,[sign*.117,0,0],[.02,.41,.41],3,24)
            doc["nodes"][wheel]["children"]=[doc["scenes"][0]["nodes"].pop()]
    write(folder/"kestrel.glb")
