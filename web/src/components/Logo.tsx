/** 平台标志：翻开的书 + 一点朱砂（学习伙伴）。不使用学校校徽，避免被误认为官方产品。 */
export default function Logo({size = 36}: {size?: number}) {
  return <svg className="xb-logo" width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
    <defs><linearGradient id="xb-logo-g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#5b6cf0"/><stop offset="1" stopColor="#2b37a8"/></linearGradient></defs>
    <rect width="64" height="64" rx="16" fill="url(#xb-logo-g)"/>
    <path d="M14 22c7-3 13-3 18 1v24c-5-4-11-4-18-1z" fill="#fff" opacity=".95"/>
    <path d="M50 22c-7-3-13-3-18 1v24c5-4 11-4 18-1z" fill="#fff" opacity=".72"/>
    <circle cx="47" cy="15" r="5" fill="#ff8a65"/>
  </svg>;
}
