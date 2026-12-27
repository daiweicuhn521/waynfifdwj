# -*- coding: utf-8 -*-
"""
@header({
  title: '戏曲大全',
  lang: 'py',
  searchable: 1,
  filterable: 0,
  quickSearch: 0,
})
"""

# ======================================================================
# 戏曲大全 · 兼容版（TVBox / CatVod 类壳子的 Python 蜘蛛源）
#
# 接口：https://fly.daoran.tv  全部 POST JSON，请求头带 md5 指纹 + JSESSIONID
#   分类：/API_ROP/search/album/screen  (sect=分类id，pageSize 可调)
#   搜索：/API_ROP/search/album/list
#   详情：/API_ROP/album/res/list       (albumCode -> 分集列表，每集 code 即资源码)
#   取流：/API_ROP/play/get/playurl     (resCode -> playUrls.hd / playres.playurl，HLS 直链)
# 取到的 m3u8 为点播直链，ts 相对路径由播放器按 m3u8 URL 解析，无需 proxy。
#
# 相对母版的兼容性改动（接口与数据语义不变）：
#   1. 返回形态：默认 dict（OK影视等壳子直接按 dict 取结果）；类属性 _AS_JSON=True，
#      或 init 的 extend 里传 {"as_json": true} 即改为返回 JSON 字符串。
#   2. 方法签名容错：homeContent / categoryContent / searchContent / playerContent
#      的可选参数均带默认值，pg、quick、filter、extend 传 int / str / None 均可；
#      tid 传分类 id 或分类中文名都能识别；另提供 videoContent 别名兼容旧调用名。
#   3. HTTP 依赖：有 requests 用 Session（自动收集 Set-Cookie），没有则用标准库
#      urllib；网络异常自动重试 1 次。cookie / md5 / userId / host 可在 extend 覆盖，
#      指纹或会话失效时不必改代码。
#   4. 取流地址多字段兜底：playUrls 的 hd/sk/sd/fd -> playres.playurl -> 根级
#      url/playurl，任一处有值即可播放。
#   5. 列表卡片 remarks 改为集数（母版用 des 剧情简介，会把卡片撑爆）；集名里的
#      $ 与 # 转成全角，避免破坏 vod_play_url 的分隔解析。
#   6. 首页取数据失败时仍返回完整分类（只是首屏空），不让壳子首页崩溃。
# ======================================================================

from __future__ import print_function

import json
import sys
import time

try:
    from base.spider import Spider as BaseSpider
except Exception:
    try:
        from base.spider import BaseSpider
    except Exception:
        class BaseSpider(object):
            pass

PY2 = sys.version_info[0] < 3

try:
    text_type = unicode  # noqa: F821  (Python 2)
except NameError:
    text_type = str

if PY2:
    import urllib2 as _urlreq
    _HTTPError = _urlreq.HTTPError
    _quote = _urlreq.quote
    _unquote = _urlreq.unquote
else:
    import urllib.error as _urlerror
    import urllib.parse as _urlparse
    import urllib.request as _urlreq
    _HTTPError = _urlerror.HTTPError
    _quote = _urlparse.quote
    _unquote = _urlparse.unquote

try:
    import requests
except Exception:
    requests = None


# ---------------------------- 站点配置 ----------------------------
HOST = 'https://fly.daoran.tv'
API_SCREEN = '/API_ROP/search/album/screen'
API_ALBUM_LIST = '/API_ROP/search/album/list'
API_RES_LIST = '/API_ROP/album/res/list'
API_PLAYURL = '/API_ROP/play/get/playurl'

UA = 'okhttp/3.12.10'
MD5_SIGN = 'SkvyrWqK9QHTdCT12Rhxunjx+WwMTe9y4KwgeASFDhbYabRSPskR0Q=='
DEFAULT_COOKIE = 'JSESSIONID=41ABA76E6D45A44D6419B3F26A0851ED'
USER_ID = 'd4b29595b6fe764e09078a0dad7352ff'

