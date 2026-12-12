"""Join Order Benchmark: the May 2013 IMDb snapshot and its 113 queries.

The queries are downloaded at a pinned commit, not copied here, because their
repository states no license.
"""
from __future__ import annotations

import re
from pathlib import Path

from ..catalog import Connection, Dataset, Table, columns, find_one

COMMIT = "a39603662e023e449cb2121997a5034df9e02ebf"
QUERY_COUNT = 113


def urls(sf: str) -> tuple[str, ...]:
    return ("https://event.cwi.nl/da/job/imdb.tgz",
            f"https://github.com/gregrahn/join-order-benchmark/archive/{COMMIT}.tar.gz")


CODES = "name_pcode_nf varchar(5) null, surname_pcode varchar(5) null, md5sum varchar(32) null"
SPECS = {
    "aka_name": "person_id int, name text, imdb_index varchar(12) null, name_pcode_cf varchar(5) null, " + CODES,
    "aka_title": "movie_id int, title text, imdb_index varchar(12) null, kind_id int, production_year int null, "
                 "phonetic_code varchar(5) null, episode_of_id int null, season_nr int null, episode_nr int null, "
                 "note text null, md5sum varchar(32) null",
    "cast_info": "person_id int, movie_id int, person_role_id int null, note text null, nr_order int null, role_id int",
    "char_name": "name text, imdb_index varchar(12) null, imdb_id int null, " + CODES,
    "comp_cast_type": "kind varchar(32)",
    "company_name": "name text, country_code varchar(255) null, imdb_id int null, name_pcode_nf varchar(5) null, "
                    "name_pcode_sf varchar(5) null, md5sum varchar(32) null",
    "company_type": "kind varchar(32)",
    "complete_cast": "movie_id int null, subject_id int, status_id int",
    "info_type": "info varchar(32)",
    "keyword": "keyword text, phonetic_code varchar(5) null",
    "kind_type": "kind varchar(15)",
    "link_type": "link varchar(32)",
    "movie_companies": "movie_id int, company_id int, company_type_id int, note text null",
    "movie_info": "movie_id int, info_type_id int, info text, note text null",
    "movie_info_idx": "movie_id int, info_type_id int, info text, note text null",
    "movie_keyword": "movie_id int, keyword_id int",
    "movie_link": "movie_id int, linked_movie_id int, link_type_id int",
    "name": "name text, imdb_index varchar(12) null, imdb_id int null, gender varchar(1) null, "
            "name_pcode_cf varchar(5) null, " + CODES,
    "person_info": "person_id int, info_type_id int, info text, note text null",
    "role_type": "role varchar(32)",
    "title": "title text, imdb_index varchar(12) null, kind_id int, production_year int null, imdb_id int null, "
             "phonetic_code varchar(5) null, episode_of_id int null, season_nr int null, episode_nr int null, "
             "series_years varchar(49) null, md5sum varchar(32) null",
}


def setup(con: Connection, raw: Path, sf: str) -> None:
    """Expose the CSV files as views.

    strict_mode matters: a backslash escapes only inside quotes. The lenient
    parser also drops it outside them and silently changes seven tables.
    """
    root = find_one(raw, "cast_info.csv").parent
    for name, spec in SPECS.items():
        cols = ", ".join(f"'{c.name}': 'VARCHAR'" for c in columns("id int, " + spec))
        con.execute(f"create view raw_{name} as select * from read_csv('{root / name}.csv', delim=',', header=false, "
                    f"quote='\"', escape='\\', nullstr='', auto_detect=false, strict_mode=true, columns={{{cols}}})")


def write_params(con: Connection, raw: Path, out: Path, sf: str) -> None:
    """Install the query texts next to the data."""
    source = find_one(raw, "fkindexes.sql").parent
    queries = [p for p in source.glob("*.sql") if re.fullmatch(r"\d+[a-z]\.sql", p.name)]
    if len(queries) != QUERY_COUNT:
        raise ValueError(f"expected {QUERY_COUNT} JOB queries in {source}, found {len(queries)}")
    target = out / "queries"
    target.mkdir(exist_ok=True)
    for path in queries:
        (target / path.name).write_text(portable(path.read_text(encoding="utf-8")), encoding="utf-8")


def portable(query: str) -> str:
    """Rename two aliases that are reserved words: `character` in MySQL, `at` in DuckDB."""
    query = re.sub(r"\bAS character\b", "AS character_name", query)
    return re.sub(r"\bat(?=\.)", "aka_t", re.sub(r"\bAS at\b", "AS aka_t", query))


DATASET = Dataset(
    name="job",
    scale_factors=(),
    urls=urls,
    setup=setup,
    write_params=write_params,
    tables=tuple(Table(name, columns("id int, " + spec), ("id",), f"select * from raw_{name}")
                 for name, spec in SPECS.items()),
)
