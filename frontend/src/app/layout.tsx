/**
 * 全局布局组件
 *
 * 作为 Next.js App Router 的根布局，定义:
 *   - HTML 基础结构
 *   - 全局字体加载
 *   - 全局样式导入
 *   - 顶部导航菜单
 */

import type { Metadata } from 'next';
import '@/app/globals.css';
import Navigation from '@/components/Navigation';

/** 全局元数据配置 */
export const metadata: Metadata = {
  title: '股票策略验证系统',
  description: '股票策略验证、回测与模拟交易系统',
};

/**
 * 根布局组件
 *
 * @param children 子组件
 */
export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="zh-CN">
      <head>
        {/* 预连接字体 CDN，提升加载速度 */}
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link
          rel="preconnect"
          href="https://fonts.gstatic.com"
          crossOrigin="anonymous"
        />
      </head>
      <body className="font-sans antialiased bg-gray-50 text-gray-900">
        {/* 主内容区域 */}
        <div className="min-h-screen flex flex-col">
          {/* 顶部导航菜单 */}
          <Navigation />
          {/* 页面内容 */}
          <main className="flex-1">
            {children}
          </main>
        </div>
      </body>
    </html>
  );
}
