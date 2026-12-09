import type {Weather} from '../api';

/** 鎏金四角星芒小符号（✦） */
export function StarSpark({size = 12}: {size?: number}) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="none" className="sp-star-spark" aria-hidden="true">
      <path d="M8 1l1.8 5.2L15 8l-5.2 1.8L8 15l-1.8-5.2L1 8l5.2-1.8z" fill="currentColor"/>
    </svg>
  );
}

/** 砚墨星穹背景星图（天球赤道经纬细弧 + 北斗七星宿连线 + 北极四角星芒 + 微光星尘） */
export function StarChartOverlay() {
  return (
    <svg viewBox="0 0 420 190" className="sp-star-chart" fill="none" aria-hidden="true">
      <path d="M80 -10 A 260 190 0 0 0 430 145" stroke="var(--sp-astrolabe-arc)" strokeWidth="0.65" strokeDasharray="3 4" opacity="0.45"/>
      <path d="M165 -20 A 210 155 0 0 0 430 95" stroke="var(--sp-star-gold)" strokeWidth="0.6" strokeDasharray="2 4" opacity="0.42"/>
      {/* 北斗七星宿细连线 */}
      <polyline points="215,38 248,32 274,46 302,54 314,82 352,78 364,48" stroke="var(--sp-star-gold)" strokeWidth="0.85" strokeDasharray="2 2" opacity="0.68"/>
      <circle cx="215" cy="38" r="1.8" fill="var(--sp-on-inverse)"/>
      <circle cx="248" cy="32" r="1.6" fill="var(--sp-star-gold)"/>
      <circle cx="274" cy="46" r="1.6" fill="var(--sp-on-inverse)"/>
      <circle cx="302" cy="54" r="2" fill="var(--sp-star-gold)"/>
      <circle cx="314" cy="82" r="1.6" fill="var(--sp-on-inverse)"/>
      <circle cx="352" cy="78" r="1.8" fill="var(--sp-on-inverse)"/>
      <circle cx="364" cy="48" r="2.2" fill="var(--sp-star-gold)"/>
      {/* 散落微光星尘 */}
      <circle cx="150" cy="24" r="1" fill="var(--sp-on-inverse)" opacity="0.6"/>
      <circle cx="184" cy="64" r="0.9" fill="var(--sp-on-inverse)" opacity="0.45"/>
      <circle cx="260" cy="86" r="1" fill="var(--sp-on-inverse)" opacity="0.45"/>
      <circle cx="388" cy="26" r="1.2" fill="var(--sp-on-inverse)" opacity="0.7"/>
      <circle cx="396" cy="96" r="0.9" fill="var(--sp-star-gold)" opacity="0.6"/>
      <circle cx="332" cy="20" r="1" fill="var(--sp-on-inverse)" opacity="0.5"/>
      {/* 北极四角星芒 */}
      <path d="M292 18l1.1 2.9 2.9 1.1-2.9 1.1-1.1 2.9-1.1-2.9-2.9-1.1 2.9-1.1z" fill="var(--sp-star-gold)" opacity="0.92"/>
    </svg>
  );
}

/**
 * 书院观象台 · 星轨浑仪 + 极简细钢笔几何线描天气：
 * 去除一切卡通元素，以双层星轨虚线圆弧、三连星宿、北极星芒与精密细钢笔云日流线呈现实时天象。
 */
