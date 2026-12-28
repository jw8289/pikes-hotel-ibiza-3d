"""Blender 4.3: blender -b -t 4 -P scripts/pool_study.py
Unscaled pool study #3. X runs right in P05, positive Y heads uphill.
All numbers are illustrative local units. No geographic transform.
"""
from math import pi, sin, cos
from pathlib import Path
import bpy as b
from mathutils import Vector

b.ops.wm.read_factory_settings(use_empty=True)
scene = b.context.scene
out = Path.cwd()
sand, ochre, blue, tile = 'E4BD89','EDA950','197DB1','184783'
wood, white, pink, red = '432F29','FFF5DF','EF7797','E54324'


def finish(name, colour, bevel=0):
    obj = b.context.object
    obj.name = name
    mat = b.data.materials.get(colour) or b.data.materials.new(colour)
    mat.diffuse_color = [pow(v/255, 2.2) for v in bytes.fromhex(colour)] + [1]
    obj.data.materials.append(mat)
    if bevel:
        edge = obj.modifiers.new('Edge', 'BEVEL')
        edge.width, edge.segments = bevel, 3
    return obj


def box(name,x,y,z,w,d,h,c,edge=.02):
    b.ops.mesh.primitive_cube_add(size=1,location=(x,y,z+h/2))
    obj = b.context.object
    obj.dimensions = w,d,h
    b.ops.object.transform_apply(location=False,rotation=False,scale=True)
    return finish(name,c,edge)


def disc(name,x,y,z,r,h,c):
    b.ops.mesh.primitive_cylinder_add(vertices=48,radius=r,depth=h,location=(x,y,z+h/2))
    return finish(name,c,.014)


def arc(x,y,r,a,b):
    return [(x+r*cos(i*pi/180),y+r*sin(i*pi/180))
            for i in range(a,b+(1 if b>a else -1),5 if b>a else -5)]


def prism(name,p,low,high,c):
    n = len(p)
    mesh = b.data.meshes.new(name)
    faces = [tuple(reversed(range(n))),tuple(range(n,2*n))]
    for i in range(n):
        j = (i+1)%n
        faces.append((i,j,j+n,i+n))
    mesh.from_pydata([(x,y,z) for z in (low,high) for x,y in p],[],faces)
    mesh.update()
    obj = b.data.objects.new(name,mesh)
    scene.collection.objects.link(obj)
    b.context.view_layer.objects.active = obj
    return finish(name,c)


# Rounded ladder end, stepped return at the frontage and circular table inset.
outline = (arc(3.6,-.35,1.65,-90,0)+arc(4.25,.65,1,0,90)
           +arc(.925,1.525,.125,90,180)+arc(.675,1.525,.125,0,-90)[1:]
           +[(-3.4,1.4)]+arc(-4.45,1.4,1.05,0,-180)
           +arc(-5.5,.9,.5,90,180)+arc(-5,-1.85,1,180,270))
deck = box('Lower terrace',0,0,-.65,16,11,.65,sand,0)
hole = prism('Opening',outline,-.4,.2,blue)
cut = deck.modifiers.new('Basin','BOOLEAN')
cut.operation, cut.object = 'DIFFERENCE',hole
b.context.view_layer.objects.active = deck
b.ops.object.modifier_apply(modifier=cut.name)
b.data.objects.remove(hole,do_unlink=True)
prism('Water surface proxy',outline,-.39,-.12,'25C6CC')
for i,((x,y),(u,v)) in enumerate(zip(outline,outline[1:]+outline[:1])):
    from math import hypot, atan2
    rail = box('Waterline',(x+u)/2,(y+v)/2,-.12,hypot(u-x,v-y)+.006,.026,.09,tile,0)
    rail.rotation_euler.z = atan2(v-y,u-x)

disc('Recess table',-4.45,1.4,.43,.71,.08,wood)
disc('Table post',-4.45,1.4,0,.06,2.45,wood)
b.ops.mesh.primitive_cone_add(vertices=24,radius1=1.14,radius2=.12,depth=.5,location=(-4.45,1.4,2.38))
finish('Shade','946643')
for x,y in arc(-4.45,1.4,1.42,-150,-30)[::6]:
    disc('Seat marker',x,y,-.12,.19,.035,'91DBDA')

# P05 and P01 share a single wall, staircase and raised bay.
box('Masonry',-1.3,3.45,0,4.2,4.1,2,'C59267')
box('Blue plinth',-1.3,1.38,0,4.2,.055,.42,tile)
box('Counter',-1.3,1.4,2,4.36,.46,.12,wood)
for x in (-2.9,-1.35,.2):
    b.ops.mesh.primitive_torus_add(major_radius=.29,minor_radius=.065,location=(x,1.33,.91),rotation=(pi/2,0,0))
    finish('Life ring','FF5626')
