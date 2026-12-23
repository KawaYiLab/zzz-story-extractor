"""Read the FileCfg columns used by the extractor across game versions."""


SEASON_ACCESS_FILES = {
    name: f"FileCfg/{name}TemplateTb.json" for name in (
        "ConditionConfig", "Achievement", "HollowFairyConfig", "LockTipConfig", "NewAccessArrayConfig",
        "PopupWindowConfig", "TeleportConfig", "WorldLevel", "CharacterQuestEntry",
    )
}


# The canonical spelling is the oldest verified one for each column.
# Newer fields without a known predecessor use their first known spelling.
# Always resolve against the original row so audit references keep real names.
class CommonFields:
    ID = "PFOAJKNPCHL"


class PerformFields:
    WISE_ASSET = "BCKKFAEFDPP"
    BELLE_ASSET = "LGJCAHIEBBK"
    TITLE_KEY = "PMINKNAOFOO"
    INTRO_KEY = "BCGIEODKGDG"


class ReplayFields:
    SCENE = "JFHCIJHJLOH"
    DESCRIPTION_KEY = "PFIJMODDEJK"


class QuestFields:
    NAME_KEY = "ANCOBODLNIK"
    ID = "ODCODEPMLGG"
    KIND = "IHKAPDPHPBK"
    DESCRIPTION_KEY = "DLCLJGNHEOJ"
    TARGET_KEY = "IJAPIGKKCDG"
    PREVIOUS = "JEPIKPOANLD"
    FOLLOWING = "KEMIMKKOEPA"
    ONCE_REWARD_34 = "MEDGBLLAJBO"


class TipFields:
    ID = "IDGNMKGGEGK"
    NAME_KEY = "BLOGJEGIBOH"
    TEXT_KEY = "FGAHJLHNEDB"
    BELLE_VOICE = "PFOBGIIIICG"
    WISE_VOICE = "CIBKAFBOGCI"


class AvatarFields:
    NAME_KEY = "HAKHHHCAENA"
    FULL_NAME_KEY = "JGHFBBCBBBA"
    CODE = "FEKFJBFGANO"
    VOICE_BANKS = "NBEKFBKGEPP"
    CAMP = "OOOHMBMDLBI"
    ALIAS = "ABBKMFEEJNJ"
    CAMP_GROUP = "CJELJCPENOL"


class MessageFields:
    THREAD = "EGBBBFIINLO"
    SENDER_1 = "NMIFFJEFBJI"
    SENDER_2 = "HPKJODNLJOA"
    TEXT = "LDHNMACDKLH"
    SECTION = "HBPLELJNAEA"
    OPTION_1 = "FNOKFPDDECI"
    REPLY_1 = "NAPGHEGEOOC"
    OPTION_2 = "GGHOAADLHCF"
    REPLY_2 = "EEJNOOGPFND"
    # The two section references have only been checked against the 3.4 table.
    CHOICE_34 = "AFKKANCHEOE"
    NEXT_34 = "BNAOMIPEHMP"
    NEXT_1_34 = "ICKPAMBDDLL"
    NEXT_2_34 = "EABNJBGNBFH"
    CONTACT = "GJMPCHPFOMM"
    ITEM_ID = "HJOEBMMFOMB"
    ITEM_TEXT_1 = "AJEGPOBMPCG"
    ITEM_TEXT_2 = "DOPCCNPLNAF"
    ITEM_TEXT_3 = "GOHLPPCCDPJ"


