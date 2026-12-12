import type { NextConfig } from "next";

/**
 * @diffusionstudio/vits-web (giọng Piper của "Nghe báo cáo") kèm file emscripten có `require("fs" | "path" | "crypto")`
 * cho nhánh Node — không bao giờ chạy trên trình duyệt, nhưng bundler vẫn phải giải được tên module.
 * Phía browser trỏ về module rỗng; phía server (Node) giữ module thật.
 */
const NODE_ONLY = ["fs", "path", "crypto"] as const;

const nextConfig: NextConfig = {
  reactStrictMode: true,
  // Tắt nút dev indicator ("N") của Next.js: đè lên avatar sidebar / góc màn, không cần khi demo.
  devIndicators: false,
  // `next dev --turbopack`.
  turbopack: {
    resolveAlias: Object.fromEntries(NODE_ONLY.map((m) => [m, { browser: "./lib/empty-module.ts" }])),
  },
  // `next build` (webpack).
  webpack(config, { isServer }) {
    if (!isServer) {
      config.resolve.fallback = { ...config.resolve.fallback, ...Object.fromEntries(NODE_ONLY.map((m) => [m, false])) };
    }
    return config;
  },
};

export default nextConfig;