DEFAULT_COVER = 'https://img0.baidu.com/it/u=4079405848,3806507810&fm=253&fmt=auto&app=138&f=JPEG?w=500&h=750'
TIMEOUT = 20
PAGE_SIZE = 3000          # 分类一次拉全类
HOME_PAGE_SIZE = 20       # 首页只取首屏，加载更快
SEARCH_PAGE_SIZE = 200
PREFER_HTTPS = False      # 接口返回 http 直链；置 True 可把直链升级为 https（实测两种都可用）

# [分类 id, 分类名]
CLASS_MAP = [
    ['yuju', '豫剧'],
    ['hmx', '黄梅戏'],
    ['yueju', '越剧'],
    ['jingju', '京剧'],
    ['pingju', '评剧'],
    ['quju', '曲剧'],
    ['hnzz', '坠子'],
    ['qinq', '秦腔'],
    ['hbbz', '河北梆子'],
    ['chaoju', '潮剧'],
    ['gddx', '粤剧'],
    ['huju', '沪剧'],
    ['ejx', '二夹弦'],
    ['kunqu', '昆曲'],
    ['hnqs', '河南琴书'],
    ['huaiju', '淮剧'],
    ['danxian', '单弦'],
    ['xqx', '西秦戏'],
    ['wuju', '婺剧'],
    ['bzx', '白字戏'],
    ['hndgs', '河南大鼓书'],
    ['yued', '越调'],
    ['dianju', '滇剧'],
    ['tkdq', '太康道情'],
    ['MZYY', '民族音乐'],
    ['yangju', '扬剧'],
    ['other', '其他'],
    ['else', '曲艺晚会'],
    ['ERT', '二人台'],
    ['blbz', '北路梆子'],
    ['caidiao', '彩调'],
    ['lq', '乐腔'],
    ['WK', '老年大学'],
    ['lvjv', '吕剧'],
    ['tjsd', '天津时调'],
    ['liuqx', '柳琴戏'],
    ['jydg', '京韵大鼓'],
    ['pyx', '皮影戏'],
    ['xj', '湘剧'],
    ['spd', '四平调'],
    ['qiongju', '琼剧'],
    ['xiju', '锡剧'],
    ['pingshu', '评书'],
    ['shaojv', '绍剧'],
    ['jddg', '京东大鼓'],
    ['luju', '庐剧'],
    ['huaju', '话剧'],
    ['xhdg', '西河大鼓'],
    ['huagx', '莆仙戏'],
    ['chuanju', '川剧'],
    ['xiang', '相声'],
    ['wb', '宛梆'],
    ['jzyg', '晋中秧歌'],
    ['caichaxi', '采茶戏'],
    ['pujv', '蒲剧'],
    ['hj', '汉剧'],
    ['minju', '闽剧'],
    ['jinju', '晋剧'],
    ['jiju', '吉剧'],
    ['zzx', '正字戏'],
    ['gj', '赣剧'],
    ['chuju', '楚剧'],
    ['dpd', '大平调'],
    ['bdld', '保定老调'],
]


# ---------------------------- 小工具 ----------------------------
def _str(v):
    """等价 JS 的 str(v)：None -> ''，bool -> true/false，整数浮点去掉 .0"""
    if v is None:
        return ''
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, bytes):
        try:
            return v.decode('utf-8')
        except Exception:
            try:
                return v.decode('gbk', 'replace')
            except Exception:
                return ''
    if not isinstance(v, text_type):
        return _str(text_type(v))
    return v


def _int(v, default=0):
    try:
        if isinstance(v, bool):
            return int(v)
        if isinstance(v, float):
            return int(v)
        return int(_str(v).strip())
    except (TypeError, ValueError):
        try:
            return int(float(_str(v).strip()))
        except (TypeError, ValueError):
            return default


def _encode_uri_component(s):
    """等价 JS 的 encodeURIComponent"""
    s = _str(s)
    try:
        return _quote(s, safe="!~*'()")
    except Exception:
        return _quote(s.encode('utf-8'), safe="!~*'()")


def _decode_uri_component(s):
    """等价 JS 的 decodeURIComponent，失败时保留原文"""
    s = _str(s)
    try:
        return _unquote(s)
    except Exception:
        return s


