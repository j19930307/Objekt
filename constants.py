# 季節代碼
SEASONS = ["atom01", "binary01", "cream01", "divine01", "ever01", "atom02", "binary02", "cream02", "divine02"]
SEASONS_PREFIX = ["a", "b", "c", "d", "e", "aa", "bb", "cc", "dd"]

# 成員名稱
MEMBERS = [
    "SeoYeon", "HyeRin", "JiWoo", "ChaeYeon", "YooYeon",
    "SooMin", "NaKyoung", "YuBin", "Kaede", "DaHyun",
    "Kotone", "YeonJi", "Nien", "SoHyun", "Xinyu",
    "Mayu", "Lynn", "JooBin", "HaYeon", "ShiOn",
    "ChaeWon", "Sullin", "SeoAh", "JiYeon", "JinSoul",
    "HaSeul", "KimLip", "HeeJin", "Choerry",
]

TRIPLES_MEMBER_CODES = {
    "s1": "SeoYeon",
    "s2": "HyeRin",
    "s3": "JiWoo",
    "s4": "ChaeYeon",
    "s5": "YooYeon",
    "s6": "SooMin",
    "s7": "NaKyoung",
    "s8": "YuBin",
    "s9": "Kaede",
    "s10": "DaHyun",
    "s11": "Kotone",
    "s12": "YeonJi",
    "s13": "Nien",
    "s14": "SoHyun",
    "s15": "Xinyu",
    "s16": "Mayu",
    "s17": "Lynn",
    "s18": "JooBin",
    "s19": "HaYeon",
    "s20": "ShiOn",
    "s21": "ChaeWon",
    "s22": "Sullin",
    "s23": "SeoAh",
    "s24": "JiYeon",
}

ARTMS_MEMBERS = [
    "JinSoul",
    "HaSeul",
    "KimLip",
    "HeeJin",
    "Choerry",
]

MEMBERS_LOWER = [member.lower() for member in MEMBERS]

# 依長度排序，確保較長的在前避免例如 'aa' 被當成 'a' + 'a'
prefix_pattern = "|".join(sorted(SEASONS_PREFIX, key=len, reverse=True))
# 卡號格式
CARD_NUMBER_REGEX = rf"^({prefix_pattern})\d{{3}}[az]?"
