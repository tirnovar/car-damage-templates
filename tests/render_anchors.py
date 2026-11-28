"""Overlay zones.json anchors (red) and centroids (blue) on the imported glb."""
import bpy, sys, math, json
from mathutils import Vector
glb, zj, out = sys.argv[sys.argv.index("--") + 1:][:3]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=glb)
sc = bpy.context.scene
def mat(name, col):
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"); b.inputs["Base Color"].default_value = col
    b.inputs["Emission Color"].default_value = col; b.inputs["Emission Strength"].default_value = 1.5
    return m
red, blue = mat("red", (1, 0.05, 0.05, 1)), mat("blue", (0.05, 0.2, 1, 1))
bpy.ops.mesh.primitive_ico_sphere_add(radius=0.022, subdivisions=1); proto = bpy.context.object
data = json.load(open(zj))
def put(p, m, n=None):
    o = proto.copy(); o.data = proto.data.copy(); o.data.materials.append(m)
    g = Vector((p[0], -p[2], p[1]))                     # glTF -> Blender
    if n: g += 0.01 * Vector((n[0], -n[2], n[1]))
    o.location = g; sc.collection.objects.link(o)
for z in data["zones"].values():
    for a in z["anchors"].values(): put(a["position"], red, a["normal"])
    put(z["centroid"], blue)
proto.hide_render = True
w = bpy.data.worlds.new("w"); w.use_nodes = True
bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND"); bg.inputs[0].default_value = (0.6, 0.64, 0.7, 1); bg.inputs[1].default_value = 0.7
sc.world = w
sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN")); sun.data.energy = 3; sun.rotation_euler = (math.radians(50), 0, math.radians(25)); sc.collection.objects.link(sun)
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); sc.collection.objects.link(cam); sc.camera = cam
sc.render.engine = "BLENDER_EEVEE"; sc.render.resolution_x, sc.render.resolution_y = 1200, 680
L = data["dimensions"]["length"]
for name, pos in (("fl", (4.6, -5.8, 2.6)), ("rr", (-4.6, 5.8, 2.6))):
    cam.location = pos; cam.rotation_euler = (Vector((0, 0, 0.6)) - Vector(pos)).to_track_quat("-Z", "Y").to_euler()
    sc.render.filepath = "%s/dbg_anchors_%s.png" % (out, name); bpy.ops.render.render(write_still=True); print("VIEW", name, flush=True)
