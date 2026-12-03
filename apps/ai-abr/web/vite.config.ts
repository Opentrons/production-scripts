import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import path from "node:path";
import { defineConfig, type Plugin } from "vite";

// @opentrons/shared-data builds its `labwareImages` export (~26 MB of inlined JPEGs) with a top-level call,
// which pins every image into the bundle. Nothing here reads `labwareImages`, so mark that call pure.
function dropLabwareImages(): Plugin {
  const init = /\nlet (\w+) = \{\};\nfunction (\w+)\(\) \{\n {2}\1 = \w+\(\w+\);\n\}\n\2\(\);\n/;
  return {
    name: "drop-opentrons-labware-images",
    apply: "build",
    transform(code, id) {
      if (!id.includes("/@opentrons/shared-data/lib/index.mjs")) return;
      if (!init.test(code)) {
        this.warn("labwareImages initializer not found; the bundle will include ~26 MB of labware images.");
        return;
      }
      return { code: code.replace(init, (match, _map, fn) => match.replace(`\n${fn}();\n`, `\n/* @__PURE__ */ ${fn}();\n`)), map: null };
    },
  };
}

export default defineConfig({
  base: process.env.VITE_BASE_PATH || '/',
  plugins: [react(), tailwindcss(), dropLabwareImages()],
  resolve: { alias: { "@": path.resolve(import.meta.dirname, "src") } },
  server: {
    port: 5173,
    proxy: { "/api": { target: "http://127.0.0.1:8765", ws: true } },
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes("react-markdown")) return "markdown";
          if (id.includes("@tanstack")) return "router";
        },
      },
    },
  },
});
