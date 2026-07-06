/** @type {import('next').NextConfig} */
// Proxy /api/* → FastAPI (mặc định 127.0.0.1:17071). Nhờ vậy trình duyệt chỉ nói chuyện với
// Next, backend nằm trên localhost — chỉ cần expose 1 port. Đổi bằng env BACKEND_URL khi deploy.
const BACKEND = process.env.BACKEND_URL || "http://127.0.0.1:17071";

const nextConfig = {
  // Box này có 384 CPU nhưng cgroup pids.max=1024 → Next spawn worker theo số CPU sẽ chạm
  // trần và lỗi spawn EAGAIN. Giới hạn 1 worker cho bước tạo trang tĩnh.
  // Real-model generation runs 30-70s+; Next's rewrites proxy hard-times-out at 30s otherwise.
  experimental: { cpus: 1, workerThreads: false, proxyTimeout: 180_000 },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${BACKEND}/api/:path*` }];
  },
};

export default nextConfig;