_FIELDS_34 = {
    CommonFields.ID: "HIEFBLJIGBM",
    PerformFields.WISE_ASSET: "BEHBHMLCLPC",
    PerformFields.BELLE_ASSET: "GOEIFKCBJDK",
    PerformFields.TITLE_KEY: "IINGKMLPOON",
    PerformFields.INTRO_KEY: "MJOBJMPPGAP",
    ReplayFields.SCENE: "CHBNHJFKHCG",
    QuestFields.NAME_KEY: "GDBJBIOGFDH",
    QuestFields.ID: "IPJDCPIGMJG",
    TipFields.ID: "FDCFABELNAA",
    TipFields.NAME_KEY: "JEHIODCMAED",
    TipFields.TEXT_KEY: "DPMEODLNDGM",
    TipFields.BELLE_VOICE: "PPAFCJIOOOO",
    TipFields.WISE_VOICE: "MGPJEJFDLHD",
    AvatarFields.NAME_KEY: "NGPODGLHJCJ",
    AvatarFields.FULL_NAME_KEY: "IIGADHDHNGK",
    AvatarFields.CODE: "LEMLMEPLAON",
    AvatarFields.VOICE_BANKS: "IDHIFCBOLKK",
    AvatarFields.CAMP: "MDDPFFLJMNM",
    AvatarFields.ALIAS: "IJPLCGIALMM",
    AvatarFields.CAMP_GROUP: "MCHCKCEPEHJ",
    MessageFields.THREAD: "FFDFJCPOLOL",
    MessageFields.SENDER_1: "DLOPJODIDOI",
    MessageFields.SENDER_2: "AMABJFBAEAO",
    MessageFields.TEXT: "DHFCBFCOHNI",
    MessageFields.SECTION: "KLFNGHALLJH",
    MessageFields.OPTION_1: "KLFNJGCEAAJ",
    MessageFields.REPLY_1: "FPHEDNFKGAO",
    MessageFields.OPTION_2: "ENHCJHIOHAB",
    MessageFields.REPLY_2: "PGFDOHCMNLH",
    MessageFields.CONTACT: "EGOLJPLOGCB",
    MessageFields.ITEM_ID: "ONMFNOKEPCO",
    MessageFields.ITEM_TEXT_1: "LCLFBGIMNMH",
    MessageFields.ITEM_TEXT_2: "GIGMBJEGDHD",
    MessageFields.ITEM_TEXT_3: "GDHBMCADAEG",
}

# Verified 3.4.0 column schemas for Phase 1 lore tables.
PHASE1_TABLE_FIELDS = {
    "MonsterCard": {
        "id": "HIEFBLJIGBM",
        "name_key": "CKIHFECBHKH",
        "desc_key": "FOPOANMMADJ",
        "group_key": "NINOCODIILE",
        "quote_key": "NKIKOBLDKMN",
        "skill_key": "MDIAJEFDIKN",
    },
    "BMWCharacter": {
        "id": "HLOPFNBAMGI",
        "name_key": "FJEONALMNAB",
        "desc_key": "LAEBKFOKMLG",
        "group_key": "FJJLDBCINCG",
    },
    "BMWEvent": {
        "id": "KGOICPLLHNG",
        "name_key": "PLOOPLPKNIP",
        "content_key": "GIFMNCOJIJD",
        "chat_ids": "CHBEJBCELAF",
    },
    "BMWNetChat": {
        "id": "NIBCLMDIGML",
        "user_key": "FHFKHIEDJOD",
        "answer_key": "MIKCABNAHIB",
    },
    "BMWTreasure": {
        "id": "PKAOHBJMHKC",
        "name_key": "CJJHAFEMLGK",
        "desc_key": "GBIGPOKPOHG",
        "simple_name_key": "DEKCNAAMGKH",
    },
    "AntiqueText": {
        "id": "NNBFFHEGMML",
        "name_key": "EPFPMAIFLCP",
        "content_key": "IBBHFKIKAAO",
        "time_key": "IOLONLLCINE",
    },
    "Newsstand": {
        "id": "HIEFBLJIGBM",
        "title_key": "EHJBKENJGPI",
        "desc_key": "NJGMLMFJDDK",
    },
    "NewsAD": {
        "id": "HIEFBLJIGBM",
        "desc_key": "LFIIFCICMGG",
    },
    "Email": {
        "id": "HIEFBLJIGBM",
        "sender_key": "EGOLJPLOGCB",
        "title_key": "ADHPBCIHNKK",
        "desc_key": "ANIEAOAFPMN",
    },
}


def table_rows(payload, *, allow_other_wrapper: bool = False, source: str | None = None) -> list[dict]:
    """Tolerate optional tables, but surface schema changes for named core inputs."""
    if payload is None or payload == {}:
        return []
    if isinstance(payload, dict):
        for key in ("IAEFFFFLKNB", "LKBLDNAAJBB"):
            if key in payload:
                payload = payload[key]
                break
        else:
            if source:
                raise ValueError(f"{source} 无法识别表结构，请检查版本字段映射")
            payload = next((v for v in payload.values() if isinstance(v, list)), []) if allow_other_wrapper else []
    if source and (not isinstance(payload, list) or any(not isinstance(row, dict) for row in payload)):
        raise ValueError(f"{source} 应为配置记录列表")
    return [row for row in payload if isinstance(row, dict)] if isinstance(payload, list) else []


def field_name(row: dict, key: str) -> str:
    """Resolve the source spelling without changing rows embedded in audits."""
    alternate = _FIELDS_34.get(key)
    if key not in row and alternate is not None and alternate in row:
        return alternate
    return key


def field_value(row: dict, key: str, default=None):
    return row.get(field_name(row, key), default)
