"""LDBC SNB BI: the initial snapshot of the composite-merged-fk data set."""
from __future__ import annotations

import shutil
from pathlib import Path

from ..catalog import Connection, Dataset, Table, columns, find_one

BASE = "https://datasets.ldbcouncil.org"
UTC = "cast(cast({} as timestamptz) at time zone 'UTC' as timestamp)"


def urls(sf: str) -> tuple[str, ...]:
    return (f"{BASE}/bi-pre-audit/bi-sf{sf}-composite-merged-fk.tar.zst",
            f"{BASE}/snb-bi/ldbc-snb-bi-parameters-sf1-to-sf30000.zip")


def entity(name: str) -> str:
    return f"raw_{name.lower()}"


ENTITIES = {
    "static": ("Organisation", "Place", "Tag", "TagClass"),
    "dynamic": ("Comment", "Comment_hasTag_Tag", "Forum", "Forum_hasMember_Person", "Forum_hasTag_Tag", "Person",
                "Person_hasInterest_Tag", "Person_knows_Person", "Person_likes_Comment", "Person_likes_Post",
                "Person_studyAt_University", "Person_workAt_Company", "Post", "Post_hasTag_Tag"),
}


def setup(con: Connection, raw: Path, sf: str) -> None:
    """Expose every entity as a view and compute each message's root post."""
    snapshot = find_one(raw, "initial_snapshot")
    con.execute("set TimeZone = 'UTC'")
    for kind, names in ENTITIES.items():
        for name in names:
            files = snapshot / kind / name / "part-*.csv*"
            con.execute(f"create view {entity(name)} as select * from read_csv('{files}', delim='|', header=true, "
                        "quote='', escape='', nullstr='', all_varchar=true)")
    build_roots(con)


def build_roots(con: Connection) -> None:
    """message_root(id, root) for all comments, one reply level at a time.

    This replaces the recursive view of the reference implementation. The
    tables live in the on-disk preparation database, so SF100 can spill.
    """
    con.execute("""create table parent as select cast(id as bigint) as id,
        cast(coalesce(ParentPostId, ParentCommentId) as bigint) as parent_id, ParentPostId is not null as top
        from raw_comment""")
    con.execute("create table message_root as select id, parent_id as root from parent where top")
    con.execute("create table frontier as from message_root")
    while True:
        con.execute("""create or replace table next_frontier as select p.id, f.root
            from parent p join frontier f on p.parent_id = f.id where not p.top""")
        if con.execute("select count(*) from next_frontier").fetchone() == (0,):
            break
        con.execute("insert into message_root from next_frontier")
        con.execute("drop table frontier")
        con.execute("alter table next_frontier rename to frontier")
    roots, comments = (con.execute(f"select count(*) from {t}").fetchone() for t in ("message_root", "parent"))
    if roots != comments:
        raise ValueError(f"{comments} comments but {roots} with a root post")


def write_params(con: Connection, raw: Path, out: Path, sf: str) -> None:
    """Keep LDBC's substitution parameters for this scale factor."""
    for path in sorted(find_one(raw, f"parameters-sf{sf}").glob("bi-*.csv")):
        shutil.copyfile(path, out / path.name)


MESSAGE = f"""
    select cast(id as bigint), {UTC.format('creationDate')}, cast(id as bigint), language, content, imageFile,
        locationIP, browserUsed, cast(length as int), cast(CreatorPersonId as bigint),
        cast(ContainerForumId as bigint), cast(LocationCountryId as bigint), null::bigint
    from raw_post
    union all
    select cast(c.id as bigint), {UTC.format('c.creationDate')}, r.root, p.language, c.content, null, c.locationIP,
        c.browserUsed, cast(c.length as int), cast(c.CreatorPersonId as bigint), cast(p.ContainerForumId as bigint),
        cast(c.LocationCountryId as bigint), cast(coalesce(c.ParentPostId, c.ParentCommentId) as bigint)
    from raw_comment c join message_root r on r.id = cast(c.id as bigint)
        join raw_post p on cast(p.id as bigint) = r.root"""

# The two tables the reference implementation precomputes for Q4 and Q6.
TOP_FORUMS = f"""
    select f.id, {UTC.format('any_value(f.creationDate)')}, max(m.n) from (
        select h.ForumId, c.PartOfPlaceId, count(*) as n from raw_forum_hasmember_person h
            join raw_person p on p.id = h.PersonId join raw_place c on c.id = p.LocationCityId
        group by all) m join raw_forum f on f.id = m.ForumId group by f.id"""
