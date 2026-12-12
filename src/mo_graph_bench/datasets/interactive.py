"""LDBC SNB Interactive v1, CsvMergeForeign-LongDateFormatter.

The path micro-benchmarks run on this database too. v1 is used because LDBC
publishes its substitution parameters; v2's must be generated.
"""
from __future__ import annotations

import csv
import shutil
from pathlib import Path

from ..catalog import Connection, Dataset, Table, columns, find_one

BASE = "https://datasets.ldbcouncil.org"
SHORT_READ_SAMPLES = 50  # messages drawn for IS4-IS7


def urls(sf: str) -> tuple[str, ...]:
    return (f"{BASE}/snb-interactive-v1/social_network-sf{sf}-CsvMergeForeign-LongDateFormatter.tar.zst",
            f"{BASE}/snb-interactive-v1-parameters/substitution_parameters-sf{sf}.tar.zst")


# Headers repeat names ("Person.id|Person.id"), so columns are read by position.
FILES = {
    "organisation": "id type name url place", "place": "id name url type part_of", "tag": "id name url type",
    "tagclass": "id name url parent",
    "comment": "id created ip browser content length creator place reply_post reply_comment",
    "post": "id image created ip browser language content length creator forum place",
    "comment_hasTag_tag": "a b", "post_hasTag_tag": "a b", "forum": "id title created moderator",
    "forum_hasMember_person": "a b created", "forum_hasTag_tag": "a b",
    "person": "id first last gender birthday created ip browser place", "person_email_emailaddress": "a b",
    "person_hasInterest_tag": "a b", "person_knows_person": "a b created", "person_likes_comment": "a b created",
    "person_likes_post": "a b created", "person_speaks_language": "a b", "person_studyAt_organisation": "a b year",
    "person_workAt_organisation": "a b year",
}


def setup(con: Connection, raw: Path, sf: str) -> None:
    root = find_one(raw, "dynamic").parent
    con.execute("set TimeZone = 'UTC'")
    for name, spec in FILES.items():
        path = find_one(root, f"{name}_0_0.csv")
        cols = ", ".join(f"'{c}': 'VARCHAR'" for c in spec.split())
        con.execute(f"create view raw_{name.lower()} as select * from read_csv('{path}', delim='|', header=false, "
                    f"skip=1, quote='', escape='', nullstr='', auto_detect=false, columns={{{cols}}})")


def write_params(con: Connection, raw: Path, out: Path, sf: str) -> None:
    """LDBC's parameters for IC1-IC12 and the paths, plus derived ones.

    LDBC has no parameter files for short reads: its driver chains them from
    the results of complex reads. Here IS1-IS3 reuse the IC2 persons, and
    IS4-IS7 use a fixed pseudo-random sample of posts with replies.
    """
    official = find_one(raw, "interactive_1_param.txt").parent
    for number in range(1, 14):
        shutil.copyfile(official / f"interactive_{number}_param.txt", out / f"ic-{number}.csv")
    with (out / "ic-2.csv").open(encoding="utf-8") as f:
        persons = list(dict.fromkeys(row["personId"] for row in csv.DictReader(f, delimiter="|")))
    messages = [str(m) for (m,) in con.execute(
        f"""select id from (select distinct reply_post as id from raw_comment where reply_post is not null)
            order by md5(id), id limit {SHORT_READ_SAMPLES}""").fetchall()]
    (out / "persons.csv").write_text("\n".join(["personId", *persons]) + "\n", encoding="utf-8")
    (out / "messages.csv").write_text("\n".join(["messageId", *messages]) + "\n", encoding="utf-8")


def pairs(name: str, spec: str, key: tuple[str, ...], *sources: tuple[str, str]) -> Table:
    """An edge table; sources are (raw file, selected columns)."""
    return Table(name, columns(spec), key,
                 " union all ".join(f"select {cols} from raw_{src.lower()}" for src, cols in sources))


DATE = "epoch_ms(cast({} as bigint))"
CREATED = DATE.format("created")

