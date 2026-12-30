import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";
export default defineConfig({
  plugins: [vue()],
  server: {
    proxy: {
      "^/(leads|analyze|reviews|health|enterprises)": "http://127.0.0.1:8765",
    },
  },
});
