-- Walks of exactly 1 hop(s) from one person, every hop a join.
select count(*), count(distinct k1.k_person2id)
from knows k1
where k1.k_person1id = {personId}
