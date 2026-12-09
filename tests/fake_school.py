"""模拟的学校系统（统一认证、信息门户、校园网自助、研究生系统），只用于离线测试。

统一认证用测试私钥真正解密 SM2 口令，所以能验证平台的加密格式；验证码、会话过期都可以开关。
数据全部是虚构的，不含任何真实同学的信息。
"""
from __future__ import annotations

import base64
import json
from datetime import date, timedelta
from urllib.parse import parse_qs, quote, urlparse

import hashlib
import httpx
from gmssl import sm2

from server.modules.utilities import ecard as ecard_codec

PRIV = '3945208f7b2144b13f36e38ac6d39f95889393692860b51a42fb81ef4df7c5b8'
_curve = sm2.CryptSM2(private_key=PRIV, public_key='')
PUB = _curve._kg(int(PRIV, 16), _curve.ecc_table['g'])
PUB_B64 = base64.b64encode(bytes.fromhex('04' + PUB)).decode()
STUDENT, PASSWORD = '26300001', 'right-pass-2026'
PORTAL_SSO = 'http://my.muc.edu.cn/user/simpleSSOLogin'


def decrypt(cipher_b64: str) -> str:
    c = sm2.CryptSM2(private_key=PRIV, public_key='', mode=1)
    c.public_key = PUB
    return c.decrypt(base64.b64decode(cipher_b64)).decode()


def ymd(d: date) -> str:
    return d.strftime('%Y%m%d')


