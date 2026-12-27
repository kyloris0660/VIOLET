"""Conservative, source-only readings. These are lexical aliases, never identity decisions."""
from __future__ import annotations

import re

VERSION = "source-zh-274.2"

# Revisit only pages which actually use one of the changed labels.
ADDITIONS = {
    "VTuber":"虚拟主播", "ショートカット":"短发", "紫目":"紫瞳", "ぱんつ":"内裤",
    "バニーメイド":"兔女郎女仆", "青バニー":"蓝色兔女郎", "連邦生徒会長":"联邦学生会长",
    "横乳":"侧乳", "全身":"全身", "看板娘":"看板娘",
}
CHANGED = (*ADDITIONS, "Ganyu", "Herta")
REVISION = "source-zh-276.1"

# Closed list of unambiguous readings in illustration tags. No category,
# popularity score, machine alias or Unicode-range test constitutes evidence of identity.
WORDS = {
    **ADDITIONS,
    "女の子": "女孩", "男の子": "男孩", "オリジナル": "原创", "水着": "泳装", "ビキニ": "比基尼",
    "メイド": "女仆", "メイド服": "女仆装", "バニーガール": "兔女郎", "ロングヘア": "长发",
    "ショートヘア": "短发", "金髪": "金发", "黒髪": "黑发", "黑髮": "黑发", "白髪": "白发",
    "銀髪": "银发", "赤髪": "红发", "茶髪": "棕发", "紫髪": "紫发", "青髪": "蓝发",
    "緑髪": "绿发", "ピンク髪": "粉发", "ツインテール": "双马尾", "ポニーテール": "马尾辫",
    "赤目": "红眼", "青い目": "蓝眼", "オッドアイ": "异色瞳", "眼鏡": "眼镜", "メガネ": "眼镜",
    "笑顔": "笑容", "照れ顔": "害羞的表情", "赤面": "脸红", "手でハート": "双手比心",
    "手袋": "手套", "長手袋": "长手套", "ロンググローブ": "长手套", "ハイヒール": "高跟鞋",
    "白タイツ": "白色连裤袜", "黒タイツ": "黑色连裤袜", "白ニーソックス": "白色及膝袜",
    "ニーソックス": "及膝袜", "レオタード": "紧身连体衣", "下着": "内衣", "裸足": "赤脚",
    "背中": "背部", "お腹": "腹部", "おへそ": "肚脐", "足裏": "脚底", "足指": "脚趾",
    "お尻": "臀部", "尻": "臀部", "腋": "腋下", "翼": "翅膀", "うさ耳": "兔耳", "狐耳": "狐狸耳",
    "ケモ耳": "兽耳", "天使の輪": "天使光环", "花嫁": "新娘", "ウェディングドレス": "婚纱",
    "制服姿": "制服造型", "セーラー服": "水手服", "ワンピース水着": "连体泳装", "チアガール": "啦啦队员",
    "エレガント": "优雅", "イラスト": "插画", "創作": "创作", "落書き": "涂鸦", "らくがき": "涂鸦",
    "二次創作": "二次创作", "ファンアート": "同人画", "バーチャルYouTuber": "虚拟主播",
    "クリスマス": "圣诞节", "ハロウィン": "万圣节", "誕生日": "生日", "誕生日イラスト": "生日插画",
    "背景": "背景", "風景": "风景", "夜空": "夜空", "夕焼け": "晚霞",
    "桜": "樱花", "雨の日": "雨天", "青空": "蓝天", "海辺": "海边", "雪景色": "雪景",
    "コスプレ": "角色扮演", "ドレス": "礼服", "着物": "和服", "制服": "制服", "浴衣": "浴衣",
    "ロングブーツ": "长靴", "帽子": "帽子", "猫耳": "猫耳", "少女": "少女", "百合": "百合",
    "ハロウィーン":"万圣节", "Halloween":"万圣节", "HALLOWEEN":"万圣节", "Birthday":"生日",
    "Christmas":"圣诞节", "黒スト":"黑丝袜", "美脚":"美腿", "美少女":"美少女", "角娘":"角娘",
    "ピースサイン":"胜利手势", "マフラー":"围巾", "スカート":"裙子", "チャイナドレス":"旗袍",
    "ボディストッキング":"连身丝袜", "ぬいぐるみ":"毛绒玩具", "花束":"花束", "冬服":"冬装",
    "汗": "汗", "涙": "眼泪", "腿": "腿", "巨乳": "巨乳", "貧乳": "贫乳", "拘束": "束缚",
}
# Exact full labels only. A title alias is not a licence to merge two characters.
TITLES = {
    "ブルーアーカイブ":"蔚蓝档案", "ブルアカ":"蔚蓝档案", "BlueArchive":"蔚蓝档案", "蔚蓝档案":"蔚蓝档案",
    "ゼンレスゾーンゼロ":"绝区零", "ZenlessZoneZero":"绝区零", "ゼンゼロ":"绝区零", "绝区零":"绝区零",
    "原神":"原神", "GenshinImpact":"原神", "鳴潮":"鸣潮", "WutheringWaves":"鸣潮", "鸣潮":"鸣潮",
    "崩壊スターレイル":"崩坏星穹铁道", "崩壊:スターレイル":"崩坏星穹铁道", "HonkaiStarRail":"崩坏星穹铁道",
    "崩坏星穹铁道":"崩坏星穹铁道", "アズールレーン":"碧蓝航线", "碧蓝航线":"碧蓝航线",
}
# Exact spellings only. Do not infer context for other labels on a page.
PUBLIC_READINGS = {
    "NevernessToEverness": "异环", "ステラソラ": "星塔旅人",
    "ミスティ(ステラソラ)": "雾语（星塔旅人）", "男魔王(ステラソラ)": "男魔王（星塔旅人）",
}
# A same-page work tag or an explicit parenthesis is required even for known spellings.
NAMES = {
    ("Ganyu","原神"):"甘雨", ("Herta","崩坏星穹铁道"):"黑塔",
    ("ロビン","崩坏星穹铁道"):"知更鸟", ("知更鸟","崩坏星穹铁道"):"知更鸟",
    ("リン","绝区零"):"铃", ("パイモン","原神"):"派蒙", ("フリーナ","原神"):"芙宁娜",
    ("甘雨","原神"):"甘雨", ("雷電将軍","原神"):"雷电将军", ("ナヒーダ","原神"):"纳西妲",
    ("白洲アズサ","蔚蓝档案"):"白洲梓", ("空崎ヒナ","蔚蓝档案"):"空崎日奈",
    ("調月リオ","蔚蓝档案"):"调月莉音", ("飛鳥馬トキ","蔚蓝档案"):"飞鸟马时",
    ("早瀬ユウカ","蔚蓝档案"):"早濑优香", ("浅黄ムツキ","蔚蓝档案"):"浅黄睦月",
    ("聖園ミカ","蔚蓝档案"):"圣园未花", ("春原ココナ","蔚蓝档案"):"春原心奈",
    ("伊落マリー","蔚蓝档案"):"伊落玛丽", ("竜華キサキ","蔚蓝档案"):"龙华妃咲", ("天童アリス","蔚蓝档案"):"天童爱丽丝",
}
PRESERVE = frozenset(("R-18","R-18G","R-15","OC","AI","AI-assisted","3D","VR"))