POPULARITY = """
    select m.CreatorPersonId, count(*) from (
        select id, CreatorPersonId from raw_post union all select id, CreatorPersonId from raw_comment) m
    join (select PostId as id from raw_person_likes_post union all select CommentId from raw_person_likes_comment) l
        on l.id = m.id group by 1"""


def place(name: str, kind: str, parent: str) -> Table:
    return Table(name, columns(f"id bigint, name varchar(256), url varchar(512), {parent} bigint null"), ("id",),
                 f"select id, name, url, PartOfPlaceId from raw_place where type = '{kind}'")


def edge(name: str, spec: str, key: tuple[str, ...], *sources: tuple[str, str]) -> Table:
    """An edge table with creationDate first in `spec`; sources are (entity, other columns)."""
    body = " union all ".join(f"select {UTC.format('creationDate')}, {cols} from {entity(src)}"
                              for src, cols in sources)
    return Table(name, columns("creationDate datetime(3), " + spec), key, body)


DATASET = Dataset(
    name="bi",
    scale_factors=("1", "3", "10", "30", "100", "300"),
    urls=urls,
    setup=setup,
    write_params=write_params,
    tables=(
        place("Country", "Country", "PartOfContinentId"),
        place("City", "City", "PartOfCountryId"),
        Table("Tag", columns("id bigint, name varchar(256), url varchar(512), TypeTagClassId bigint"), ("id",),
              "select * from raw_tag"),
        Table("TagClass", columns("id bigint, name varchar(256), url varchar(512), SubclassOfTagClassId bigint null"),
              ("id",), "select * from raw_tagclass"),
        Table("Forum", columns("creationDate datetime(3), id bigint, title varchar(512), "
                               "ModeratorPersonId bigint null"), ("id",),
              f"select {UTC.format('creationDate')}, id, title, ModeratorPersonId from raw_forum"),
        Table("Person", columns(
            "creationDate datetime(3), id bigint, firstName varchar(128), lastName varchar(128), gender varchar(16), "
            "birthday date, locationIP varchar(64), browserUsed varchar(64), LocationCityId bigint, "
            "speaks varchar(1024), email text"), ("id",),
              f"select {UTC.format('creationDate')}, * exclude (creationDate) from raw_person"),
        Table("Message", columns(
            "MessageId bigint, creationDate datetime(3), RootPostId bigint, RootPostLanguage varchar(64) null, "
            "content text null, imageFile varchar(256) null, locationIP varchar(64), browserUsed varchar(64), "
            "length int, CreatorPersonId bigint, ContainerForumId bigint, LocationCountryId bigint, "
            "ParentMessageId bigint null"), ("MessageId",), MESSAGE),
        edge("Message_hasTag_Tag", "MessageId bigint, TagId bigint", ("MessageId", "TagId"),
             ("Comment_hasTag_Tag", "CommentId, TagId"), ("Post_hasTag_Tag", "PostId, TagId")),
        edge("Person_likes_Message", "PersonId bigint, MessageId bigint", ("PersonId", "MessageId"),
             ("Person_likes_Comment", "PersonId, CommentId"), ("Person_likes_Post", "PersonId, PostId")),
        edge("Forum_hasMember_Person", "ForumId bigint, PersonId bigint", ("ForumId", "PersonId"),
             ("Forum_hasMember_Person", "ForumId, PersonId")),
        edge("Person_hasInterest_Tag", "PersonId bigint, TagId bigint", ("PersonId", "TagId"),
             ("Person_hasInterest_Tag", "personId, interestId")),
        # Friendships are stored in both directions, as in the reference implementation.
        edge("Person_knows_Person", "Person1Id bigint, Person2Id bigint", ("Person1Id", "Person2Id"),
             ("Person_knows_Person", "Person1Id, Person2Id"), ("Person_knows_Person", "Person2Id, Person1Id")),
        Table("Top100PopularForumsQ04", columns("id bigint, creationDate datetime(3), maxNumberOfMembers bigint"),
              ("id",), TOP_FORUMS),
        Table("PopularityScoreQ06", columns("person2id bigint, popularityScore bigint"), ("person2id",), POPULARITY),
    ),
    views=("create view Post_View as select creationDate, MessageId as id, CreatorPersonId, ContainerForumId "
           "from Message where ParentMessageId is null",),
)
