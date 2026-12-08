import {PaperNestModule} from '@papernest/embed';
import {TOKEN_HEADER, type User} from '../api';

/** 论文研读 = 嵌入的 PaperNest。平台只传身份和接口前缀；主题色在 styles.css 的 .pn-root 里覆盖。 */
export default function Papers({user, apiBase, onLost}: {user: User; apiBase: string; onLost: () => void}) {
  return <div className="xb-page xb-papers">
    <PaperNestModule apiBase={apiBase} tokenHeader={TOKEN_HEADER} user={{id: user.id, name: user.display}} onUnauthorized={onLost}/>
  </div>;
}