def language(label):
    if re.search(r"[\u3040-\u30ff]",label):
        return "ja"
    if label in set(WORDS.values()) | set(TITLES.values()) | set(NAMES.values()):
        return "zh-CN"
    if label.isascii():
        return "latin"
    return "und"


def title(label):
    return TITLES.get(label) or ("崩坏星穹铁道" if label == "スターレイル" else None)


def needs_context(raw):
    # These have unrelated common-word readings in the historical WD cache.
    return (raw.casefold() in ("phoenix","zzz","zzzero","tutu","alice")
            or any(raw == name for name,_ in NAMES)
            or bool(re.search(r"[ァ-ヺ]{2,}・[ァ-ヺ]",raw)))


def reading(raw, base, parenthetical, words, candidates):
    if raw in PUBLIC_READINGS:
        return PUBLIC_READINGS[raw], "public_reference", parenthetical
    same_page = {TITLES[w] for w in words if w in TITLES}
    if raw.casefold() in ("zzz","zzzero") and same_page=={"绝区零"} and not parenthetical:
        return "绝区零", "context", "绝区零"
    if raw in TITLES and not any(role == "character" for _,role,_ in candidates):
        return TITLES[raw], "title", raw
    if raw in WORDS and (raw == WORDS[raw] or not any(role == "character" and ctx for _,role,ctx in candidates)):
        return WORDS[raw], "lexicon", None
    ctx = title(parenthetical) if parenthetical else next(iter(same_page)) if len(same_page)==1 else None
    if (base or raw,ctx) in NAMES and (not same_page or ctx in same_page):
        return NAMES[base or raw,ctx], "context", ctx
    badge=re.fullmatch(r"(.*?)\d+users入り",raw)
    if raw in PRESERVE or (badge and badge[1] in ("","pixiv","オリジナル",*TITLES)):
        return raw, "unchanged", None
    return None, None, parenthetical or ctx
