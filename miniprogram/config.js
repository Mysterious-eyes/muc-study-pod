/**
 * 后端地址：小程序只和你自己部署的民大智学舱后端通信。
 * - 部署好服务器后，在本目录新建 config.local.js（已在 .gitignore 里，不会提交到公开仓库）：
 *     module.exports = { API_BASE: 'http://服务器IP' }      // 有域名和 HTTPS 后改成 'https://域名'
 *   没有这个文件时连本机 http://127.0.0.1:8780（开发者工具里调试用）。
 * - 用 IP + HTTP 时，手机上要打开小程序的“开发调试”才能连；正式发布必须是已备案的 HTTPS 域名，
 *   并在小程序后台“开发管理 → 服务器域名 → request 合法域名”里登记。
 * - 登录页底部的“服务器”可以在单台手机上临时改地址。
 * 大模型 API Key、学校登录状态都只保存在后端，小程序代码里不出现任何密钥。
 */
let local = {}
try {
  local = require('./config.local.js')
} catch (e) {
  // 没有 config.local.js：用默认的本机地址
}

module.exports = {
  API_BASE: local.API_BASE || 'http://127.0.0.1:8780',
  APP_NAME: '民大智学舱'
}