def _make_vod_id(code, title):
    t = _str(title).strip()
    if not t:
        return _str(code)
    return _str(code) + '@@' + _encode_uri_component(t)


def _parse_extend(extend):
    """extend 可能是 dict、JSON 字符串、空串"""
    if isinstance(extend, dict):
        return extend
    s = _str(extend).strip()
    if not s:
        return {}
    try:
        obj = json.loads(s)
    except Exception:
        return {}
    return obj if isinstance(obj, dict) else {}


def _page_count(total, size):
    if size <= 0:
        return 1
    n = (total + size - 1) // size
    return n if n > 0 else 1


def _resolve_sect(tid):
    """tid 可能是分类 id，也可能是分类中文名"""
    t = _str(tid).strip()
    if not t or t.lower() in ('null', 'undefined', 'none'):
        return CLASS_MAP[0][0]
    for cid, cname in CLASS_MAP:
        if t == cid or t == cname:
            return cid
    return t


def _remark_of(item):
    """卡片右上角备注：集数优先，其次时长"""
    total = _int(item.get('totalNum'), 0)
    if total > 0:
        return '%d集' % total
    cur = _int(item.get('curNum'), 0)
    if cur > 0:
        return '%d集' % cur
    secs = _int(item.get('allTime'), 0)
    if secs > 0:
        return '%d分钟' % max(int(secs / 60.0 + 0.5), 1)
    return ''


def _clean_episode_title(name):
    """集名会拼进 vod_play_url，$ 与 # 是分隔符，必须转全角"""
    t = _str(name).replace('\r', ' ').replace('\n', ' ')
    t = t.replace('$', '＄').replace('#', '＃')
    return t.strip()


def _pick_play_url(obj):
    """取流地址多字段兜底"""
    urls = obj.get('playUrls')
    if isinstance(urls, dict):
        for k in ('hd', 'sk', 'sd', 'fd'):
            v = _str(urls.get(k)).strip()
            if v.startswith('http'):
                return v
    res = obj.get('playres')
    if isinstance(res, dict):
        for k in ('playurl', 'm3u8', 'url'):
            v = _str(res.get(k)).strip()
            if v.startswith('http'):
                return v
    for k in ('playurl', 'url', 'hd'):
        v = _str(obj.get(k)).strip()
        if v.startswith('http'):
            return v
    return ''


def _maybe_https(url):
    if PREFER_HTTPS and url.startswith('http://'):
        return 'https://' + url[7:]
    return url


