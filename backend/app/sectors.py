"""
Standardized Taiwan Stock Exchange (TWSE) & Taipei Exchange (TPEx) Sector Catalog
and Shared Macro / Global Factor Definitions.
"""
from typing import TypedDict


class SectorMeta(TypedDict):
    code: str
    name_zh: str
    twse_index_names: list[str]
    is_post2023_new: bool


# Complete TWSE Industry & Sub-Index Catalog
# Note: 4 categories (GREEN_ENERGY, DIGITAL_CLOUD, SPORTS_LEISURE, HOME_LIVING)
# were newly introduced by TWSE in July 2023 and have < 60 months of index history.
SECTOR_CATALOG: dict[str, SectorMeta] = {
    "SEMI": {"code": "SEMI", "name_zh": "半導體業", "twse_index_names": ["半導體類指數"], "is_post2023_new": False},
    "COMP_PERIPH": {"code": "COMP_PERIPH", "name_zh": "電腦及週邊設備業", "twse_index_names": ["電腦及週邊設備類指數"], "is_post2023_new": False},
    "ELEC_PARTS": {"code": "ELEC_PARTS", "name_zh": "電子零組件業", "twse_index_names": ["電子零組件類指數"], "is_post2023_new": False},
    "OPTO": {"code": "OPTO", "name_zh": "光電業", "twse_index_names": ["光電類指數"], "is_post2023_new": False},
    "COMM_NET": {"code": "COMM_NET", "name_zh": "通信網路業", "twse_index_names": ["通信網路類指數"], "is_post2023_new": False},
    "ELEC_DIST": {"code": "ELEC_DIST", "name_zh": "電子通路業", "twse_index_names": ["電子通路類指數"], "is_post2023_new": False},
    "INFO_SVC": {"code": "INFO_SVC", "name_zh": "資訊服務業", "twse_index_names": ["資訊服務類指數"], "is_post2023_new": False},
    "OTHER_ELEC": {"code": "OTHER_ELEC", "name_zh": "其他電子業", "twse_index_names": ["其他電子類指數"], "is_post2023_new": False},
    "ELEC_ALL": {"code": "ELEC_ALL", "name_zh": "電子工業(總指數)", "twse_index_names": ["電子工業類指數", "電子類指數"], "is_post2023_new": False},
    "FINANCE": {"code": "FINANCE", "name_zh": "金融保險業", "twse_index_names": ["金融保險類指數"], "is_post2023_new": False},
    "SHIPPING": {"code": "SHIPPING", "name_zh": "航運業", "twse_index_names": ["航運類指數"], "is_post2023_new": False},
    "MACHINERY": {"code": "MACHINERY", "name_zh": "電機機械", "twse_index_names": ["電機機械類指數"], "is_post2023_new": False},
    "PLASTICS": {"code": "PLASTICS", "name_zh": "塑膠工業", "twse_index_names": ["塑膠類指數"], "is_post2023_new": False},
    "STEEL": {"code": "STEEL", "name_zh": "鋼鐵工業", "twse_index_names": ["鋼鐵類指數"], "is_post2023_new": False},
    "TEXTILE": {"code": "TEXTILE", "name_zh": "紡織纖維", "twse_index_names": ["紡織纖維類指數"], "is_post2023_new": False},
    "BIOTECH": {"code": "BIOTECH", "name_zh": "生技醫療業", "twse_index_names": ["生技醫療類指數"], "is_post2023_new": False},
    "CHEMICAL": {"code": "CHEMICAL", "name_zh": "化學工業", "twse_index_names": ["化學類指數"], "is_post2023_new": False},
    "CHEM_BIO": {"code": "CHEM_BIO", "name_zh": "化學生技醫療", "twse_index_names": ["化學生技醫療類指數"], "is_post2023_new": False},
    "BUILDING": {"code": "BUILDING", "name_zh": "建材營造業", "twse_index_names": ["建材營造類指數"], "is_post2023_new": False},
    "FOOD": {"code": "FOOD", "name_zh": "食品工業", "twse_index_names": ["食品類指數"], "is_post2023_new": False},
    "CEMENT": {"code": "CEMENT", "name_zh": "水泥工業", "twse_index_names": ["水泥類指數"], "is_post2023_new": False},
    "CABLE": {"code": "CABLE", "name_zh": "電器電纜", "twse_index_names": ["電器電纜類指數"], "is_post2023_new": False},
    "GLASS": {"code": "GLASS", "name_zh": "玻璃陶瓷", "twse_index_names": ["玻璃陶瓷類指數"], "is_post2023_new": False},
    "PAPER": {"code": "PAPER", "name_zh": "造紙工業", "twse_index_names": ["造紙類指數"], "is_post2023_new": False},
    "RUBBER": {"code": "RUBBER", "name_zh": "橡膠工業", "twse_index_names": ["橡膠類指數"], "is_post2023_new": False},
    "AUTO": {"code": "AUTO", "name_zh": "汽車工業", "twse_index_names": ["汽車類指數"], "is_post2023_new": False},
    "RETAIL": {"code": "RETAIL", "name_zh": "貿易百貨業", "twse_index_names": ["貿易百貨類指數"], "is_post2023_new": False},
    "TOURISM": {"code": "TOURISM", "name_zh": "觀光餐旅", "twse_index_names": ["觀光餐旅類指數", "觀光事業類指數"], "is_post2023_new": False},
    "OIL_GAS": {"code": "OIL_GAS", "name_zh": "油電燃氣業", "twse_index_names": ["油電燃氣類指數"], "is_post2023_new": False},
    "OTHER_IND": {"code": "OTHER_IND", "name_zh": "其他業", "twse_index_names": ["其他類指數"], "is_post2023_new": False},
    # Post-2023/07 TWSE new categories (< 60 months index history)
    "GREEN_ENERGY": {"code": "GREEN_ENERGY", "name_zh": "綠能環保", "twse_index_names": ["綠能環保類指數"], "is_post2023_new": True},
    "DIGITAL_CLOUD": {"code": "DIGITAL_CLOUD", "name_zh": "數位雲端", "twse_index_names": ["數位雲端類指數"], "is_post2023_new": True},
    "SPORTS_LEISURE": {"code": "SPORTS_LEISURE", "name_zh": "運動休閒", "twse_index_names": ["運動休閒類指數"], "is_post2023_new": True},
    "HOME_LIVING": {"code": "HOME_LIVING", "name_zh": "居家生活", "twse_index_names": ["居家生活類指數"], "is_post2023_new": True},
}

