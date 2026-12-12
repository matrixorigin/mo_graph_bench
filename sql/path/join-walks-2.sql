-- Walks of exactly 2 hop(s) from one person, every hop a join.
select count(*), count(distinct k2.k_person2id)
from knows k1 join knows k2 on k2.k_person1id = k1.k_person2id
where k1.k_person1id = {personId}
