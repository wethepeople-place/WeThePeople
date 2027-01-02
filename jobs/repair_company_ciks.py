"""One-time verified identifier migration. Run from the repository root."""
import argparse
import json
import pathlib
import sqlite3

if __package__:
    from .refresh_company_sec import download
else:
    from refresh_company_sec import download

REVIEWED = [
    ('agriculture', 'bunge', 'BG', '0001144519', '0001996862'),
    ('agriculture', 'flowers-foods', 'FLO', '0001041657', '0001128928'),
    ('agriculture', 'fmc-ag', 'FMC', '0000037996', '0000037785'),
    ('agriculture', 'valmont', 'VMI', '0000102426', '0000102729'),
    ('chemicals', 'ashland', 'ASH', '0000886982', '0001674862'),
    ('chemicals', 'avient', 'AVNT', '0000046080', '0001122976'),
    ('chemicals', 'balchem', 'BCPC', '0000009984', '0000009326'),
    ('chemicals', 'braskem', 'BAK', '0001369228', '0001071438'),
    ('chemicals', 'cabot', 'CBT', '0000018230', '0000016040'),
    ('chemicals', 'chemtura', 'LNXSF', '0001308106', '0001311307'),
    ('chemicals', 'element-solutions', 'ESI', '0001751152', '0001590714'),
    ('chemicals', 'fmc-corp', 'FMC', '0000037996', '0000037785'),
    ('chemicals', 'hb-fuller', 'FUL', '0000046619', '0000039368'),
    ('chemicals', 'innospec', 'IOSP', '0000069488', '0001054905'),
    ('chemicals', 'koppers', 'KOP', '0001374535', '0001315257'),
    ('chemicals', 'kronos', 'KRO', '0000098222', '0001257640'),
    ('chemicals', 'limoneira', 'LMNR', '0001397911', '0001342423'),
    ('chemicals', 'minerals-technologies', 'MTX', '0000912752', '0000891014'),
    ('chemicals', 'rogers-corp', 'ROG', '0000084004', '0000084748'),
    ('chemicals', 'rpm-international', 'RPM', '0000110431', '0000110621'),
    ('chemicals', 'sasol', 'SSL', '0001274173', '0000314590'),
    ('chemicals', 'sensient', 'SXT', '0000023666', '0000310142'),
    ('defense', 'aerovironment', 'AVAV', '0000091142', '0001368622'),
    ('defense', 'amentum', 'AMTM', '0001989548', '0002011286'),
    ('defense', 'bwx-technologies', 'BWXT', '0000071328', '0001486957'),
    ('defense', 'curtiss-wright', 'CW', '0000026535', '0000026324'),
    ('defense', 'jacobs-engineering', 'J', '0000049826', '0000052988'),
    ('defense', 'kratos', 'KTOS', '0001069974', '0001069258'),
    ('defense', 'mercury-systems', 'MRCY', '0000867840', '0001049521'),
    ('defense', 'parsons', 'PSN', '0001665650', '0000275880'),
    ('defense', 'spire-global', 'SPIR', '0001815317', '0001816017'),
    ('defense', 'woodward', 'WWD', '0000880984', '0000108312'),
    ('energy', 'apa-corp', 'APA', '0000006769', '0001841666'),
    ('energy', 'brookfield-renewable', 'BEP', '0001578318', '0002154631'),
    ('energy', 'cactus-inc', 'WHD', '0001720635', '0001699136'),
    ('energy', 'consolidated-edison', 'ED', '0000023632', '0001047862'),
    ('energy', 'devon-energy', 'DVN', '0000046619', '0001090012'),
    ('energy', 'dtm', 'DTM', '0001859007', '0001842022'),
    ('energy', 'eni', 'E', '0000879764', '0001002242'),
    ('energy', 'entergy', 'ETR', '0000065580', '0000065984'),
    ('energy', 'enterprise-products', 'EPD', '0000048962', '0001061219'),
    ('energy', 'equinor', 'EQNR', '0001163334', '0001140625'),
    ('energy', 'exxonmobil', 'XOM', '0000034088', '0002115436'),
    ('energy', 'holly-frontier', 'DINO', '0000048039', '0001915657'),
    ('energy', 'magnolia-oil', 'MGY', '0001748926', '0001698990'),
    ('energy', 'mplx', 'MPLX', '0001552275', '0001552000'),
    ('energy', 'murphy-oil', 'MUR', '0000008440', '0000717423'),
    ('energy', 'oneok', 'OKE', '0000275880', '0001039684'),
    ('energy', 'ovintiv', 'OVV', '0000012400', '0001792580'),
    ('energy', 'par-pacific', 'PARR', '0000076321', '0000821483'),
    ('energy', 'permian-resources', 'PR', '0001722438', '0001658566'),
    ('energy', 'ppg-industries', 'PPL', '0000764180', '0000922224'),
    ('energy', 'stem-inc', 'STEM', '0001301236', '0001758766'),
    ('energy', 'targa-resources', 'TRGP', '0001423221', '0001389170'),
    ('energy', 'western-midstream', 'WES', '0001537837', '0001423902'),
    ('finance', 'allstate', 'ALL', '0000899629', '0000899051'),
    ('finance', 'ameriprise', 'AMP', '0000820081', '0000820027'),
    ('finance', 'apollo', 'APO', '0001411494', '0001858681'),
    ('finance', 'ares-management', 'ARES', '0001555280', '0001176948'),
    ('finance', 'blackrock', 'BLK', '0001364742', '0002012383'),
    ('finance', 'brookfield-asset', 'BAM', '0001001085', '0001937926'),
    ('finance', 'citizens-financial', 'CFG', '0001694514', '0000759944'),
    ('finance', 'columbia-banking', 'COLB', '0001166928', '0000887343'),
    ('finance', 'east-west-bancorp', 'EWBC', '0000806279', '0001069157'),
    ('finance', 'erie-indemnity', 'ERIE', '0000049697', '0000922621'),
    ('finance', 'everest-group', 'EG', '0000885136', '0001095073'),
    ('finance', 'glacier-bancorp', 'GBCI', '0000042682', '0000868671'),
    ('finance', 'globe-life', 'GL', '0000320017', '0000320335'),
    ('finance', 'jack-henry', 'JKHY', '0000896429', '0000779152'),
    ('finance', 'loews', 'L', '0000060714', '0000060086'),
    ('finance', 'lpl-financial', 'LPLA', '0001397187', '0001397911'),
    ('finance', 'markel', 'MKL', '0000700923', '0001096343'),
    ('finance', 'nasdaq-inc', 'NDAQ', '0000813672', '0001120193'),
    ('finance', 'pennymac', 'PFSI', '0001464423', '0001745916'),
    ('finance', 'stifel-financial', 'SF', '0000885530', '0000720672'),
    ('finance', 't-rowe-price', 'TROW', '0001116132', '0001113169'),
    ('finance', 'valley-national', 'VLY', '0000074260', '0000714310'),
    ('finance', 'western-alliance', 'WAL', '0001124804', '0001212545'),
    ('health', 'agilent', 'A', '0001047469', '0001090872'),
    ('health', 'icon-plc', 'ICLR', '0001060349', '0001060955'),
    ('health', 'ionis', 'IONS', '0000936395', '0000874015'),
    ('health', 'iqvia', 'IQV', '0001667950', '0001478242'),
    ('health', 'sarepta', 'SRPT', '0000801628', '0000873303'),
    ('health', 'takeda', 'TAK', '0001581557', '0001395064'),
    ('health', 'teleflex', 'TFX', '0000912057', '0000096943'),
    ('health', 'united-therapeutics', 'UTHR', '0000896264', '0001082554'),
    ('tech', 'arista', 'ANET', '0001313545', '0001596532'),
    ('tech', 'broadcom', 'AVGO', '0001649338', '0001730168'),
    ('tech', 'marvell', 'MRVL', '0001058290', '0001835632'),
    ('tech', 'on-semiconductor', 'ON', '0000861374', '0001097864'),
    ('tech', 'pinterest', 'PINS', '0001562088', '0001506293'),
    ('tech', 'zebra', 'ZBRA', '0000820738', '0000877212'),
    ('transportation', 'canadian-national', 'CNI', '0001001085', '0000016868'),
    ('transportation', 'danaos', 'DAC', '0001372514', '0001369241'),
    ('transportation', 'embraer', 'EMBJ', '0001078752', '0001355444'),
    ('transportation', 'jetblue', 'JBLU', '0000898293', '0001158463'),
    ('transportation', 'kirby', 'KEX', '0000049826', '0000056047'),
    ('transportation', 'norfolk-southern', 'NSC', '0000073309', '0000702165'),
    ('transportation', 'saia', 'SAIA', '0000082811', '0001177702'),
    ('transportation', 'skywest', 'SKYW', '0000793735', '0000793733'),
    ('transportation', 'stellantis', 'STLA', '0001513153', '0001605484'),
    ('transportation', 'zim', 'ZIM', '0001837014', '0001654126'),
]