# Mapping from TWSE / TPEx official 2-digit industry code & Chinese label -> canonical sector_code
TWSE_NUMERIC_TO_SECTOR: dict[str, str] = {
    "01": "CEMENT",
    "02": "FOOD",
    "03": "PLASTICS",
    "04": "TEXTILE",
    "05": "MACHINERY",
    "06": "CABLE",
    "08": "GLASS",
    "09": "PAPER",
    "10": "STEEL",
    "11": "RUBBER",
    "12": "AUTO",
    "13": "ELEC_ALL",
    "14": "BUILDING",
    "15": "SHIPPING",
    "16": "TOURISM",
    "17": "FINANCE",
    "18": "RETAIL",
    "19": "OTHER_IND",
    "20": "OTHER_IND",
    "21": "CHEMICAL",
    "22": "BIOTECH",
    "23": "OIL_GAS",
    "24": "SEMI",
    "25": "COMP_PERIPH",
    "26": "OPTO",
    "27": "COMM_NET",
    "28": "ELEC_PARTS",
    "29": "ELEC_DIST",
    "30": "INFO_SVC",
    "31": "OTHER_ELEC",
    "32": "OTHER_IND",  # 文化創意業 (TPEx) -> 歸入其他業
    "33": "FOOD",       # 農業科技業 (TPEx) -> 歸入食品/生技相關
    "34": "INFO_SVC",   # 電子商務 (TPEx)
    "35": "GREEN_ENERGY",
    "36": "DIGITAL_CLOUD",
    "37": "SPORTS_LEISURE",
    "38": "HOME_LIVING",
}

CHINESE_INDUSTRY_TO_SECTOR: dict[str, str] = {
    "水泥工業": "CEMENT",
    "食品工業": "FOOD",
    "塑膠工業": "PLASTICS",
    "紡織纖維": "TEXTILE",
    "電機機械": "MACHINERY",
    "電器電纜": "CABLE",
    "化學生技醫療": "CHEM_BIO",
    "化學工業": "CHEMICAL",
    "生技醫療業": "BIOTECH",
    "玻璃陶瓷": "GLASS",
    "造紙工業": "PAPER",
    "鋼鐵工業": "STEEL",
    "橡膠工業": "RUBBER",
    "汽車工業": "AUTO",
    "半導體業": "SEMI",
    "電腦及週邊設備業": "COMP_PERIPH",
    "光電業": "OPTO",
    "通信網路業": "COMM_NET",
    "電子零組件業": "ELEC_PARTS",
    "電子通路業": "ELEC_DIST",
    "資訊服務業": "INFO_SVC",
    "其他電子業": "OTHER_ELEC",
    "電子工業": "ELEC_ALL",
    "建材營造業": "BUILDING",
    "建材營造": "BUILDING",
    "航運業": "SHIPPING",
    "觀光餐旅": "TOURISM",
    "觀光事業": "TOURISM",
    "金融保險業": "FINANCE",
    "金融業": "FINANCE",
    "貿易百貨業": "RETAIL",
    "貿易百貨": "RETAIL",
    "油電燃氣業": "OIL_GAS",
    "綠能環保": "GREEN_ENERGY",
    "數位雲端": "DIGITAL_CLOUD",
    "運動休閒": "SPORTS_LEISURE",
    "居家生活": "HOME_LIVING",
    "文化創意業": "OTHER_IND",
    "農業科技": "BIOTECH",
    "農業科技業": "BIOTECH",
    "電子商務": "INFO_SVC",
    "其他業": "OTHER_IND",
    "其他": "OTHER_IND",
}

