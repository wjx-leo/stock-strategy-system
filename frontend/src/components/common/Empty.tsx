/**
 * 空状态组件
 * 
 * 当列表或数据为空时显示的占位提示。
 * 支持自定义图标和操作按钮。
 */

'use client';

interface EmptyProps {
  /** 提示文字 */
  text?: string;
  /** 描述文字 */
  description?: string;
  /** 操作按钮文本 */
  actionText?: string;
  /** 操作按钮点击事件 */
  onAction?: () => void;
}

/**
 * 空状态组件
 * 
 * @param text 主提示文字
 * @param description 描述文字
 * @param actionText 操作按钮文本
 * @param onAction 操作按钮点击事件
 */
export default function Empty({
  text = '暂无数据',
  description,
  actionText,
  onAction,
}: EmptyProps) {
  return (
    <div className="flex flex-col items-center justify-center py-16 px-4">
      {/* 空状态图标 */}
      <div className="w-20 h-20 bg-gray-100 rounded-full flex items-center justify-center mb-4">
        <svg
          className="w-10 h-10 text-gray-400"
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
        >
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            strokeWidth={1.5}
            d="M20 13V6a2 2 0 00-2-2H6a2 2 0 00-2 2v7m16 0v5a2 2 0 01-2 2H6a2 2 0 01-2-2v-5m16 0h-2.586a1 1 0 00-.707.293l-2.414 2.414a1 1 0 01-.707.293h-3.172a1 1 0 01-.707-.293l-2.414-2.414A1 1 0 006.586 13H4"
          />
        </svg>
      </div>

      {/* 提示文字 */}
      <p className="text-gray-500 font-medium">{text}</p>

      {/* 描述文字 */}
      {description && (
        <p className="text-gray-400 text-sm mt-1">{description}</p>
      )}

      {/* 操作按钮 */}
      {actionText && onAction && (
        <button
          onClick={onAction}
          className="btn-primary mt-4"
        >
          {actionText}
        </button>
      )}
    </div>
  );
}
