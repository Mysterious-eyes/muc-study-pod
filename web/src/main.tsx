import React from 'react';
import {createRoot} from 'react-dom/client';
import App from './App';
import './tokens.css';  // 设计变量（由 design/tokens.json 生成）
import './styles.css';

class Boundary extends React.Component<{children: React.ReactNode}, {error: string}> {
  state = {error: ''};
  static getDerivedStateFromError(error: Error) { return {error: error.message}; }
  render() {
    return this.state.error
      ? <div className="sp-fatal"><h2>页面出了点问题</h2><p>{this.state.error}</p><button className="sp-btn primary" onClick={() => location.reload()}>重新加载</button></div>
      : this.props.children;
  }
}

createRoot(document.getElementById('root')!).render(<Boundary><App/></Boundary>);
