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
# 戏曲大全（TVBox Python 蜘蛛源，由 戏曲大全-DR3.js 等价转换）
# 接口：https://fly.daoran.tv（全部 POST JSON，头里带 md5 指纹 + Cookie）
#   分类：/API_ROP/search/album/screen（sect=分类id，pageSize=3000 一次拉全类）
#   搜索：/API_ROP/search/album/list
#   详情：/API_ROP/album/res/list（albumCode → 分集列表，每集 code 即播放资源码）
#   取流：/API_ROP/play/get/playurl（resCode → playUrls.hd，HLS 直链，带 ENDLIST）
# 取到的 m3u8 为点播直链，ts 相对路径直接由播放器按 m3u8 URL 解析，无需 proxy。
#
# 若宿主运行时要求方法直接返回 dict 而非 JSON 字符串，把 _AS_JSON 改为 False。
# ======================================================================

import json
import math
import urllib.error
import urllib.parse
import urllib.request

try:
    from base.spider import Spider as BaseSpider
except ImportError:
    # 在宿主之外（本地直接运行）没有 base 包时，用空基类兜底
    class BaseSpider:
        pass


HOST = 'https://fly.daoran.tv'
API_SCREEN = HOST + '/API_ROP/search/album/screen'
API_ALBUM_LIST = HOST + '/API_ROP/search/album/list'
API_RES_LIST = HOST + '/API_ROP/album/res/list'
API_PLAYURL = HOST + '/API_ROP/play/get/playurl'

API_HEADERS = {
    'User-Agent': 'okhttp/3.12.10',
    'md5': 'SkvyrWqK9QHTdCT12Rhxunjx+WwMTe9y4KwgeASFDhbYabRSPskR0Q==',
    'Content-Type': 'application/json; charset=UTF-8',
    'Cookie': 'JSESSIONID=41ABA76E6D45A44D6419B3F26A0851ED',
}
PLAY_HEADERS = {
    'User-Agent': 'okhttp/3.12.10',
    'Referer': HOST + '/',
    'Origin': HOST,
}

USER_ID = 'd4b29595b6fe764e09078a0dad7352ff'
PAGE_SIZE = 3000
SEARCH_PAGE_SIZE = 200
DEFAULT_COVER = 'https://img0.baidu.com/it/u=4079405848,3806507810&fm=253&fmt=auto&app=138&f=JPEG?w=500&h=750'
TIMEOUT = 15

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


