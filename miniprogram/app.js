const api = require('./utils/api')

App({
  globalData: { user: null },
  onLaunch() {
    // 有保存的会话就预先取一次登录状态和 CSRF 令牌；失效时各页面会自动跳到登录页
    if (api.hasSession()) api.refreshSession().catch(() => {})
  }
})
