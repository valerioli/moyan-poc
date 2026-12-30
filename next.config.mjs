const protections = {
  'X-Content-Type-Options':'nosniff',
  'Content-Security-Policy':"default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; connect-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'",
  'X-Robots-Tag':'noindex, nofollow, noarchive',
  'X-Frame-Options':'DENY',
  'Permissions-Policy':'camera=(), microphone=(), geolocation=()',
  'Referrer-Policy':'no-referrer',
  'Cache-Control':'private, no-store',
  'X-Application':'moyan-poc'
};
export default {
  poweredByHeader: false,
  async rewrites() {return [{source:'/',destination:'/index.html'}]},
  async headers() {return [{source:'/:path*',headers:Object.entries(protections).map(([key,value])=>({key,value}))}]}
};
