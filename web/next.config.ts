import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  // Tắt nút dev indicator ("N") của Next.js: đè lên avatar sidebar / góc màn, không cần khi demo.
  devIndicators: false,
};

export default nextConfig;
