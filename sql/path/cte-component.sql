-- Every person connected to one person. UNION on the id alone makes this a
-- breadth-first search that stops at the fixpoint without a depth limit.
with recursive component(id) as (
    select cast({personId} as bigint)
    union
    select k_person2id from component join knows on k_person1id = id
)
select count(*), sum(id % 1000003) from component
