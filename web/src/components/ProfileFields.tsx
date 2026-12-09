import type {Profile} from '../api';

const YEAR = new Date().getFullYear();
const GRADES = Array.from({length: 8}, (_, i) => String(YEAR - i));

/** 学生画像：用于通知的个性化加减分（年级、校区、本科/研究生、学院、专业）。绑定研究生账号后会从学籍记录自动补全。 */
export default function ProfileFields({value, onChange}: {value: Profile; onChange: (p: Profile) => void}) {
  const set = (k: keyof Profile, v: string) => onChange({...value, [k]: v});
  return <div className="sp-profile-fields">
    <div className="sp-field">身份
      <div className="sp-seg">{['本科', '硕士', '博士'].map(l => <button type="button" key={l} className={value.level === l ? 'on' : ''} onClick={() => set('level', l)}>{l}</button>)}</div>
    </div>
    <div className="sp-field">校区
      <div className="sp-seg">{['海淀', '丰台', '海南'].map(c => <button type="button" key={c} className={value.campus === c ? 'on' : ''} onClick={() => set('campus', c)}>{c}</button>)}</div>
    </div>
    <div className="sp-row2">
      <label className="sp-field">入学年份<select value={value.grade || ''} onChange={e => set('grade', e.target.value)}>
        <option value="">不填</option>{GRADES.map(g => <option key={g} value={g}>{g} 级</option>)}</select></label>
      <label className="sp-field">学院（可选）<input value={value.college || ''} maxLength={40} onChange={e => set('college', e.target.value)} placeholder="如：信息工程学院"/></label>
    </div>
    <label className="sp-field">专业（可选）<input value={value.major || ''} maxLength={40} onChange={e => set('major', e.target.value)} placeholder="如：计算机技术"/></label>
  </div>;
}
