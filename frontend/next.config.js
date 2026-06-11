/** @type {import('next').NextConfig} */

/**
 * Next.js 配置文件
 * 
 * 配置说明:
 *   - images: 图片域名白名单
 *   - async rewrites: API 代理配置（开发环境将 /api/* 请求转发到后端）
 *   - webpack: 自定义 webpack 配置（针对 ECharts 优化）
 */

const nextConfig = {
  /* 开启严格模式，帮助发现潜在问题 */
  reactStrictMode: true,

  /* 实验性功能 */
  experimental: {
    /* 启用服务器组件 */
    serverComponentsExternalPackages: ['echarts'],
  },

  /* 图片域名白名单（允许外部图片源） */
  images: {
    remotePatterns: [
      {
        protocol: 'https',
        hostname: '**.stockphoto.com',
      },
    ],
  },

  /* API 代理重写（开发环境使用） */
  async rewrites() {
    return [
      {
        /* 将前端 /api/* 请求代理到后端 FastAPI 服务 */
        source: '/api/:path*',
        destination: 'http://localhost:8010/api/:path*',
      },
    ];
  },

  /* 自定义 webpack 配置 */
  webpack: (config, { isServer }) => {
    /* 
     * ECharts 在服务端渲染 (SSR) 时可能报错，
     * 因此在服务端打包时排除 ECharts
     */
    if (isServer) {
      config.externals.push({
        'echarts': 'echarts',
        'echarts-for-react': 'echarts-for-react',
      });
    }

    return config;
  },
};

module.exports = nextConfig;
