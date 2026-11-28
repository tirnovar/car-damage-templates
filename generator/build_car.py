"""Build one car template.

    blender -b -P generator/build_car.py -- --type sedan [--no-previews] [--out DIR]

Writes templates/<type>.glb, templates/<type>.zones.json and four preview PNGs. --out builds into another
directory instead: templates/ is what the skill reads, so work in progress and regression checks stay out of it.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import export  # noqa: E402
import zones  # noqa: E402
from parts import bed, body_shell, bumpers, doors, glass, lights, wheels  # noqa: E402

TEMPLATES = HERE.parent / "templates"
TRI_MIN, TRI_MAX = 5000, 60000
BUILDABLE = ("sedan", "hatchback", "suv_compact", "estate", "van", "van_large", "convertible")
CLASSIFIERS = (lights.classify, glass.classify, bumpers.classify, doors.classify, body_shell.classify)
POCKETERS = (bumpers.pockets, body_shell.pockets)
# one neutral material per category: base colour, roughness, metallic
MATERIALS = {
    "paint": ((0.36, 0.39, 0.43), 0.32, 0.0),
    "glass": ((0.06, 0.08, 0.10), 0.06, 0.0),
    "rubber": ((0.62, 0.63, 0.65), 0.5, 0.0),     # rim silver; the tyre is tinted down to black
    "light": ((0.92, 0.92, 0.90), 0.15, 0.0),
    "trim": ((0.70, 0.71, 0.73), 0.4, 0.0),       # chrome; plastic trim is tinted down to black
}
# Detail colours (linear RGB). They are stored per face as vertex colours (COLOR_0), i.e. as a
# multiplier of the category's base colour, so a zone keeps one material and one primitive.
PALETTE = {
    "black": (0.012, 0.012, 0.014), "gap": (0.008, 0.008, 0.01), "tyre": (0.016, 0.016, 0.017), "disc": (0.09, 0.09, 0.10),
    "rim": (0.62, 0.63, 0.65), "chrome": (0.70, 0.71, 0.73), "white": (0.92, 0.92, 0.90), "lens": (0.66, 0.68, 0.72),
    "lens_dark": (0.10, 0.11, 0.13), "red": (0.42, 0.012, 0.012), "red_hi": (0.85, 0.07, 0.04), "blue": (0.02, 0.08, 0.42),
    "mirror": (0.20, 0.23, 0.27), "steel": (0.34, 0.35, 0.37), "housing": (0.17, 0.18, 0.20),
    "amber": (0.90, 0.36, 0.02), "red_dark": (0.10, 0.008, 0.008), "mesh": (0.045, 0.047, 0.05),
}
DEFAULT_TINT = {"rubber": "tyre", "trim": "black"}
VIEWS = {"front_left": (1, -1), "front_right": (-1, -1), "rear_left": (1, 1), "rear_right": (-1, 1)}


def material(category):
    mat = bpy.data.materials.get(category)
    if mat is None:
        colour, rough, metal = MATERIALS[category]
        mat = bpy.data.materials.new(category)
        mat.use_nodes = True
        bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        bsdf.inputs["Base Color"].default_value = (*colour, 1.0)
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = metal
        mat.diffuse_color = (*colour, 1.0)
    return mat


def make_object(zone_id, mesh, length):
    me = bpy.data.meshes.new(zone_id)
    # faces are re-wound because the car frame is left-handed
    me.from_pydata([export.to_blender(v, length) for v in mesh["verts"]], [], [f[::-1] for f in mesh["faces"]])
    category = zones.ZONES[zone_id].category
    base = MATERIALS[category][0]
    colours = []
    for f, tint in zip(mesh["faces"], mesh["tint"]):
        tint = tint or DEFAULT_TINT.get(category)
        rgb = [min(1.0, PALETTE[tint][k] / base[k]) for k in range(3)] if tint else [1.0, 1.0, 1.0]
        colours += (rgb + [1.0]) * len(f)
    me.color_attributes.new("Color", "FLOAT_COLOR", "CORNER").data.foreach_set("color", colours)
    # _ABS: 1 where the face has a fixed palette colour, 0 where it carries the category colour (the car's paint)
    fixed = [float(bool(tint or DEFAULT_TINT.get(category))) for f, tint in zip(mesh["faces"], mesh["tint"]) for _ in f]
    me.attributes.new("_ABS", "FLOAT", "CORNER").data.foreach_set("value", fixed)
    changed = me.validate()
    if changed:
        print("warning: %s had invalid geometry removed" % zone_id, flush=True)
    me.shade_smooth()
    me.set_sharp_from_angle(angle=math.radians(50))
    if not changed and any(mesh.get("fn", ())):
        # sheet metal is shaded with the normals of the whole shell, so panels cut from it reflect as one surface
        fn = mesh["fn"] + [None] * (len(mesh["faces"]) - len(mesh["fn"]))
        me.normals_split_custom_set([(n[1], n[0], n[2]) if n else (0.0, 0.0, 0.0)
                                     for f, ns in zip(mesh["faces"], fn) for n in (ns[::-1] if ns else [None] * len(f))])
    me.materials.append(material(category))
    obj = bpy.data.objects.new(zone_id, me)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def triangles(objs):
    return sum(len(p.vertices) - 2 for o in objs for p in o.data.polygons)


def decimate_to_budget(objs):
    """Only kicks in if a param set pushes the grid over budget; the grid is sized to land inside it."""
    total = triangles(objs)
    if total > TRI_MAX:
        for o in objs:
            o.modifiers.new("budget", "DECIMATE").ratio = 0.95 * TRI_MAX / total
        deps = bpy.context.evaluated_depsgraph_get()
        for o in objs:
            # shortcut: zones.json is computed from the undecimated skin (differs by millimetres); recompute from the final mesh if this ever triggers for real
            me = bpy.data.meshes.new_from_object(o.evaluated_get(deps))
            o.modifiers.clear()
            o.data = me
        total = triangles(objs)
    if not TRI_MIN <= total <= TRI_MAX:
        sys.exit("triangle budget violated: %d" % total)
    return total


def render_previews(body_type, length, out):
    scene = bpy.context.scene
    # show the vertex colours: base colour x COLOR_0, as three.js renders the glb
    for obj in [o for o in scene.objects if o.type == "MESH"]:
        me, base = obj.data, MATERIALS[zones.ZONES[obj.name].category][0]
        buf = [0.0] * (4 * len(me.loops))
        me.color_attributes["Color"].data.foreach_get("color", buf)
        me.color_attributes.new("Shown", "FLOAT_COLOR", "CORNER").data.foreach_set(
            "color", [v * base[k % 4] if k % 4 < 3 else 1.0 for k, v in enumerate(buf)])
    for mat in bpy.data.materials:
        node = mat.node_tree.nodes.new("ShaderNodeVertexColor")
        node.layer_name = "Shown"
        bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        mat.node_tree.links.new(node.outputs["Color"], bsdf.inputs["Base Color"])
    # sky gradient so paint and glass have something to reflect
    world = bpy.data.worlds.new("preview")
    world.use_nodes = True
    nodes, links = world.node_tree.nodes, world.node_tree.links
    bg = next(n for n in nodes if n.type == "BACKGROUND")
    coord, split, ramp = nodes.new("ShaderNodeTexCoord"), nodes.new("ShaderNodeSeparateXYZ"), nodes.new("ShaderNodeValToRGB")
    links.new(coord.outputs["Generated"], split.inputs[0])
    links.new(split.outputs[2], ramp.inputs[0])
    ramp.color_ramp.elements[0].color = (0.86, 0.88, 0.90, 1.0)
    ramp.color_ramp.elements[1].color = (0.30, 0.42, 0.62, 1.0)
    ramp.color_ramp.elements.new(0.3).color = (0.55, 0.64, 0.78, 1.0)
    links.new(ramp.outputs[0], bg.inputs[0])
    bg.inputs[1].default_value = 0.8
    scene.world = world
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy = 2.6
    sun.data.angle = math.radians(8)
    sun.rotation_euler = (math.radians(50), 0.0, math.radians(25))
    ground = bpy.data.meshes.new("ground")
    ground.from_pydata([(-40, -40, 0), (40, -40, 0), (40, 40, 0), (-40, 40, 0)], [], [[0, 1, 2, 3]])
    ground_obj = bpy.data.objects.new("ground", ground)
    gmat = bpy.data.materials.new("ground")
    gmat.use_nodes = True
    next(n for n in gmat.node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Base Color"].default_value = (0.20, 0.20, 0.21, 1.0)
    ground.materials.append(gmat)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    cam.data.lens = 50
    for o in (sun, ground_obj, cam):
        scene.collection.objects.link(o)
    scene.camera = cam
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x, scene.render.resolution_y = 1280, 720
    scene.render.image_settings.file_format = "PNG"
    scene.eevee.use_raytracing = True      # contact shading so the panel gaps read as lines
    scene.eevee.use_fast_gi = True
    scene.view_settings.exposure = -0.7
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except TypeError:
        pass
    target = Vector((0.0, 0.0, 0.62))
    dist, az, el = 1.62 * length, math.radians(38), math.radians(16)
    for n, (name, (side, end)) in enumerate(VIEWS.items(), 1):
        cam.location = target + dist * Vector((side * math.sin(az) * math.cos(el), end * math.cos(az) * math.cos(el), math.sin(el)))
        cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = str(out / "previews" / ("%s_%s.png" % (body_type, name)))
        bpy.ops.render.render(write_still=True)
        print("[%s] preview %d/%d %s" % (body_type, n, len(VIEWS), name), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--type", required=True, choices=zones.BODY_TYPES)
    ap.add_argument("--no-previews", action="store_true")
    ap.add_argument("--out", type=Path, default=TEMPLATES)
    args = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    body_type = args.type
    params = json.loads((HERE / "params" / (body_type + ".json")).read_text())
    if body_type not in BUILDABLE:
        sys.exit("%s is not built yet: body types are added one at a time" % body_type)

    print("[%s] 1/5 body surface" % body_type, flush=True)
    d = body_shell.Design(params, body_type)
    meshes = body_shell.assemble(d, body_shell.build(d), CLASSIFIERS, POCKETERS)
    print("[%s] 2/5 wheels, mirrors, plates" % body_type, flush=True)
    meshes.update(wheels.build(d))
    meshes.update(doors.mirrors(d))
    meshes.update(bumpers.plates(d))
    for part in (lights, bumpers, doors, glass, body_shell):
        for zone_id, extra in part.details(d).items():
            meshes[zone_id] = body_shell.merge(meshes[zone_id], extra)
    if d.rear == "bed":
        meshes.update(bed.build(d))
    expected = set(zones.zones_for(body_type))
    if set(meshes) != expected:
        sys.exit("zone mismatch: missing %s, unknown %s" % (sorted(expected - set(meshes)), sorted(set(meshes) - expected)))

    print("[%s] 3/5 Blender objects" % body_type, flush=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    objs = [make_object(z, meshes[z], d.L) for z in zones.zones_for(body_type)]
    total = decimate_to_budget(objs)

    print("[%s] 4/5 export" % body_type, flush=True)
    out = args.out.resolve()
    (out / "previews").mkdir(parents=True, exist_ok=True)
    export.write_zones_json(out / (body_type + ".zones.json"), body_type, params, meshes)
    export.export_glb(out / (body_type + ".glb"))
    if not args.no_previews:
        print("[%s] 5/5 previews" % body_type, flush=True)
        render_previews(body_type, d.L, out)
    print("[%s] done: %d zones, %d triangles, roof length %.2f m, %d stations"
          % (body_type, len(objs), total, d.roof_length, len(d.xs)), flush=True)


main()
