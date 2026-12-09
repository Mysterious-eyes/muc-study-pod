/**
 * 请求封装：小程序没有 Cookie，登录后把会话令牌存在本地缓存，放进 Authorization: Bearer 头；
 * 写请求还要带后端下发的 CSRF 令牌（X-Hub-Token），过期时自动刷新重试一次。
 */
const { API_BASE } = require('../config')

let csrf = ''

function base() {
  return wx.getStorageSync('apiBase') || API_BASE
}

function hasSession() {
  return !!wx.getStorageSync('session')
}

function request(path, method = 'GET', data) {
  return new Promise((resolve, reject) => {
    const header = { 'X-Client': 'miniprogram' }
    const session = wx.getStorageSync('session')
    if (session) header.Authorization = 'Bearer ' + session
    if (method !== 'GET') header['X-Hub-Token'] = csrf
    // wx.request 不支持 PATCH：改用 POST，由后端按改写头还原
    if (method === 'PATCH') header['X-HTTP-Method-Override'] = 'PATCH'
    wx.request({
      url: base() + '/api' + path,
      method: method === 'PATCH' ? 'POST' : method,
      data,
      header,
      timeout: 60000,
      success(res) {
        if (res.statusCode >= 200 && res.statusCode < 300) return resolve(res.data)
        const detail = res.data && typeof res.data.detail === 'string' ? res.data.detail : ''
        const err = new Error(detail || `请求失败（${res.statusCode}）`)
        err.status = res.statusCode
        if (res.statusCode === 401 && !path.startsWith('/auth/')) {
          wx.removeStorageSync('session')
          wx.reLaunch({ url: '/pages/login/login' })
        }
        reject(err)
      },
      fail(e) {
        reject(new Error('连不上服务器，请检查网络或服务器地址（' + (e.errMsg || '') + '）'))
      }
    })
  })
}

async function refreshSession() {
  const s = await request('/auth/session')
  csrf = s.token
  getApp().globalData.user = s.user
  return s
}

/** 平台接口：call('/notices?limit=30')、call('/schedule', 'POST', {...}) */
async function call(path, method = 'GET', data) {
  if (method !== 'GET' && !csrf) await refreshSession()
  try {
    return await request(path, method, data)
  } catch (e) {
    if (e.status === 403 && /过期/.test(e.message)) {
      await refreshSession()
      return request(path, method, data)
    }
    throw e
  }
}

/** 登录成功后保存会话令牌并取回用户信息 */
async function saveSession(session) {
  if (session) wx.setStorageSync('session', session)
  return refreshSession()
}

async function logout() {
  try { await call('/auth/logout', 'POST') } catch (e) { /* 网络不通也要清掉本地登录 */ }
  wx.removeStorageSync('session')
  csrf = ''
  getApp().globalData.user = null
}

/** 页面 onShow 时调用：没登录就去登录页，返回当前用户 */
async function requireUser() {
  if (!hasSession()) {
    wx.reLaunch({ url: '/pages/login/login' })
    return null
  }
  const app = getApp()
  if (app.globalData.user) return app.globalData.user
  const s = await refreshSession()
  if (!s.user) {
    wx.removeStorageSync('session')
    wx.reLaunch({ url: '/pages/login/login' })
  }
  return s.user
}

/** 下载需要登录的文件（如论文 PDF），返回本地临时路径 */
function download(path) {
  return new Promise((resolve, reject) => {
    const session = wx.getStorageSync('session')
    wx.downloadFile({
      url: base() + '/api' + path,
      header: Object.assign({ 'X-Client': 'miniprogram' }, session ? { Authorization: 'Bearer ' + session } : {}),
      success(res) {
        if (res.statusCode === 200) return resolve(res.tempFilePath)
        reject(new Error(res.statusCode === 404 ? '还没有保存 PDF' : `下载失败（${res.statusCode}）`))
      },
      fail(e) { reject(new Error('下载失败（' + (e.errMsg || '') + '）')) }
    })
  })
}

module.exports = { call, download, base, hasSession, refreshSession, saveSession, logout, requireUser }