DATASET = Dataset(
    name="interactive",
    scale_factors=("0.1", "0.3", "1", "3", "10", "30", "100", "300"),
    urls=urls,
    setup=setup,
    write_params=write_params,
    tables=(
        Table("organisation", columns("o_organisationid bigint, o_type varchar(32), o_name varchar(256), "
                                      "o_url varchar(512), o_placeid bigint"), ("o_organisationid",),
              "select * from raw_organisation"),
        Table("place", columns("pl_placeid bigint, pl_name varchar(256), pl_url varchar(512), pl_type varchar(32), "
                               "pl_containerplaceid bigint null"), ("pl_placeid",), "select * from raw_place"),
        Table("tag", columns("t_tagid bigint, t_name varchar(256), t_url varchar(512), t_tagclassid bigint"),
              ("t_tagid",), "select * from raw_tag"),
        Table("tagclass", columns("tc_tagclassid bigint, tc_name varchar(256), tc_url varchar(512), "
                                  "tc_subclassoftagclassid bigint null"), ("tc_tagclassid",),
              "select * from raw_tagclass"),
        Table("forum", columns("f_forumid bigint, f_title varchar(512), f_creationdate datetime(3), "
                               "f_moderatorid bigint null"), ("f_forumid",),
              f"select id, title, {CREATED}, moderator from raw_forum"),
        pairs("forum_person", "fp_forumid bigint, fp_personid bigint, fp_joindate datetime(3)",
              ("fp_forumid", "fp_personid"), ("forum_hasMember_person", f"a, b, {CREATED}")),
        pairs("forum_tag", "ft_forumid bigint, ft_tagid bigint", ("ft_forumid", "ft_tagid"),
              ("forum_hasTag_tag", "a, b")),
        Table("person", columns(
            "p_personid bigint, p_firstname varchar(128), p_lastname varchar(128), p_gender varchar(16), "
            "p_birthday date, p_creationdate datetime(3), p_locationip varchar(64), p_browserused varchar(64), "
            "p_placeid bigint"), ("p_personid",),
              f"select id, first, last, gender, cast({DATE.format('birthday')} as date), {CREATED}, ip, browser, place "
              "from raw_person"),
        pairs("person_email", "pe_personid bigint, pe_email varchar(512)", ("pe_personid", "pe_email"),
              ("person_email_emailaddress", "a, b")),
        pairs("person_language", "plang_personid bigint, plang_language varchar(64)",
              ("plang_personid", "plang_language"), ("person_speaks_language", "a, b")),
        pairs("person_tag", "pt_personid bigint, pt_tagid bigint", ("pt_personid", "pt_tagid"),
              ("person_hasInterest_tag", "a, b")),
        pairs("person_university", "pu_personid bigint, pu_organisationid bigint, pu_classyear int",
              ("pu_personid", "pu_organisationid"), ("person_studyAt_organisation", "a, b, year")),
        pairs("person_company", "pc_personid bigint, pc_organisationid bigint, pc_workfrom int",
              ("pc_personid", "pc_organisationid"), ("person_workAt_organisation", "a, b, year")),
        # Friendships are stored in both directions, as in the reference implementation.
        pairs("knows", "k_person1id bigint, k_person2id bigint, k_creationdate datetime(3)",
              ("k_person1id", "k_person2id"), ("person_knows_person", f"a, b, {CREATED}"),
              ("person_knows_person", f"b, a, {CREATED}")),
        pairs("likes", "l_personid bigint, l_messageid bigint, l_creationdate datetime(3)",
              ("l_personid", "l_messageid"), ("person_likes_post", f"a, b, {CREATED}"),
              ("person_likes_comment", f"a, b, {CREATED}")),
        pairs("message_tag", "mt_messageid bigint, mt_tagid bigint", ("mt_messageid", "mt_tagid"),
              ("post_hasTag_tag", "a, b"), ("comment_hasTag_tag", "a, b")),
        Table("message", columns(
            "m_messageid bigint, m_ps_imagefile varchar(256) null, m_creationdate datetime(3), "
            "m_locationip varchar(64), m_browserused varchar(64), m_ps_language varchar(64) null, m_content text null, "
            "m_length int, m_creatorid bigint, m_locationid bigint, m_ps_forumid bigint null, "
            "m_c_replyof bigint null"), ("m_messageid",),
              f"""select id, image, {CREATED}, ip, browser, language, content, length, creator, place, forum, null
              from raw_post union all
              select id, null, {CREATED}, ip, browser, null, content, length, creator, place, null,
              coalesce(reply_post, reply_comment) from raw_comment"""),
    ),
)
