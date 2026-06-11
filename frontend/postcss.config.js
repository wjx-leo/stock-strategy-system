/**
 * PostCSS 配置文件
 * 
 * 集成 Tailwind CSS 和浏览器前缀自动添加。
 */

module.exports = {
  plugins: {
    /* 引入 Tailwind CSS 处理 */
    tailwindcss: {},
    /* 自动添加浏览器前缀 */
    autoprefixer: {},
  },
};
