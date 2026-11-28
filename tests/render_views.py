"""Import an exported glb and render diagnostic views (independent of the generator scene)."""
import bpy, sys, math
from mathutils import Vector
glb, out = sys.argv[sys.argv.index("--") + 1:][:2]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=glb)
sc = bpy.context.scene
w = bpy.data.worlds.new("w"); w.use_nodes = True
bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND"); bg.inputs[0].default_value = (0.6, 0.64, 0.7, 1); bg.inputs[1].default_value = 0.7
sc.world = w
sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN")); sun.data.energy = 3.5; sun.rotation_euler = (math.radians(50), 0, math.radians(25)); sc.collection.objects.link(sun)
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); sc.collection.objects.link(cam); sc.camera = cam
sc.render.engine = "BLENDER_EEVEE"; sc.eevee.use_raytracing = True; sc.eevee.use_fast_gi = True
sc.render.resolution_x, sc.render.resolution_y = 1100, 620
# name: (camera position, target, ortho scale or None)
V = {
 "side": ((9, 0, 0.75), (0, 0, 0.75), 5.2), "top": ((0, 0, 9), (0, 0, 0), 5.2), "front": ((0, -9, 0.75), (0, 0, 0.75), 2.6), "rear": ((0, 9, 0.75), (0, 0, 0.75), 2.6),
 "rear_corner": ((1.9, 3.6, 1.5), (0.6, 2.1, 0.85), None), "front_corner": ((1.9, -3.6, 1.2), (0.6, -2.1, 0.55), None), "wheel": ((2.6, -2.0, 0.5), (0.9, -1.45, 0.33), None),
}
for name in (sys.argv[sys.argv.index("--") + 3:] or V):
    pos, tgt, ortho = V[name]
    cam.data.type = "ORTHO" if ortho else "PERSP"
    if ortho: cam.data.ortho_scale = ortho
    else: cam.data.lens = 50
    cam.location = pos
    cam.rotation_euler = (Vector(tgt) - Vector(pos)).to_track_quat("-Z", "Y").to_euler()
    sc.render.filepath = "%s/dbg_%s.png" % (out, name)
    bpy.ops.render.render(write_still=True)
    print("VIEW", name, flush=True)
