/** @type {import('tailwindcss').Config} */

/**
 * Tailwind CSS 配置文件
 * 
 * 自定义主题颜色、字体、间距等设计系统变量。
 * 扫描 src 目录下的所有组件文件以生成对应的 CSS。
 */

module.exports = {
  /* 暗色模式配置：通过 class 切换 */
  darkMode: 'class',

  /* 扫描路径 - 只扫描实际使用的组件 */
  content: [
    './src/**/*.{js,ts,jsx,tsx,mdx}',
  ],

  /* 主题扩展 */
  theme: {
    extend: {
      /* 自定义颜色 */
      colors: {
        /* 主色调 - 蓝色系 */
        primary: {
          50: '#eff6ff',
          100: '#dbeafe',
          200: '#bfdbfe',
          300: '#93c5fd',
          400: '#60a5fa',
          500: '#3b82f6',
          600: '#2563eb',
          700: '#1d4ed8',
          800: '#1e40af',
          900: '#1e3a8a',
        },
        /* 股票涨跌色 */
        stock: {
          up: '#ef4444',      /* 上涨 - 红色 */
          down: '#22c55e',    /* 下跌 - 绿色 */
          flat: '#6b7280',    /* 平盘 - 灰色 */
        },
        /* 背景色 */
        background: {
          DEFAULT: '#ffffff',
          dark: '#0f172a',
          card: '#f8fafc',
          'card-dark': '#1e293b',
        },
      },

      /* 自定义字体 */
      fontFamily: {
        sans: ['Inter', 'system-ui', 'sans-serif'],
        mono: ['JetBrains Mono', 'monospace'],
      },

      /* 自定义阴影 */
      boxShadow: {
        'card': '0 1px 3px 0 rgb(0 0 0 / 0.1), 0 1px 2px -1px rgb(0 0 0 / 0.1)',
        'card-hover': '0 10px 15px -3px rgb(0 0 0 / 0.1), 0 4px 6px -4px rgb(0 0 0 / 0.1)',
      },

      /* 自定义动画 */
      animation: {
        'fade-in': 'fadeIn 0.3s ease-in-out',
        'slide-up': 'slideUp 0.3s ease-out',
      },
      keyframes: {
        fadeIn: {
          '0%': { opacity: '0' },
          '100%': { opacity: '1' },
        },
        slideUp: {
          '0%': { transform: 'translateY(10px)', opacity: '0' },
          '100%': { transform: 'translateY(0)', opacity: '1' },
        },
      },
    },
  },

  /* 插件 */
  plugins: [],
};
