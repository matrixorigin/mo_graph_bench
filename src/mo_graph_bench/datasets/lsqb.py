"""LSQB: the merged-fk data set, only the tables its nine queries read."""
from __future__ import annotations

from pathlib import Path

from ..catalog import Connection, Dataset, Table, columns, find_one, no_params


def urls(sf: str) -> tuple[str, ...]:
    return (f"https://datasets.ldbcouncil.org/lsqb/social-network-sf{sf}-merged-fk.tar.zst",)


SPECS: dict[str, tuple[str, tuple[str, ...]]] = {
    "Country": ("CountryId bigint, isPartOf_ContinentId bigint", ("CountryId",)),
    "City": ("CityId bigint, isPartOf_CountryId bigint", ("CityId",)),
    "Tag": ("TagId bigint, hasType_TagClassId bigint", ("TagId",)),
    "TagClass": ("TagClassId bigint, isSubclassOf_TagClassId bigint null", ("TagClassId",)),
    "Forum": ("ForumId bigint, hasModerator_PersonId bigint", ("ForumId",)),
    "Comment": ("CommentId bigint, hasCreator_PersonId bigint, isLocatedIn_CountryId bigint, "
                "replyOf_PostId bigint null, replyOf_CommentId bigint null", ("CommentId",)),
    "Post": ("PostId bigint, hasCreator_PersonId bigint, Forum_containerOfId bigint, isLocatedIn_CountryId bigint",
             ("PostId",)),
    "Person": ("PersonId bigint, isLocatedIn_CityId bigint", ("PersonId",)),
    "Comment_hasTag_Tag": ("CommentId bigint, TagId bigint", ("CommentId", "TagId")),
    "Post_hasTag_Tag": ("PostId bigint, TagId bigint", ("PostId", "TagId")),
    "Forum_hasMember_Person": ("ForumId bigint, PersonId bigint", ("ForumId", "PersonId")),
    "Person_hasInterest_Tag": ("PersonId bigint, TagId bigint", ("PersonId", "TagId")),
    "Person_likes_Comment": ("PersonId bigint, CommentId bigint", ("PersonId", "CommentId")),
    "Person_likes_Post": ("PersonId bigint, PostId bigint", ("PersonId", "PostId")),
    "Person_knows_Person": ("Person1Id bigint, Person2Id bigint", ("Person1Id", "Person2Id")),
}


def setup(con: Connection, raw: Path, sf: str) -> None:
    root = find_one(raw, "Person_knows_Person.csv").parent
    for name in SPECS:
        con.execute(f"create view raw_{name.lower()} as select * from "
                    f"read_csv('{root / name}.csv', delim='|', header=true, nullstr='', all_varchar=true)")


def source(name: str) -> str:
    base = f"select * from raw_{name.lower()}"
    # Friendships are stored in both directions, as in the reference implementation.
    return f"{base} union all select person2id, person1id from raw_{name.lower()}" \
        if name == "Person_knows_Person" else base


MESSAGE_HALVES = (("Comment", "CommentId"), ("Post", "PostId"))


def message_view(name: str, column: str, suffix: str = "") -> str:
    """A view over the comment and post halves of `name`, as in LSQB's views.sql."""
    body = " union all ".join(f"select {key} as MessageId, {column} from {half}{suffix}"
                              for half, key in MESSAGE_HALVES)
    return f"create view {name} as {body}"


DATASET = Dataset(
    name="lsqb",
    scale_factors=("0.1", "0.3", "1", "3", "10", "30", "100", "300"),
    urls=urls,
    setup=setup,
    write_params=no_params,
    tables=tuple(Table(name, columns(spec), key, source(name)) for name, (spec, key) in SPECS.items()),
    views=(
        "create view Comment_replyOf_Message as select CommentId, replyOf_PostId as ParentMessageId from Comment "
        "where replyOf_PostId is not null union all select CommentId, replyOf_CommentId from Comment "
        "where replyOf_CommentId is not null",
        message_view("Message_hasCreator_Person", "hasCreator_PersonId"),
        message_view("Message_hasTag_Tag", "TagId", "_hasTag_Tag"),
        "create view Person_likes_Message as select PersonId, CommentId as MessageId from Person_likes_Comment "
        "union all select PersonId, PostId from Person_likes_Post",
    ),
)
