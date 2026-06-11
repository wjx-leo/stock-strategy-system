/**
 * 加载状态组件
 * 
 * 用于页面或数据加载时的占位展示。
 * 支持全屏加载和局部加载两种模式。
 */

'use client';

interface LoadingProps {
  /** 是否全屏加载 */
  fullScreen?: boolean;
  /** 加载提示文字 */
  text?: string;
  /** 尺寸: sm | md | lg */
  size?: 'sm' | 'md' | 'lg';
}

/**
 * 加载状态组件
 * 
 * @param fullScreen 是否全屏模式
 * @param text 提示文字
 * @param size 旋转器尺寸
 */
export default function Loading({
  fullScreen = false,
  text = '加载中...',
  size = 'md',
}: LoadingProps) {
  /** 根据尺寸确定类名 */
  const sizeClasses = {
    sm: 'w-4 h-4 border-2',
    md: 'w-8 h-8 border-3',
    lg: 'w-12 h-12 border-4',
  };

  return (
    <div
      className={`flex flex-col items-center justify-center space-y-3 ${
        fullScreen ? 'fixed inset-0 bg-white/80 z-50' : 'py-8'
      }`}
    >
      {/* 旋转加载器 */}
      <div
        className={`${sizeClasses[size]} border-primary-200 border-t-primary-600 rounded-full animate-spin`}
      />
      {/* 提示文字 */}
      {text && (
        <p className="text-sm text-gray-500">{text}</p>
      )}
    </div>
  );
}
