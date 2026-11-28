"""glb export plus the per-template zone map (<body_type>.zones.json)."""
import json

import bpy

import zones


def to_blender(p, length):
    """Car frame -> Blender (front faces -Y, Z up, centred on the length)."""
    return (p[1], p[0] - length / 2, p[2])


def to_gltf(p, length):
    """Car frame -> glTF / three.js, identical to what the glb exporter produces."""
    return (p[1], p[2], length / 2 - p[0])


def skin_triangles(mesh, length):
    """Outer-skin triangles of a zone mesh in glTF space (re-wound: the car frame is left-handed)."""
    v = [to_gltf(p, length) for p in mesh["verts"]]
    tris = []
    for f, s in zip(mesh["faces"], mesh["skin"]):
        if s:
            # fan from a vertex chosen by position, so mirrored faces of the two sides of the car split alike
            k = min(range(len(f)), key=lambda n: (round(abs(v[f[n]][0]), 6), v[f[n]][1], v[f[n]][2]))
            f = f[k:] + f[:k]
            tris += [(v[f[0]], v[c], v[b]) for b, c in zip(f[1:], f[2:])]
    return tris


def write_zones_json(path, body_type, params, meshes):
    length = params["length"]
    data = {
        "body_type": body_type,
        "units": "m",
        "coordinate_system": "glTF / three.js: +Y up, +Z front of car, +X car's left, origin on the ground at mid-length",
        "pin_id": "<zone>.<row>.<column>",
        "dimensions": {k: v for k, v in params.items() if isinstance(v, (int, float))},
        "zones": {z: zones.zone_metrics(z, skin_triangles(meshes[z], length)) for z in zones.zones_for(body_type)},
    }
    with open(path, "w") as fh:
        json.dump(data, fh, indent=1)


def export_glb(path):
    """Plain glb: no Draco, no meshopt (three.js in artifacts cannot decode them)."""
    bpy.ops.export_scene.gltf(
        filepath=str(path), export_format="GLB", export_apply=True, export_yup=True,
        export_draco_mesh_compression_enable=False, export_meshopt_compression_enable=False,
        export_texcoords=False, export_normals=True, export_vertex_color="ACTIVE", export_attributes=True,
        export_cameras=False, export_lights=False, export_animations=False,
    )