# Mapping from TWSE MI_INDEX name -> canonical sector_code
TWSE_INDEX_NAME_TO_SECTOR: dict[str, str] = {}
for _sec_code, _meta in SECTOR_CATALOG.items():
    for _idx_name in _meta["twse_index_names"]:
        TWSE_INDEX_NAME_TO_SECTOR[_idx_name] = _sec_code


# Regression Independent Variable (Factor) Catalog
class FactorMeta(TypedDict):
    code: str
    name_zh: str
    category: str  # 'MACRO_RATE' | 'GLOBAL_MKT' | 'TW_SECTOR'
    unit: str      # 'bps' | '%'
    is_rate: bool
    is_available_60m: bool
    description: str


MACRO_GLOBAL_FACTORS: dict[str, FactorMeta] = {
    "TW10Y_BPS": {
        "code": "TW10Y_BPS",
        "name_zh": "台灣10年期公債殖利率變動",
        "category": "MACRO_RATE",
        "unit": "bps",
        "is_rate": True,
        "is_available_60m": True,
        "description": "櫃買中心月底10年期指標公債殖利率單月變動 (bps)",
    },
    "TW_DEPOSIT_1Y_BPS": {
        "code": "TW_DEPOSIT_1Y_BPS",
        "name_zh": "臺銀/五大行庫一年期定存利率變動",
        "category": "MACRO_RATE",
        "unit": "bps",
        "is_rate": True,
        "is_available_60m": True,
        "description": "央行統計一年期定存牌告利率單月變動 (bps，備選利率指標)",
    },
    "TAIEX_RET": {
        "code": "TAIEX_RET",
        "name_zh": "臺灣加權股價指數 (TAIEX)",
        "category": "GLOBAL_MKT",
        "unit": "%",
        "is_rate": False,
        "is_available_60m": True,
        "description": "證交所發行量加權股價指數單月報酬率 (%)",
    },
    "SOX_RET": {
        "code": "SOX_RET",
        "name_zh": "費城半導體指數 (^SOX)",
        "category": "GLOBAL_MKT",
        "unit": "%",
        "is_rate": False,
        "is_available_60m": True,
        "description": "美國費城半導體指數單月報酬率 (%)",
    },
    "US_IDX_RET": {
        "code": "US_IDX_RET",
        "name_zh": "美國標普500指數 (^GSPC)",
        "category": "GLOBAL_MKT",
        "unit": "%",
        "is_rate": False,
        "is_available_60m": True,
        "description": "美國 S&P 500 指數單月報酬率 (%)",
    },
    "DXY_RET": {
        "code": "DXY_RET",
        "name_zh": "美元指數 (DXY)",
        "category": "GLOBAL_MKT",
        "unit": "%",
        "is_rate": False,
        "is_available_60m": True,
        "description": "ICE 美元指數單月漲跌幅 (%)",
    },
    "USD_TWD_RET": {
        "code": "USD_TWD_RET",
        "name_zh": "美元兌新台幣匯率 (USD/TWD)",
        "category": "GLOBAL_MKT",
        "unit": "%",
        "is_rate": False,
        "is_available_60m": True,
        "description": "央行月底美元兌新台幣收盤匯率升貶幅 (+% 代表台幣貶值/美元升值)",
    },
    "VIX_RET": {
        "code": "VIX_RET",
        "name_zh": "VIX 恐慌指數變動 (^VIX)",
        "category": "GLOBAL_MKT",
        "unit": "%",
        "is_rate": False,
        "is_available_60m": True,
        "description": "CBOE VIX 波動率指數單月變動率 (%)",
    },
}


def get_all_factor_catalog() -> dict[str, FactorMeta]:
    catalog = dict(MACRO_GLOBAL_FACTORS)
    for sec_code, meta in SECTOR_CATALOG.items():
        f_code = f"SEC_{sec_code}"
        catalog[f_code] = {
            "code": f_code,
            "name_zh": f"{meta['name_zh']}類指數",
            "category": "TW_SECTOR",
            "unit": "%",
            "is_rate": False,
            "is_available_60m": not meta["is_post2023_new"],
            "description": (
                f"證交所{meta['name_zh']}分類指數月報酬率 (%)"
                if not meta["is_post2023_new"]
                else f"證交所2023/07新編{meta['name_zh']}指數（未滿60個月歷史資料）"
            ),
        }
    return catalog


def get_sector_name_zh(sector_code: str) -> str:
    if sector_code == "NON_CORE":
        return "其他／非核心類股彙總"
    meta = SECTOR_CATALOG.get(sector_code)
    return meta["name_zh"] if meta else sector_code