export function AstrolabeWeatherSketch({w}: {w: Weather}) {
  const icon = w.now.icon;
  const night = !w.now.is_day && (icon === 'sun' || icon === 'sun-cloud');
  const rainy = icon === 'rain' || icon === 'drizzle' || icon === 'storm';
  const snowy = icon === 'snow';
  const foggy = icon === 'fog';
  const sunnyOnly = icon === 'sun' && !night;

  return (
    <svg width="138" height="92" viewBox="0 0 146 96" fill="none" className="sp-w-astrolabe-svg" aria-hidden="true">
      {/* 双层古法星轨虚线圆弧 */}
      <path d="M12 78 A 82 82 0 0 1 136 22" stroke="var(--sp-astrolabe-arc)" strokeWidth="0.85" strokeDasharray="3 3" opacity="0.68"/>
      <path d="M36 84 A 62 62 0 0 1 140 44" stroke="var(--sp-accent)" strokeWidth="0.8" strokeDasharray="2 3" opacity="0.65"/>

      {/* 左上三连星宿与鎏金四角北极星 */}
      <polyline points="20,24 34,16 48,21" stroke="var(--sp-astrolabe-arc)" strokeWidth="0.8" opacity="0.82"/>
      <circle cx="20" cy="24" r="1.4" fill="var(--sp-primary)"/>
      <circle cx="34" cy="16" r="1.5" fill="var(--sp-accent)"/>
      <circle cx="48" cy="21" r="1.3" fill="var(--sp-primary)"/>
      <path d="M64 10l.9 2.2 2.2.9-2.2.9-.9 2.2-.9-2.2-2.2-.9 2.2-.9z" fill="var(--sp-accent)"/>

      {/* 日轮同心刻度 / 夜间弦月 */}
      {night ? (
        <g>
          <circle cx="101" cy="30" r="15.5" fill="var(--sp-astrolabe-sun)" opacity="0.55"/>
          <path
            d="M104 16c-8 1.5-13.5 9-12 17s9 13.5 17 12c-6 .8-10.8-3.8-11.5-9.8s2.3-12 6.5-19.2z"
            fill="var(--sp-surface)" stroke="var(--sp-primary)" strokeWidth="1.35" strokeLinecap="round" strokeLinejoin="round"
          />
        </g>
      ) : (
        <g>
          <circle cx="102" cy="31" r="16.5" fill="var(--sp-astrolabe-sun)" opacity="0.76"/>
          <circle cx="99" cy="29" r="13.5" stroke="var(--sp-primary)" strokeWidth="1.35"/>
          <circle cx="99" cy="29" r="9.5" stroke="var(--sp-astrolabe-arc)" strokeWidth="0.75" strokeDasharray="2 2"/>
          <path
            d="M99 10v3.5M99 44.5V48M80 29h3.5M114.5 29H118M86 16l2.5 2.5M110 40l2.5 2.5M112 16l-2.5 2.5"
            stroke="var(--sp-primary)" strokeWidth="1.15" strokeLinecap="round"
          />
        </g>
      )}

      {/* 细钢笔单线云弧 */}
      {sunnyOnly ? (
        <path
          d="M34 65h38c4.2 0 7-2.8 6.5-6.5-.4-3.2-3.2-5.4-6.5-5.1-1.2-4.8-5.6-7.8-10.8-7.2-4 .5-7.2 3.4-7.9 7.1-3.5-.3-6.6 2.2-6.8 5.8-.2 3.2 1.8 5.9 5.5 5.9z"
          fill="var(--sp-surface)" stroke="var(--sp-primary)" strokeWidth="1.35" strokeLinecap="round" strokeLinejoin="round"
        />
      ) : (
        <path
          d="M30 64h60c6.8 0 11.5-4.6 10.8-10.6-.7-5.3-5.2-8.8-10.6-8.4-1.9-7.8-9.2-12.8-17.6-11.8-6.5.9-11.8 5.5-12.9 11.6-5.8-.5-10.8 3.6-11.2 9.4-.3 5.2 3 9.8 8.5 9.8z"
          fill="var(--sp-surface)" stroke="var(--sp-primary)" strokeWidth="1.45" strokeLinecap="round" strokeLinejoin="round"
        />
      )}

      {/* 雨 / 雪 / 雾 / 等压风向细流线 */}
      {rainy ? (
        <path d="M44 70l-2.5 6.5M60 70l-2.5 6.5M76 70l-2.5 6.5" stroke="var(--sp-blue)" strokeWidth="1.3" strokeLinecap="round"/>
      ) : snowy ? (
        <g fill="var(--sp-blue)">
          <circle cx="44" cy="74" r="1.6"/><circle cx="60" cy="76" r="1.7"/><circle cx="76" cy="73" r="1.5"/>
        </g>
      ) : foggy ? (
        <path d="M24 73h62M32 79h48" stroke="var(--sp-faint)" strokeWidth="1.15" strokeDasharray="6 4" strokeLinecap="round"/>
      ) : (
        <>
          <path d="M24 74h52M36 80h42" stroke="var(--sp-muted)" strokeWidth="1.1" strokeLinecap="round"/>
          <path d="M76 74c3 0 4.5-1.8 4.5-3.5S78.8 67 77 67" stroke="var(--sp-muted)" strokeWidth="1.1" strokeLinecap="round"/>
        </>
      )}
    </svg>
  );
}

/** 极简翻领风衣单线图标（无卡通装饰） */
export function CoatLineIcon() {
  return (
    <svg width="34" height="34" viewBox="0 0 36 36" fill="none" className="sp-coat-icon" aria-hidden="true">
      <rect x="0.75" y="0.75" width="34.5" height="34.5" rx="9" fill="var(--sp-surface)" stroke="var(--sp-card-border)" strokeWidth="1.2"/>
      <path d="M13 10l-4 7 3.5 1.8 1.5-3.8v11h8V15l1.5 3.8L27 17l-4-7-2.5 3.5L18 16l-2.5-2.5z" stroke="var(--sp-primary)" strokeWidth="1.35" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>
  );
}

/** 未来三日细钢笔单线天气图标 */
export function MiniWeatherSketch({icon}: {icon: string}) {
  if (icon === 'sun') {
    return (
      <svg width="24" height="18" viewBox="0 0 28 20" fill="none" aria-hidden="true">
        <circle cx="14" cy="10" r="4.5" stroke="var(--sp-primary)" strokeWidth="1.3"/>
        <path d="M14 2.5v2M14 15.5v2M6.5 10h2M19.5 10h2M8.7 4.7l1.3 1.3M18 14l1.3 1.3M19.3 4.7 18 6M10 14l-1.3 1.3" stroke="var(--sp-primary)" strokeWidth="1.15" strokeLinecap="round"/>
      </svg>
    );
  }
  if (icon === 'rain' || icon === 'drizzle' || icon === 'storm' || icon === 'snow') {
    return (
      <svg width="24" height="18" viewBox="0 0 28 20" fill="none" aria-hidden="true">
        <path d="M7 14h13a4 4 0 0 0 0-8 5.2 5.2 0 0 0-10-1A3.5 3.5 0 0 0 7 14z" stroke="var(--sp-primary)" strokeWidth="1.3" strokeLinecap="round"/>
        {icon === 'snow'
          ? <><circle cx="11" cy="17.5" r="1.1" fill="var(--sp-blue)"/><circle cx="16" cy="17.5" r="1.1" fill="var(--sp-blue)"/></>
          : <path d="M11 16.2l-1 2.4M16 16.2l-1 2.4" stroke="var(--sp-muted)" strokeWidth="1.2" strokeLinecap="round"/>}
      </svg>
    );
  }
  return (
    <svg width="24" height="18" viewBox="0 0 28 20" fill="none" aria-hidden="true">
      <path d="M7 15h13a4 4 0 0 0 0-8 5.2 5.2 0 0 0-10-1A3.5 3.5 0 0 0 7 15z" stroke="var(--sp-primary)" strokeWidth="1.3" strokeLinecap="round"/>
    </svg>
  );
}
