// Loads a glb with the three.js r128 GLTFLoader (the version the artifact viewer uses) and prints its meshes.
import { readFileSync } from "node:fs";
import { REVISION } from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";

const buf = readFileSync(process.argv[2]);
const data = buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength);
new GLTFLoader().parse(data, "", (gltf) => {
  const meshes = {};
  gltf.scene.traverse((o) => {
    if (!o.isMesh) return;
    const g = o.geometry;
    g.computeBoundingBox();
    meshes[o.name] = {
      triangles: (g.index ? g.index.count : g.attributes.position.count) / 3,
      min: g.boundingBox.min.toArray(),
      max: g.boundingBox.max.toArray(),
      hasNormals: !!g.attributes.normal,
      hasColors: !!g.attributes.color && o.material.vertexColors === true,
    };
  });
  console.log(JSON.stringify({ revision: REVISION, meshes }));
}, (err) => { console.error(String(err)); process.exit(1); });