class FakeSchool:
    def __init__(self):
        self.tgt_valid = True
        self.require_captcha = False
        self.captcha_answer = 'k7m2'
        self.logins = 0
        self.seen_passwords: list[str] = []
        today = date.today()
        self.term = f'{ymd(today - timedelta(days=60))}-{ymd(today + timedelta(days=60))}'
        self.class_day = today + timedelta(days=1)

    # ---------- 页面 ----------
    def login_page(self, error: dict | None = None) -> httpx.Response:
        sso = {'sm2': {'enabled': True, 'publicKey': PUB_B64}, 'requestPrefix': '/zfca'}
        html = (f'<form id="loginForm" action="/zfca/login"><input name="flowId" value="flow-{self.logins}"/></form>\n<script>\n'
                f'    var error = {json.dumps(error) if error else "null"};\n    var pageName = "login";\n'
                f'    var ssoConfig = {json.dumps(sso)};\n</script>\n')
        return httpx.Response(200, html=html)

    @staticmethod
    def redirect(url: str, cookie: str = '') -> httpx.Response:
        headers = {'Location': url}
        if cookie:
            headers['Set-Cookie'] = cookie
        return httpx.Response(302, headers=headers)

    def has(self, request: httpx.Request, name: str) -> bool:
        if name != 'CASTGC' and not self.tgt_valid:  # 模拟会话整体失效（长时间未用、改密码等）
            return False
        return name + '=' in request.headers.get('cookie', '')

    # ---------- 路由 ----------
    def __call__(self, request: httpx.Request) -> httpx.Response:
        url, host, path = request.url, request.url.host, request.url.path
        q = parse_qs(url.query.decode())
        if host == 'ca.muc.edu.cn':
            return self.cas(request, path, q)
        if host == 'my.muc.edu.cn':
            return self.portal(request, path, q)
        if host == 'move.muc.edu.cn':
            return self.move(request, path, q)
        if host == 'yjsy.muc.edu.cn':
            return self.yjsy(request, path)
        if host in ('sso.mp.sinojy.cn', 'zymzdx.mp.sinojy.cn'):
            return self.sinojy(request, host, path, q)
        if host == 'ecardvx.muc.edu.cn':
            return self.ecard(request, path, q)
        return httpx.Response(404)

    def cas(self, request, path, q):
        logged = self.has(request, 'CASTGC') and self.tgt_valid
        if path == '/zfca/login' and request.method == 'GET':
            service = q.get('service', [''])[0]
            if logged:
                return self.redirect(service + ('&' if '?' in service else '?') + 'ticket=ST-1')
            return self.login_page()
        if path == '/zfca/login' and request.method == 'POST':
            self.logins += 1
            form = parse_qs(request.content.decode())
            password = decrypt(form['password'][0])
            self.seen_passwords.append(password)
            if self.require_captcha:
                cap = json.loads(form.get('captcha', ['{}'])[0] or '{}')
                if cap.get('captchaId') != 'cap-1' or cap.get('captchaValue') != self.captcha_answer:
                    code = 40700 if cap else 41100
                    return self.login_page({'code': code, 'msg': '需要验证码', 'data': {
                        'captchaType': 'penggle.image', 'captchaProvider': {'scene': 'login'}}})
            if form['username'][0] != STUDENT or password != PASSWORD:
                return self.login_page({'code': 40400, 'msg': '用户名或密码错误', 'data': None})
            self.tgt_valid = True
            return self.redirect(PORTAL_SSO + '?ticket=ST-1', 'CASTGC=TGT-1; Path=/')
        if path == '/api/captcha/getCaptcha':
            return httpx.Response(200, json={'code': 20000, 'data': {'captchaId': 'cap-1', 'captchaImg': base64.b64encode(b'img').decode()}})
        if path == '/zfca' and q.get('url'):  # 研究生系统的单点登录入口
            if not logged:
                return self.redirect('https://ca.muc.edu.cn/zfca/login?service=' + quote(q['url'][0], safe=''))
            return self.redirect('https://yjsy.muc.edu.cn/?token=%22Bearer+tok123%22#/StudentsHomePage')  # 与真实系统同格式
        return httpx.Response(404)

    def portal(self, request, path, q):
        if path == '/user/simpleSSOLogin':
            if q.get('ticket'):
                return self.redirect('https://my.muc.edu.cn/page/11', 'JSESSIONID=portal-1; Path=/')
            return self.redirect('https://ca.muc.edu.cn/zfca/login?service=' + quote(PORTAL_SSO, safe=''))
        if not self.has(request, 'JSESSIONID'):
            return httpx.Response(200, json={'state': False, 'msg': '未登录'})
        if path == '/page/11':
            return httpx.Response(200, html='<title>信息门户</title>')
        if path == '/comsys-owner-portlet-web/getOwner':
            return httpx.Response(200, json={'state': True, 'data': {'name': '测试甲', 'departmentName': '信息工程学院', 'workId': STUDENT}})
        if path == '/comsys-portal-notice-web/getNoticeByPage':
            t = parse_qs(request.content.decode())['type'][0]
            rows = {
                '32': [{'notice_id': 900001, 'notice_title': '关于举办2026年冬季长跑比赛的通知', 'notice_source': 0,
                        'notice_content': '<p>各位同学：</p><p>学校将举办冬季长跑比赛，报名截止时间为2026年12月20日。比赛在丰台校区田径场举行，以学院为单位组队报名。</p>',
                        'notice_release_time': '2026-12-08 12:54', 'organization_name': '体育学院', 'notice_stick': 0}],
                '5': [{'notice_id': 900002, 'notice_title': '关于2027年个人所得税专项附加扣除信息确认提示', 'notice_source': 0,
                       'notice_content': '<p>各位老师：</p><p>2027年度个人所得税专项附加扣除信息确认已经开始，请教职工登录个税APP确认。</p>',
                       'notice_release_time': '2026-12-07 09:53', 'organization_name': '财务处', 'notice_stick': 1}],
                '9': [],
            }.get(t, [])
            return httpx.Response(200, json={'state': True, 'datas': {'tables': rows, 'page': {'total': len(rows)}}})
        return httpx.Response(404)

    def move(self, request, path, q):
        if path == '/uc/wap/login':
            return self.redirect('https://move.muc.edu.cn/a_muc/api/sso/index?redirect=x')
        if path == '/srun/wap/srun/index' and request.headers.get('x-requested-with') == 'XMLHttpRequest':
            if not self.has(request, 'move_sess'):
                return self.redirect('https://move.muc.edu.cn/uc/wap/login')
            return httpx.Response(200, json=NETWORK_JSON)
        if path == '/a_muc/api/sso/index':
            if q.get('ticket'):
                return self.redirect('https://move.muc.edu.cn/srun/wap/srun/index', 'move_sess=m1; Path=/')
            return self.redirect('https://ca.muc.edu.cn/zfca/login?service=' + quote('https://move.muc.edu.cn/a_muc/api/sso/index', safe=''))
        if path == '/srun/wap/srun/index':
            if not self.has(request, 'move_sess'):
                return self.redirect('https://move.muc.edu.cn/a_muc/api/sso/index')
            return httpx.Response(200, html=NETWORK_PAGE)
        return httpx.Response(404)

    # ---------- 缴费平台：真的校验签名和 sessionToken ----------
    sinojy_entry = 'https://sso.mp.sinojy.cn/commonThirdAuthorize/CAS?domain=zymzdx.mp.sinojy.cn'
    sinojy_bad_signatures = 0

    def sinojy(self, request, host, path, q):
        md5 = lambda t: hashlib.md5(t.encode()).hexdigest()
        if host == 'sso.mp.sinojy.cn':
            if q.get('ticket'):
                return self.redirect('https://zymzdx.mp.sinojy.cn/index.html?ssoType=true')
            return self.redirect('https://ca.muc.edu.cn/zfca/login?service=' + quote(self.sinojy_entry, safe=''))
        if path == '/index.html':
            return httpx.Response(200, html='<div id="root"></div>', headers={'Set-Cookie': 'SESSION=sj1; Path=/'})
        if not self.has(request, 'SESSION'):
            return httpx.Response(200, json={'type': 'E', 'message': '登录已过期'})
        h = request.headers
        body = request.content.decode() if request.method == 'POST' else None
        expected = md5('hgf434h767s3r56f' + md5(h['rand'][-6:] + md5(body))) if body is not None else ''
        if h.get('requestSiteDomain') != 'zymzdx.mp.sinojy.cn' or h.get('token') != expected or len(h.get('rand', '')) != 13:
            self.sinojy_bad_signatures += 1
            return httpx.Response(200, json={'type': 'E', 'message': '签名错误'})
        if path == '/api/pageService/firstInterFace':
            return httpx.Response(200, json={'sessionToken': 'st-1', 'current_merchant_id': '114982'})
        if h.get('sessionToken') != 'st-1':
            return httpx.Response(200, json={'type': 'E', 'message': 'session 失效'})
        data = json.loads(body) if body else {}
        if path == '/api/user/getUserBaseInfo':
            return httpx.Response(200, json={'data_json': {'userInfoId': '555'}})
        if path == '/api/rechargeMobileService/typeList':
            return httpx.Response(200, json={'datajson': [{'id': 371, 'rechTypeName': '丰台电费充值'}]})
        if path == '/api/rechargeMobileService/merMapList':
            return httpx.Response(200, json={'datajson': {'g': [{'rechUnitName': '丰台校区', 'rechBillMobile': {'id': 375}}]}})
        if path == '/api/commonUserMobileService/commonUserRechargeList':
            return httpx.Response(200, json={'listUser': {'a': [{'custRechNo': '1－2－1203'}, {'custRechNo': '1-1-1101'}]}})
        if path == '/api/rechargeMobileService/selectAndCheckOrder':
            assert data['userInfoId'] == 555 and data['rechMerMapId'] == 375 and data['merchantId'] == 114982
            if data['custRechNo'] != '1-2-1203':
                return httpx.Response(200, json={'type': 'E', 'message': '未查询到该房间信息'})
            return httpx.Response(200, json={'type': 'S', 'datajson': {'custRechNo': '1-2-1203', 'rechUnitName': '丰台校区',
                'deviceInfo': [{'nameValue': '丰台1号楼1203', 'infos': [{'key': 'RemainEnergy', 'keyName': '当前剩余(度)', 'keyValue': '15.5'}]}]}})
        return httpx.Response(404)

    # ---------- 一卡通：真的解密请求 ----------
    def ecard(self, request, path, q):
        if path == '/home/byCasLoging':
            if not self.has(request, 'CASTGC') and not q.get('ticket'):
                return self.redirect('https://ca.muc.edu.cn/zfca/login?service=' + quote('https://ecardvx.muc.edu.cn/home/byCasLoging', safe=''))
            return self.redirect('https://ecardvx.muc.edu.cn/home/index', 'JSESSIONID=e1; Path=/')
        if path == '/home/index':
            return self.redirect('https://ecardvx.muc.edu.cn#/pages/homepage/index/index?openid=OID-1&usertype=3')
        if not self.has(request, 'JSESSIONID') or not self.tgt_valid:
            return httpx.Response(200, html='<html>login</html>')
        if path == '/cardpay/openCardPay':
            body = ecard_codec.decrypt(json.loads(request.content)['datajson'])
            assert body['openid'] == 'OID-1' and q['openid'] == ['OID-1']
            return httpx.Response(200, json={'datajson': ecard_codec.encrypt({'data': {'cardPay': {'cardbal': '88.40'}}})})
        if path == '/selftrade/queryCardSelfTradeList':
            req = ecard_codec.decrypt(q['datajson'][0])
            assert req['openid'] == 'OID-1' and req['pageSize'] == 50
            n = 50 if req['pageNumber'] == 0 else 3  # 第二页 3 条：验证会翻页
            rows = [{'txamt': '-1.00', 'txdate': f'2026-12-0{1 + i % 8} 12:00:{i:02d}', 'mername': f'食堂{i}', 'summary': '消费'} for i in range(n)]
            if req['pageNumber'] == 1:
                rows.append({'txamt': '100.00', 'txdate': '2026-12-01 08:00:00', 'mername': '圈存', 'summary': '充值'})
            return httpx.Response(200, json={'datajson': ecard_codec.encrypt({'data': {'data': rows}})})
        return httpx.Response(404)

    def yjsy(self, request, path):
        if path == '/':
            return httpx.Response(200, html='<div id="root"></div>')
        if request.headers.get('authorization') != 'Bearer tok123':
            return httpx.Response(200, json={'code': 401, 'msg': '令牌无效'})
        body = json.loads(request.content or b'{}')
        if path == '/mucgrs-service/system/config/list':
            return httpx.Response(200, json={'code': 0, 'rows': [
                {'configName': '2019年春季', 'configValue': '20190301-20190704'},
                {'configName': '本学期', 'configValue': self.term}]})
        if path == '/mucgrs-service/mucgrs/coursePlanDetail/listNowTerm':
            assert body['xq'] == self.term and body['xsxh'] == STUDENT
            d1, d2 = ymd(self.class_day), ymd(self.class_day + timedelta(days=7))
            rows = [{'kcbh': 'A-001', 'kcmc': '高级软件体系结构', 'pkrq': d, 'pkjc': p, 'skwz': '丰台校区 博文楼 3层 313'}
                    for d in (d1, d2) for p in (3, 4)]
            rows += [{'kcbh': 'B-002', 'kcmc': '机器学习', 'pkrq': d1, 'pkjc': p, 'skwz': '丰台校区 博文楼 2层 208'} for p in (6, 7, 9)]
            rows += [{'kcbh': 'X-999', 'kcmc': '没选的课', 'pkrq': d1, 'pkjc': 1, 'skwz': '某教室'}]
            return httpx.Response(200, json={'code': 0, 'rows': rows, 'term': self.term})
        if path == '/mucgrs-service/mucgrs/studentInfo/list':
            assert body['xh'] == STUDENT
            return httpx.Response(200, json={'code': 0, 'total': 1, 'rows': [{'xh': STUDENT, 'pycc': '2', 'xq': '丰台校区', 'grade': '2025',
                                                                               'rxsj': '2025-09-01', 'lqzymc': '计算机技术', 'lqyxsmc': '信息工程学院'}]})
        if path == '/mucgrs-service/mucgrs/offerCourse/listChooseByHomePage':
            return httpx.Response(200, json={'code': 0, 'rows': [
                {'course': {'kcbh': 'A-001', 'kcmc': '高级软件体系结构'}, 'courseTimeInfo': '星期四 1-18周 3-4节',
                 'classRoomInfo': '丰台校区博文楼3层313', 'teacherName': '李老师-36', 'coursekcxf': 2},
                {'course': {'kcbh': 'B-002', 'kcmc': '机器学习'}, 'courseTimeInfo': '星期三 1-18周 6-7节',
                 'classRoomInfo': '丰台校区博文楼2层208', 'teacherName': '赵老师-30,钱老师-6', 'coursekcxf': 2}]})
        return httpx.Response(404)


