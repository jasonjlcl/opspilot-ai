import { defineConfig, loadEnv } from "vite";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, ".", "OPSPILOT_WEB_API_PORT");
  const apiPort = Number(env.OPSPILOT_WEB_API_PORT ?? "8000");
  if (!Number.isInteger(apiPort) || apiPort < 1 || apiPort > 65535) {
    throw new Error("OPSPILOT_WEB_API_PORT must be a valid TCP port");
  }
  return {
    server: {
      host: "127.0.0.1",
      port: 5173,
      strictPort: true,
      proxy: {
        "/api": "http://127.0.0.1:" + apiPort,
      },
    },
  };
});
