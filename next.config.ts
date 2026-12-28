import type { NextConfig } from "next";

const port = Number(process.env.DAYBITES_API_PORT || 8199);
if (!Number.isInteger(port) || port < 1 || port > 65535) throw Error("Invalid API port");

const config: NextConfig = {
  devIndicators: false,
  experimental: { proxyTimeout: 120000 },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `http://127.0.0.1:${port}/api/:path*` }];
  },
};
export default config;
