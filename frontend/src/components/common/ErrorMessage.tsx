/**
 * 错误提示组件
 * 
 * 用于显示请求失败、数据加载错误等场景。
 * 支持重试操作。
 */

'use client';

interface ErrorMessageProps {
  /** 错误消息 */
  message?: string;
  /** 重试按钮点击事件 */
  onRetry?: () => void;
}

/**
 * 错误提示组件
 * 
 * @param message 错误消息
 * @param onRetry 重试回调
 */
export default function ErrorMessage({
  message = '数据加载失败，请稍后重试',
  onRetry,
}: ErrorMessageProps) {
  return (
    <div className="flex flex-col items-center justify-center py-16 px-4">
      {/* 错误图标 */}
      <div className="w-20 h-20 bg-red-50 rounded-full flex items-center justify-center mb-4">
        <svg
          className="w-10 h-10 text-red-500"
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
        >
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            strokeWidth={1.5}
            d="M12 9v3.75m9-.75a9 9 0 11-18 0 9 9 0 0118 0zm-9 3.75h.008v.008H12v-.008z"
          />
        </svg>
      </div>

      {/* 错误消息 */}
      <p className="text-gray-700 font-medium">{message}</p>

      {/* 重试按钮 */}
      {onRetry && (
        <button
          onClick={onRetry}
          className="btn-secondary mt-4"
        >
          重新加载
        </button>
      )}
    </div>
  );
}