def _str(v):
    """等价 JS 的 str(v)：null/undefined -> ''，其余转字符串"""
    if v is None:
        return ''
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _int(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _encode_uri_component(s):
    """等价 JS 的 encodeURIComponent"""
    return urllib.parse.quote(_str(s), safe="!~*'()")


def _decode_uri_component(s):
    """等价 JS 的 decodeURIComponent，失败时保留原文"""
    try:
        return urllib.parse.unquote(_str(s), errors='strict')
    except (UnicodeDecodeError, ValueError):
        return _str(s)


def _make_vod_id(code, title):
    t = _str(title).strip()
    if not t:
        return _str(code)
    return _str(code) + '@@' + _encode_uri_component(t)


def _http_post(url, data, headers, timeout=TIMEOUT):
    """POST JSON，返回 (status_code, text)；网络层异常直接抛出"""
    body = json.dumps(data, ensure_ascii=False).encode('utf-8')
    try:
        import requests
    except ImportError:
        requests = None

    if requests is not None:
        try:
            resp = requests.post(url, data=body, headers=headers, timeout=timeout)
            return resp.status_code, resp.content.decode('utf-8', errors='replace')
        except Exception as e:
            raise RuntimeError(str(e))

    req = urllib.request.Request(url, data=body, headers=headers, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode('utf-8', errors='replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', errors='replace')
    except Exception as e:
        raise RuntimeError(str(e))


class Spider(BaseSpider):
    _AS_JSON = True  # True: 返回 JSON 字符串（TVBox 传统 py 源）；False: 返回 dict

    def getName(self):
        return '戏曲大全'

    def init(self, *args, **kwargs):
        pass

    def _out(self, obj):
        return json.dumps(obj, ensure_ascii=False) if self._AS_JSON else obj

    # ---------------------------- 请求 ----------------------------
    # POST JSON；网络错误 / 非 200 / 非 JSON / 接口 code 非 10000000 一律抛错，不伪装空结果
    def _postJson(self, url, data):
        try:
            status, content = _http_post(url, data, API_HEADERS, TIMEOUT)
        except Exception as e:
            raise RuntimeError('戏曲大全网络错误: ' + str(e))
        if status != 200:
            raise RuntimeError('戏曲大全 HTTP %s %s' % (status, url))
        try:
            obj = json.loads(content)
        except (ValueError, TypeError):
            raise RuntimeError('戏曲大全响应不是 JSON: ' + url)
        if not isinstance(obj, dict):
            raise RuntimeError('戏曲大全响应不是 JSON 对象: ' + url)
        if _int(obj.get('code')) != 10000000:
            raise RuntimeError('戏曲大全接口失败 code=%s text=%s' % (
                _str(obj.get('code')), _str(obj.get('text'))))
        return obj

    def _pb(self, obj, url):
        pb = obj.get('pb')
        if not isinstance(pb, dict):
            raise RuntimeError('戏曲大全响应缺少 pb: ' + url)
        return pb

    def _cards(self, items):
        cards = []
        for it in items:
            if not isinstance(it, dict):
                continue
            title = _str(it.get('name'))
            code = _str(it.get('code'))
            if not title or not code:
                continue
            cards.append({
                'vod_id': _make_vod_id(code, title),
                'vod_name': title,
                'vod_pic': DEFAULT_COVER,
                'vod_remarks': _str(it.get('des')),
            })
        return cards

    # ---------------------------- 数据 ----------------------------
    def _categoryList(self, sect, page):
        data = {
            'cur': page,
            'free': 0,
            'orderby': 'hot',
            'pageSize': PAGE_SIZE,
            'resType': 1,
            'sect': sect,
            'tagId': 0,
            'userId': USER_ID,
            'channel': 'oppo',
            'item': 'y9',
            'nodeCode': '001000',
            'project': 'lyhxcx',
        }
        obj = self._postJson(API_SCREEN, data)
        pb = self._pb(obj, API_SCREEN)
        items = pb.get('dataList') if isinstance(pb.get('dataList'), list) else []
        cards = self._cards(items)
        total = _int(pb.get('totalCount'), 0)
        pagecount = max(math.ceil(total / PAGE_SIZE), 1)
        return {
            'list': cards,
            'page': page,
            'pagecount': pagecount,
            'limit': PAGE_SIZE,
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
            'userId': USER_ID,
        }
        obj = self._postJson(API_ALBUM_LIST, data)
        pb = self._pb(obj, API_ALBUM_LIST)
        items = pb.get('dataList') if isinstance(pb.get('dataList'), list) else []
        cards = self._cards(items)
        total = _int(pb.get('totalCount'), len(cards))
        pagecount = max(math.ceil(total / SEARCH_PAGE_SIZE), 1)
        return {
            'list': cards,
            'page': page,
            'pagecount': pagecount,
            'limit': SEARCH_PAGE_SIZE,
            'total': total,
        }

    # ---------------------------- 钩子 ----------------------------
    def homeContent(self, filter=None):
        first = self._categoryList(CLASS_MAP[0][0], 1)
        return self._out({
            'class': [{'type_id': c[0], 'type_name': c[1]} for c in CLASS_MAP],
            'list': first['list'][:20],
            'filters': None,
        })

    def homeVideoContent(self):
        first = self._categoryList(CLASS_MAP[0][0], 1)
        return self._out({'list': first['list'][:20]})

    def categoryContent(self, tid, pg, filter=None, extend=None):
        sect = _str(tid).strip()
        if not sect:
            sect = CLASS_MAP[0][0]
        page = _int(pg, 1) or 1
        return self._out(self._categoryList(sect, page))

    def searchContent(self, key, quick=False, pg='1'):
        word = _decode_uri_component(_str(key)).strip()
        page = _int(pg, 1) or 1
        result = self._searchList(word, page)
        if quick is True or _str(quick).lower() == 'true':
            result['list'] = result['list'][:10]
        return self._out(result)

    def detailContent(self, ids):
        raw = ids[0] if isinstance(ids, (list, tuple)) else ids
        raw = _str(raw)
        at = raw.find('@@')
        code = raw if at == -1 else raw[:at]
        if not code:
            return self._out({'list': []})
        source_title = ''
        if at != -1:
            enc = raw[at + 2:]
            source_title = _decode_uri_component(enc).strip()
        data = {
            'albumCode': code,
            'cur': 1,
            'pageSize': 100,
            'userId': USER_ID,
            'channel': 'oppo',
            'item': 'y9',
            'nodeCode': '001000',
            'project': 'lyhxcx',
        }
        obj = self._postJson(API_RES_LIST, data)
        pb = self._pb(obj, API_RES_LIST)
        items = pb.get('dataList') if isinstance(pb.get('dataList'), list) else []
        play_list = []
        for it in items:
            if not isinstance(it, dict):
                continue
            title = _str(it.get('name'))
            item_code = _str(it.get('code'))
            if title and item_code:
                play_list.append(title + '$' + item_code)
        if not play_list:
            raise RuntimeError('戏曲大全该剧目无播放资源: ' + code)
        return self._out({
            'list': [{
                'vod_id': raw,
                'vod_name': source_title or '未知剧名',
                'vod_pic': DEFAULT_COVER,
                'vod_content': '',
                'type_name': '',
                'vod_remarks': '',
                'vod_year': '',
                'vod_area': '',
                'vod_director': '未知',
                'vod_actor': '未知',
                'vod_play_from': '球球啦',
                'vod_play_url': '#'.join(play_list),
            }],
        })

    def playerContent(self, flag, id, vipFlags=None):
        code = _str(id)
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
            'userId': USER_ID,
        }
        try:
            obj = self._postJson(API_PLAYURL, data)
        except Exception as e:
            print('[戏曲大全] 取流失败 %s: %s' % (code, e))
            return self._out({'parse': 0, 'jx': 0, 'url': ''})
        play_urls = obj.get('playUrls') if isinstance(obj.get('playUrls'), dict) else {}
        hd = _str(play_urls.get('hd')).strip()
        if not hd:
            print('[戏曲大全] 接口未返回 hd 播放地址 ' + code)
            return self._out({'parse': 0, 'jx': 0, 'url': ''})
        return self._out({
            'parse': 0,
            'jx': 0,
            'url': hd,
            'header': PLAY_HEADERS,
            'headers': PLAY_HEADERS,
        })


if __name__ == '__main__':
    s = Spider()
    print(s.homeContent(True))
