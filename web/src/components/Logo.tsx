/** 平台标志：砚墨星穹底 + 星轨虚线细弧 + 宣纸白翻开的书卷 + 鎏金四角北极星芒。不使用学校校徽，避免被误认为官方产品。 */
export default function Logo({size = 36}: {size?: number}) {
  return <svg className="sp-logo" width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
    <rect width="64" height="64" rx="16" fill="var(--sp-inverse)"/>
    <rect x="1" y="1" width="62" height="62" rx="15" fill="none" stroke="var(--sp-inverse-overlay)" strokeWidth="1.5"/>
    <path d="M10 47 A 32 15 0 0 1 54 19" fill="none" stroke="var(--sp-star-gold)" strokeWidth="1.5" strokeDasharray="3.5 3.5" opacity=".72"/>
    <path d="M14.5 22.5c6.8-3 12.8-2.8 17.5 1.3v22.2c-4.7-3.8-10.7-4-17.5-1.1z" fill="var(--sp-on-inverse)" opacity=".96"/>
    <path d="M49.5 22.5c-6.8-3-12.8-2.8-17.5 1.3v22.2c4.7-3.8 10.7-4 17.5-1.1z" fill="var(--sp-on-inverse)" opacity=".74"/>
    <path d="M48 10.5l1.7 4.3 4.3 1.7-4.3 1.7-1.7 4.3-1.7-4.3-4.3-1.7 4.3-1.7z" fill="var(--sp-star-gold)"/>
  </svg>;
}