def repair(db, folder, apply=False):
    with db:
        for sector, slug, ticker, old, new in REVIEWED:
            sector = "chemical" if sector == "chemicals" else sector
            table = {"finance": "tracked_institutions", "health": "tracked_companies"}.get(
                sector, f"tracked_{sector}_companies")
            key = "institution_id" if sector == "finance" else "company_id"
            path = folder / f"{new}.json"
            data = json.loads(path.read_text()) if path.exists() else {}
            if int(data.get("cik", 0)) != int(new) or ticker not in data.get("tickers", []):
                print("skipped", slug)
                continue
            row = db.execute(f"select ticker,sec_cik from {table} where {key}=?", (slug,)).fetchone()
            if row not in ((ticker, old), (ticker, new)):
                raise ValueError(f"Unexpected identity for {slug}")
            if apply and row[1] == old:
                db.execute(f"update {table} set sec_cik=? where {key}=? and sec_cik=? and ticker=?",
                           (new, slug, old, ticker))
    print("changed", db.total_changes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("database")
    parser.add_argument("cache", type=pathlib.Path)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--cached", action="store_true")
    args = parser.parse_args()
    mode = "rw" if args.apply else "ro"
    db = sqlite3.connect(f"file:{args.database}?mode={mode}", uri=True, timeout=15)
    if not args.cached:
        download(db, args.cache, [row[-1] for row in REVIEWED])
    repair(db, args.cache, args.apply)
