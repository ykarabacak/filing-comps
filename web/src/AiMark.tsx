/** The mark for everything an AI model read: a small square ticket icon and a label, like in an issue tracker. */
export function AiMark() {
  return (
    <span className="ai-mark">
      <svg viewBox="0 0 16 16" width="18" height="18" aria-hidden="true">
        <rect width="16" height="16" rx="3" />
        <path d="M8 2.8 9.4 6.6 13.2 8 9.4 9.4 8 13.2 6.6 9.4 2.8 8 6.6 6.6Z" />
      </svg>
      <b>Read by AI</b>
    </span>
  )
}
