-- The same 3-hop walks by a recursive CTE. UNION ALL keeps every walk, so the
-- difference to join-walks-3 is the cost of recursion.
with recursive walk(id, depth) as (
    select cast({personId} as bigint), 0
    union all
    select k_person2id, depth + 1 from walk join knows on k_person1id = id where depth < 3
)
select count(*), count(distinct id) from walk where depth = 3
