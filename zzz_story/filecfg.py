"""Read the FileCfg columns used by the extractor across game versions."""

_FIELDS_34 = {
    # Perform, archive and quests
    "PFOAJKNPCHL": "HIEFBLJIGBM",
    "BCKKFAEFDPP": "BEHBHMLCLPC",
    "LGJCAHIEBBK": "GOEIFKCBJDK",
    "PMINKNAOFOO": "IINGKMLPOON",
    "BCGIEODKGDG": "MJOBJMPPGAP",
    "JFHCIJHJLOH": "CHBNHJFKHCG",
    "ANCOBODLNIK": "GDBJBIOGFDH",
    "ODCODEPMLGG": "IPJDCPIGMJG",
    # Ongoing tips
    "IDGNMKGGEGK": "FDCFABELNAA",
    "BLOGJEGIBOH": "JEHIODCMAED",
    "FGAHJLHNEDB": "DPMEODLNDGM",
    "PFOBGIIIICG": "PPAFCJIOOOO",
    "CIBKAFBOGCI": "MGPJEJFDLHD",
    # AvatarBase and NPC names
    "HAKHHHCAENA": "NGPODGLHJCJ",
    "JGHFBBCBBBA": "IIGADHDHNGK",
    "FEKFJBFGANO": "LEMLMEPLAON",
    "NBEKFBKGEPP": "IDHIFCBOLKK",
    "OOOHMBMDLBI": "MDDPFFLJMNM",
    "ABBKMFEEJNJ": "IJPLCGIALMM",
    "CJELJCPENOL": "MCHCKCEPEHJ",
    # Message, group and item configs
    "EGBBBFIINLO": "FFDFJCPOLOL",
    "NMIFFJEFBJI": "DLOPJODIDOI",
    "HPKJODNLJOA": "AMABJFBAEAO",
    "LDHNMACDKLH": "DHFCBFCOHNI",
    "HBPLELJNAEA": "KLFNGHALLJH",
    "FNOKFPDDECI": "KLFNJGCEAAJ",
    "NAPGHEGEOOC": "FPHEDNFKGAO",
    "GGHOAADLHCF": "ENHCJHIOHAB",
    "EEJNOOGPFND": "PGFDOHCMNLH",
    "GJMPCHPFOMM": "EGOLJPLOGCB",
    "HJOEBMMFOMB": "ONMFNOKEPCO",
    "AJEGPOBMPCG": "LCLFBGIMNMH",
    "DOPCCNPLNAF": "GIGMBJEGDHD",
    "GOHLPPCCDPJ": "GDHBMCADAEG",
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


def table_rows(payload, *, allow_other_wrapper: bool = False) -> list[dict]:
    if isinstance(payload, dict):
        for key in ("IAEFFFFLKNB", "LKBLDNAAJBB"):
            if key in payload:
                payload = payload[key]
                break
        else:
            payload = next((v for v in payload.values() if isinstance(v, list)), []) if allow_other_wrapper else []
    return [row for row in payload if isinstance(row, dict)] if isinstance(payload, list) else []


def field_name(row: dict, key: str) -> str:
    """Resolve the source spelling without changing rows embedded in audits."""
    alternate = _FIELDS_34.get(key)
    if key not in row and alternate is not None and alternate in row:
        return alternate
    return key


def field_value(row: dict, key: str, default=None):
    return row.get(field_name(row, key), default)