# ---------------------------- 蜘蛛 ----------------------------
class Spider(BaseSpider):
    _AS_JSON = False  # False: 返回 dict（OK影视等壳子按此解析）；True: 返回 JSON 字符串

    def __init__(self, *args, **kwargs):
        try:
            BaseSpider.__init__(self)
        except Exception:
            pass
        self._sess = None
        self._reset()

    def getName(self):
        return '戏曲大全'

    # ---------------------------- 初始化 ----------------------------
    def _reset(self):
        self.host = HOST
        self.user_id = USER_ID
        self.md5 = MD5_SIGN
        self.cookie = DEFAULT_COOKIE
        self.timeout = TIMEOUT
        self._as_json_mode = None

    def init(self, extend=''):
        self._reset()
        cfg = _parse_extend(extend)
        if cfg:
            host = _str(cfg.get('host') or cfg.get('Host')).strip()
            if host:
                self.host = host.rstrip('/')
            uid = _str(cfg.get('userId') or cfg.get('userid') or cfg.get('user_id')).strip()
            if uid:
                self.user_id = uid
            sign = _str(cfg.get('md5') or cfg.get('sign')).strip()
            if sign:
                self.md5 = sign
            ck = _str(cfg.get('cookie') or cfg.get('Cookie')).strip()
            if ck:
                if 'JSESSIONID' not in ck.upper():
                    ck = 'JSESSIONID=' + ck
                self.cookie = ck
            t = _int(cfg.get('timeout'), 0)
            if t > 0:
                self.timeout = t
            if 'as_json' in cfg:
                self._as_json_mode = cfg.get('as_json')
            elif 'output' in cfg:
                mode = _str(cfg.get('output')).strip().lower()
                self._as_json_mode = mode not in ('dict', 'obj', 'object')

    # ---------------------------- 输出形态 ----------------------------
    def _use_json(self):
        v = self._as_json_mode if self._as_json_mode is not None else self._AS_JSON
        if v is None:
            return True
        if isinstance(v, bool):
            return v
        return _str(v).strip().lower() not in ('false', '0', 'no', 'off', 'dict', 'obj', 'object')

    def _out(self, obj):
        if not self._use_json():
            return obj
        try:
            s = json.dumps(obj, ensure_ascii=False)
        except Exception:
            s = json.dumps(obj, ensure_ascii=True)
        if PY2 and isinstance(s, text_type):
            s = s.encode('utf-8')
        return s

    # ---------------------------- 请求 ----------------------------
    def _headers(self):
        return {
            'User-Agent': UA,
            'md5': self.md5,
            'Content-Type': 'application/json; charset=UTF-8',
            'Cookie': self.cookie,
        }

    def _session(self):
        if requests is None:
            return None
        if self._sess is None:
            self._sess = requests.Session()
        return self._sess

    def _note_cookie(self, set_cookie):
        """服务端换了会话就跟着换，避免硬编码 JSESSIONID 过期后整源失效"""
        text = _str(set_cookie)
        if not text:
            return
        for part in text.split(','):
            part = part.strip()
            if part.upper().startswith('JSESSIONID='):
                value = part.split(';')[0].strip()
                if len(value) > len('JSESSIONID='):
                    self.cookie = value

    def _post_once(self, url, body, timeout):
        headers = self._headers()
        sess = self._session()
        if sess is not None:
            resp = sess.post(url, data=body, headers=headers, timeout=timeout)
            try:
                self._note_cookie(resp.headers.get('Set-Cookie'))
            except Exception:
                pass
            return resp.status_code, resp.content.decode('utf-8', 'replace')
        req = _urlreq.Request(url, data=body, headers=headers)
        try:
            resp = _urlreq.urlopen(req, timeout=timeout)
        except _HTTPError as e:
            raw = e.read()
            return getattr(e, 'code', 0), raw.decode('utf-8', 'replace')
        raw = resp.read()
        try:
            self._note_cookie(resp.headers.get('Set-Cookie'))
        except Exception:
            pass
        return getattr(resp, 'code', 200) or 200, raw.decode('utf-8', 'replace')

    def _post(self, path, payload, timeout=None):
        """POST JSON，网络层异常重试 1 次；返回 (status, text)"""
        url = self.host + path
        body = json.dumps(payload, ensure_ascii=False)
        if not isinstance(body, bytes):
            body = body.encode('utf-8')
        last = None
        for attempt in (1, 2):
            try:
                return self._post_once(url, body, timeout or self.timeout)
            except Exception as e:
                last = e
                if attempt == 1:
                    time.sleep(0.6)
        raise RuntimeError(_str(last) or 'request failed')

    def _post_json(self, path, payload, timeout=None):
        """POST 并校验：网络错误 / 非 200 / 非 JSON / code 非 10000000 一律抛错"""
        try:
            status, content = self._post(path, payload, timeout)
        except Exception as e:
            raise RuntimeError('戏曲大全网络错误: %s (%s)' % (_str(e), path))
        if status != 200:
            raise RuntimeError('戏曲大全 HTTP %s %s' % (status, path))
        try:
            obj = json.loads(content)
        except (ValueError, TypeError):
            raise RuntimeError('戏曲大全响应不是 JSON: ' + path)
        if not isinstance(obj, dict):
            raise RuntimeError('戏曲大全响应不是 JSON 对象: ' + path)
        if _int(obj.get('code'), -1) != 10000000:
            raise RuntimeError('戏曲大全接口失败 code=%s text=%s' % (
                _str(obj.get('code')), _str(obj.get('text'))))
        return obj

    def _pb(self, obj, path):
        pb = obj.get('pb')
        if not isinstance(pb, dict):
            raise RuntimeError('戏曲大全响应缺少 pb: ' + path)
        return pb

    # ---------------------------- 数据 ----------------------------
    def _cards(self, items):
        cards = []
        for it in items or []:
            if not isinstance(it, dict):
                continue
            title = _str(it.get('name')).strip()
            code = _str(it.get('code')).strip()
            if not title or not code:
                continue
            cards.append({
                'vod_id': _make_vod_id(code, title),
                'vod_name': title,
                'vod_pic': DEFAULT_COVER,
                'vod_remarks': _remark_of(it),
            })
        return cards

    def _categoryList(self, sect, page, size=None):
        size = _int(size, 0) or PAGE_SIZE
        data = {
            'cur': page,
            'free': 0,
            'orderby': 'hot',
            'pageSize': size,
            'resType': 1,
            'sect': sect,
            'tagId': 0,
            'userId': self.user_id,
            'channel': 'oppo',
            'item': 'y9',
            'nodeCode': '001000',
            'project': 'lyhxcx',
        }
        obj = self._post_json(API_SCREEN, data)
        pb = self._pb(obj, API_SCREEN)
        items = pb.get('dataList')
        if not isinstance(items, list):
            items = []
        cards = self._cards(items)
        total = _int(pb.get('totalCount'), 0)
        if total <= 0:
            total = len(cards)
        return {
            'list': cards,
            'page': page,
            'pagecount': _page_count(total, size),
            'limit': size,
            'total': total,
        }

    def _searchList(self, keyword, page):
        data = {
            'cur': page,
            'free': 0,
            'keyword': keyword,
            'nodeCode': '001000',
            'orderby': 'hot',
            'pageSize': SEARCH_PAGE_SIZE,
            'project': 'lyhxcx',
            'px': 2,
            'sect': [],
            'userId': self.user_id,
        }
        obj = self._post_json(API_ALBUM_LIST, data)
        pb = self._pb(obj, API_ALBUM_LIST)
        items = pb.get('dataList')
        if not isinstance(items, list):
            items = []
        cards = self._cards(items)
        total = _int(pb.get('totalCount'), len(cards))
        if total <= 0:
            total = len(cards)
        return {
            'list': cards,
            'page': page,
            'pagecount': _page_count(total, SEARCH_PAGE_SIZE),
            'limit': SEARCH_PAGE_SIZE,
            'total': total,
        }

    # ---------------------------- 钩子 ----------------------------
    def homeContent(self, filter=None):
        classes = [{'type_id': c[0], 'type_name': c[1]} for c in CLASS_MAP]
        items = []
        try:
            items = self._categoryList(CLASS_MAP[0][0], 1, HOME_PAGE_SIZE)['list']
        except Exception as e:
            print('[戏曲大全] 首页数据获取失败: %s' % e)
        return self._out({
            'class': classes,
            'list': items[:HOME_PAGE_SIZE],
            'filters': {},
        })

    def homeVideoContent(self):
        try:
            items = self._categoryList(CLASS_MAP[0][0], 1, HOME_PAGE_SIZE)['list']
        except Exception as e:
            print('[戏曲大全] 首页推荐获取失败: %s' % e)
            items = []
        return self._out({'list': items[:HOME_PAGE_SIZE]})

    def categoryContent(self, tid, pg, filter=None, extend=None):
        sect = _resolve_sect(tid)
        page = _int(pg, 1) or 1
        return self._out(self._categoryList(sect, page, PAGE_SIZE))

    # 旧版 CatVod 用 videoContent，保留同名入口
    def videoContent(self, tid, pg, filter=None, extend=None):
        return self.categoryContent(tid, pg, filter, extend)

    def searchContent(self, key, quick=False, pg='1'):
        word = _decode_uri_component(_str(key)).strip()
        page = _int(pg, 1) or 1
        if not word:
            return self._out({'list': [], 'page': page, 'pagecount': 1,
                              'limit': SEARCH_PAGE_SIZE, 'total': 0})
        result = self._searchList(word, page)
        if quick is True or _str(quick).strip().lower() in ('true', '1', 'yes'):
            result['list'] = result['list'][:10]
        return self._out(result)

    def detailContent(self, ids):
        raw = ''
        if isinstance(ids, (list, tuple)):
            if ids:
                raw = _str(ids[0])
        else:
            raw = _str(ids)
        raw = raw.strip()
        at = raw.find('@@')
        code = (raw if at == -1 else raw[:at]).strip()
        if not code:
            return self._out({'list': []})
        source_title = _decode_uri_component(raw[at + 2:]).strip() if at != -1 else ''

        data = {
            'albumCode': code,
            'cur': 1,
            'pageSize': 100,
            'userId': self.user_id,
            'channel': 'oppo',
            'item': 'y9',
            'nodeCode': '001000',
            'project': 'lyhxcx',
        }
        obj = self._post_json(API_RES_LIST, data)
        pb = self._pb(obj, API_RES_LIST)
        items = pb.get('dataList')
        if not isinstance(items, list):
            items = []

        play_list = []
        artist = ''
        total_secs = 0
        for it in items:
            if not isinstance(it, dict):
                continue
            title = _clean_episode_title(it.get('name'))
            item_code = _str(it.get('code')).strip()
            if not title or not item_code:
                continue
            play_list.append(title + '$' + item_code)
            if not artist:
                artist = _str(it.get('artistName')).strip()
            total_secs += _int(it.get('allTime'), 0)

        if not play_list:
            print('[戏曲大全] 该剧目无播放资源: %s' % code)
            return self._out({'list': []})

        parts = ['共 %d 集' % len(play_list)]
        if artist:
            parts.append('主演：%s' % artist)
        if total_secs > 0:
            parts.append('总时长约 %d 分钟' % max(int(total_secs / 60.0 + 0.5), 1))

        return self._out({
            'list': [{
                'vod_id': raw,
                'vod_name': source_title or '未知剧名',
                'vod_pic': DEFAULT_COVER,
                'vod_content': '；'.join(parts),
                'type_name': '',
                'vod_remarks': '%d集' % len(play_list),
                'vod_year': '',
                'vod_area': '',
                'vod_director': '未知',
                'vod_actor': artist or '未知',
                'vod_play_from': '戏曲大全',
                'vod_play_url': '#'.join(play_list),
            }],
        })

    def isVideoFormat(self, url):
        """壳子用它判断直链是否可播：HLS 与常见容器都认"""
        u = _str(url).strip().lower()
        if not u:
            return False
        if 'm3u8' in u:
            return True
        path = u.split('?')[0]
        return any(path.endswith(x) for x in ('.mp4', '.flv', '.ts', '.mkv', '.mov', '.avi', '.wmv'))

    def manualVideoCheck(self):
        return False

    def playerContent(self, flag, id='', vipFlags=None):
        code = _str(id).strip()
        if not code:
            print('[戏曲大全] 缺少资源编码')
            return self._out({'parse': 0, 'jx': 0, 'url': ''})
        data = {
            'item': 'o3',
            'mask': 0,
            'nodeCode': '001000',
            'project': 'lyhxcx',
            'px': 2,
            'resCode': code,
            'userId': self.user_id,
        }
        try:
            obj = self._post_json(API_PLAYURL, data)
        except Exception as e:
            print('[戏曲大全] 取流失败 %s: %s' % (code, e))
            return self._out({'parse': 0, 'jx': 0, 'url': ''})
        url = _pick_play_url(obj)
        if not url:
            print('[戏曲大全] 接口未返回播放地址 ' + code)
            return self._out({'parse': 0, 'jx': 0, 'url': ''})
        url = _maybe_https(url)
        play_headers = {
            'User-Agent': UA,
            'Referer': self.host + '/',
            'Origin': self.host,
        }
        return self._out({
            'parse': 0,
            'jx': 0,
            'url': url,
            'header': json.dumps(play_headers, ensure_ascii=False),
            'headers': play_headers,
        })


if __name__ == '__main__':
    s = Spider()
    s.init('')
    print(s.homeContent(False))