# 与校园网自助账户页同结构的虚构页面：余额、套餐、流量写在 Vue 的 data 里
NETWORK_PAGE = '''<html><body><div id="information"></div><script>
        var vm = new Vue({
            el: "#information",
            data: function () {
                return {
                    name: "测试甲",
                    accountInfo: {"user_id":1,"user_name":"26300001","user_real_name":"测试甲","balance":"12.50","user_status":"\\u5426","user_available":"\\u6b63\\u5e38","cert_num":"110000000000000000","phone":"13800000000","email":"x@example.com"},
                    list: [{"user_id":1,"products_name":"\\u4e30\\u53f0\\u6821\\u533a\\u5b66\\u751f","billing_name":"免费70GB","checkout_date":"2027-01-01","sum_bytes":"35.45 GB","sum_seconds":"186.12 Hrs","sum_times":81,"user_balance":"0 元","user_charge":"0 元","mobile_phone":"13800000000","package":[{"package_name":"100元300G","bytes":"300 GB","used_bytes":"48.46 GB","remain_bytes":"251.54 GB","add_time":"2026-09-19","expire_time":""}]}],
                }
            }
        });
</script></body></html>'''


# 校园网自助前端请求 JSON 时的返回（结构同学校接口：e=0，数据在 d 里）
NETWORK_JSON = {'e': 0, 'm': '', 'd': {
    'accountInfo': {'balance': '12.50', 'user_status': '否', 'user_available': '正常', 'cert_num': '110000000000000000', 'phone': '13800000000'},
    'userInfo': {'realname': '测试甲', 'role': {'identity': '研究生', 'number': '26300001'}},
    'data': [{'products_name': '丰台校区学生', 'billing_name': '免费策略---免费70GB---1GB1元（超出70GB）---校内流量',
              'checkout_date': '2027-01-01', 'sum_bytes': '35.45 GB', 'sum_seconds': '186.12 Hrs', 'sum_times': 81,
              'user_balance': '0 元', 'user_charge': '0 元', 'mobile_phone': '13800000000',
              'package': [{'package_name': '100元300G', 'bytes': '300 GB', 'used_bytes': '48.46 GB', 'remain_bytes': '251.54 GB',
                           'amount': '100', 'add_time': '2026-09-19'}]}]}}
