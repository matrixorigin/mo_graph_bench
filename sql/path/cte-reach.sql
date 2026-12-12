-- Persons first reached at each distance up to 4 hops. UNION drops repeated
-- (person, depth) pairs, so work is bounded by depth times edges, not by walks.
with recursive reach(id, depth) as (
    select cast({personId} as bigint), 0
    union
    select k_person2id, depth + 1 from reach join knows on k_person1id = id where depth < 4
)
select depth, count(*) from (select id, min(depth) as depth from reach group by id) first_visit
group by depth order by depth
