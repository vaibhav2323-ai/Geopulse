import type { NextConfig } from "next";

// GeoPulse frontend is a client-rendered application that talks to the FastAPI backend.
// `output: "export"` produces static files in ./out that can be deployed to Vercel (or any static host)
// and can also be served by the FastAPI backend itself for an all-in-one laptop setup.
const nextConfig: NextConfig = {
  output: "export",
  trailingSlash: true,
  images: { unoptimized: true },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
