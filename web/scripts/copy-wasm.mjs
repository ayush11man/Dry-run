// Copies MediaPipe's WebAssembly runtime into public/ so the site never depends on a CDN.
import { cpSync, mkdirSync } from "node:fs";
const src = "node_modules/@mediapipe/tasks-vision/wasm";
const dst = "public/mediapipe/wasm";
mkdirSync(dst, { recursive: true });
for (const f of ["vision_wasm_internal.js", "vision_wasm_internal.wasm"]) cpSync(`${src}/${f}`, `${dst}/${f}`);
console.log("MediaPipe wasm copied to", dst);
