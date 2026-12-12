-- Length of the unweighted shortest path between two persons (the question of
-- IC13), or -1 when they are more than 8 hops apart. A recursive CTE cannot
-- stop once the target is found, so every search runs to the depth limit.
with recursive search(id, depth) as (
    select cast({person1Id} as bigint), 0
    union
    select k_person2id, depth + 1 from search join knows on k_person1id = id where depth < 8
)
select coalesce(min(depth), -1) from search where id = {person2Id}
