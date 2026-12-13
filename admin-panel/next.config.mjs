/** @type {import('next').NextConfig} */
const rawApiUrl = (process.env.NEXT_PUBLIC_API_URL || 'https://kinochi-project-alpha.onrender.com/api/v1').trim().replace(/\/+$/, '');
const apiUrl = rawApiUrl.endsWith('/api/v1') ? rawApiUrl : `${rawApiUrl}/api/v1`;
const backendBase = apiUrl.replace(/\/api\/v1\/?$/, '');

const nextConfig = {
  output: "standalone",
  async rewrites() {
    return [
      {
        source: '/api/:path*',
        destination: `${backendBase}/api/:path*`,
      },
    ]
  },
}
export default nextConfig;