for x in (-3.2,-1.3,.6):
    for y in (1.6,5.3):
        box('Blue pier',x,y,2,.32,.32,1.85,blue)
        box('Capital',x,y,3.68,.42,.42,.16,blue)
    box('Upper pier',x,1.6,4,.25,.25,.97,ochre)
    box('Cap',x,1.6,4.97,.34,.34,.1,sand)
for z in (4.38,4.82):
    box('Upper rail',-1.3,1.6,z,4,.09,.09,wood)
box('Upper dining terrace',-1.3,3.45,3.85,4.4,4.1,.15,ochre)
for x in (-2.35,-.35):
    disc('Dining table',x,3.15,4.66,.54,.07,wood)
    disc('Stem',x,3.15,4,.08,.66,wood)
for i in range(10):
    box('Stair',1.55,2.3+.32*i,0,1.5,.32,.16*(i+1),sand if i<6 else 'BD543B')
box('Daybed bay',5.15,3.98,0,5.7,3.04,.24,ochre)
for x,y,z in [(3.45,3.7,.24),(5.65,3.7,.24),(7,1,0),(-3.8,-4.1,0),(-.9,-3.8,0),(2,-3.65,0)]:
    disc('Base',x,y,z,.81,.2,wood)
    disc('Round bed',x,y,z+.2,1,.19,white)
    box('Cushion',x,y+.23,z+.39,.72,.4,.16,pink,.075)
for x in (3.52,3.95):
    for y in (1.40,1.90):
        disc('Ladder',x,y,-.12,.024,.255,'A4A6AD')
    b.ops.mesh.primitive_torus_add(major_radius=.25,minor_radius=.024,location=(x,1.65,.135),rotation=(0,pi/2,0))
    hoop = finish('Ladder bend','A4A6AD')
    # Keep upper half only.
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(hoop.data)
    bmesh.ops.bisect_plane(bm,geom=list(bm.verts)+list(bm.edges)+list(bm.faces),
                          plane_co=(0,0,0),plane_no=(1,0,0),clear_outer=True)
    bm.to_mesh(hoop.data)
    bm.free()

for i in range(4):
    panel = box("Shower screen",7.25+.85*sin((i-1.5)*.45),2.6+.85*cos((i-1.5)*.45),.24,.40,.11,1.8,"BC765A")
    panel.rotation_euler.z = -(i-1.5)*.45

# Separate DJ booth. Red roof marker stands in for sculpture.
box('Booth base',-7,0,0,1.7,3.5,.94,blue)
box('DJ counter',-6.28,0,.94,.38,3.55,.12,white)
for y in (-1.55,1.55):
    for x in (-7.7,-6.3):
        box('Booth pier',x,y,.94,.16,.16,1.46,blue)
box('Booth roof',-7,0,2.4,2,3.8,.18,ochre)
box('Turf',-7,0,2.58,1.84,3.64,.05,'779342')
box('Crocodile marker',-7,0,2.63,.55,2.65,.23,red,.11)

b.ops.object.select_all(action='SELECT')
b.ops.export_scene.gltf(filepath=str(out/'Pikes-Pool-R2.glb'),export_format='GLB',use_selection=True)
scene.render.engine='CYCLES'
scene.cycles.use_denoising=False
scene.cycles.samples=5
scene.world=b.data.worlds.new('Day')
scene.world.use_nodes=True
scene.world.node_tree.nodes['Background'].inputs[0].default_value=(.84,.91,1,1)
b.ops.object.light_add(type='SUN',rotation=(.44,-.5,-.25))
b.context.object.data.energy=3
b.context.object.data.angle=.15
b.ops.object.camera_add(location=(10,-22,17))
camera=scene.camera=b.context.object
camera.rotation_euler=(Vector((0,0,1))-camera.location).to_track_quat('-Z','Y').to_euler()
camera.data.type='ORTHO'
camera.data.ortho_scale=20.5
scene.render.resolution_x,scene.render.resolution_y=1440,1050
scene.render.filepath=str(out/'Pikes-Pool-R2.png')
b.ops.render.render(write_still=True)

# Approximate camera parameters from pool_fit.py, fixed for repeatable renders.
camera.data.type='PERSP'
camera.data.sensor_fit='HORIZONTAL'
scene.render.resolution_x,scene.render.resolution_y=1229,1536
for label,x,y,z,yaw,pitch,f in [
        ('P05',.0475,-27.8,5,.038,-.1224,5760.6574),
        ('P01',-7.1859,-10.2436,4.2491,.7133,-.1117,3714.6537)]:
    camera.location=(x,y,z)
    camera.rotation_euler=(pi/2+pitch,0,-yaw)
    camera.data.lens=f*camera.data.sensor_width/1229
    scene.render.filepath=str(out/f'Pikes-{label}.png')
    b.ops.render.render(write_still=True)
